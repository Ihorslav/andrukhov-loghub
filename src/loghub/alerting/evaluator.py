"""Періодичне оцінювання правил (UC-06, UC-07)."""

from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path

import httpx

from .notifiers import Notifier, render
from .rules import AlertRule
from .state import Event, RuleState

log = logging.getLogger("loghub.alert")
Counter = Callable[[str], Awaitable[float]]


def loki_counter(base_url: str, client: httpx.AsyncClient | None = None) -> Counter:
    client = client or httpx.AsyncClient(timeout=15)

    async def count(query: str) -> float:
        resp = await client.get(base_url.rstrip("/") + "/loki/api/v1/query", params={"query": query})
        resp.raise_for_status()
        result = resp.json()["data"]["result"]
        return float(result[0]["value"][1]) if result else 0.0

    return count


class AlertEvaluator:
    def __init__(
        self,
        rules: list[AlertRule],
        counter: Counter,
        notifiers: list[Notifier],
        state_file: str | Path | None = None,
        clock=lambda: datetime.now(UTC),
    ) -> None:
        self.counter = counter
        self.notifiers = {n.kind: n for n in notifiers}
        self.state_file = Path(state_file) if state_file else None
        self.clock = clock
        self.states: dict[str, RuleState] = self._load()
        self.rules: list[AlertRule] = []
        self.set_rules(rules)
        self.delivery_errors = 0

    def set_rules(self, rules: list[AlertRule]) -> None:
        self.rules = rules
        self.states = {r.id: self.states.get(r.id, RuleState()) for r in rules}

    def _load(self) -> dict[str, RuleState]:
        if self.state_file and self.state_file.exists():
            return {k: RuleState.from_dict(v) for k, v in json.loads(self.state_file.read_text()).items()}
        return {}

    def _save(self) -> None:
        if self.state_file:
            tmp = self.state_file.with_suffix(".tmp")
            tmp.write_text(json.dumps({k: v.to_dict() for k, v in self.states.items()}))
            tmp.replace(self.state_file)

    async def _notify(self, rule: AlertRule, event: Event, st: RuleState) -> None:
        text = render(rule, event, st)
        for ch in rule.channels:
            notifier = self.notifiers.get(ch.type) or self.notifiers.get("log")
            try:
                await notifier.send(ch.target, text)
            except Exception as exc:  # noqa: BLE001 — збій одного каналу не зупиняє інші
                self.delivery_errors += 1
                log.error("доставлення %s у %s невдале: %s", rule.id, ch.type, exc)

    async def evaluate_once(self) -> list[tuple[str, Event]]:
        events = []
        now = self.clock()
        for rule in self.rules:
            try:
                value = await self.counter(rule.query())
            except Exception as exc:  # noqa: BLE001
                log.error("не вдалося обчислити %s: %s", rule.id, exc)
                continue
            st = self.states[rule.id]
            ev = st.step(value, rule.threshold, now, rule.for_td, rule.suppress_td)
            if ev:
                events.append((rule.id, ev))
                await self._notify(rule, ev, st)
        self._save()
        return events
