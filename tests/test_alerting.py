"""TC-A: правила сповіщень, автомат станів, оцінювання та доставлення (UC-06, UC-07)."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from loghub.alerting.app import create_app
from loghub.alerting.evaluator import AlertEvaluator, loki_counter
from loghub.alerting.notifiers import LogNotifier, TelegramNotifier
from loghub.alerting.rules import AlertRule, load_rules, parse_duration
from loghub.alerting.state import AlertState, Event, RuleState

RULE = {
    "id": "pay-timeouts",
    "selector": {"service": "payment", "level": "error"},
    "pattern": "timeout",
    "threshold": 3,
    "window": "1m",
    "for": "30s",
    "suppress_for": "10m",
    "channels": [{"type": "log"}],
}
T0 = datetime(2025, 12, 2, tzinfo=UTC)


def test_rule_query_and_durations():
    r = AlertRule.model_validate(RULE)
    assert r.query() == 'sum(count_over_time({level="error",service="payment"} |= "timeout" [1m]))'
    assert (r.for_td, r.suppress_td) == (timedelta(seconds=30), timedelta(minutes=10))
    assert parse_duration("2h") == timedelta(hours=2)


@pytest.mark.parametrize(
    "patch",
    [
        {"selector": {}},
        {"selector": {"host": "x"}},
        {"selector": {"level": "loud"}},
        {"window": "5 min"},
        {"threshold": -1},
        {"channels": []},
        {"id": "Bad Id"},
        {"channels": [{"type": "sms"}]},
    ],
)
def test_invalid_rules_rejected(patch):
    with pytest.raises(ValidationError):
        AlertRule.model_validate(RULE | patch)


def test_load_rules_dir_and_duplicates(tmp_path):
    (tmp_path / "a.yaml").write_text(
        "rules:\n  - {id: r1, selector: {level: fatal}, threshold: 0, channels: [{type: log}]}\n"
    )
    assert [r.id for r in load_rules(tmp_path)] == ["r1"]
    (tmp_path / "b.yaml").write_text((tmp_path / "a.yaml").read_text())
    with pytest.raises(ValueError, match="дубльовані"):
        load_rules(tmp_path)


def test_repository_rules_are_valid():
    assert len(load_rules("rules")) >= 3


def run(st, values, step=timedelta(seconds=30), for_=timedelta(seconds=30), sup=timedelta(minutes=2)):
    out = []
    for i, v in enumerate(values):
        out.append((st.step(v, 3, T0 + i * step, for_, sup), st.state))
    return out


def test_state_machine_full_cycle():
    seq = run(RuleState(), [5, 5, 6, 7, 7, 7, 8, 1, 0])
    assert seq == [
        (None, AlertState.PENDING),
        (Event.FIRING, AlertState.FIRING),
        (None, AlertState.SUPPRESSED),
        (None, AlertState.SUPPRESSED),
        (None, AlertState.SUPPRESSED),
        (Event.REPEAT, AlertState.FIRING),
        (None, AlertState.SUPPRESSED),
        (Event.RESOLVED, AlertState.RESOLVED),
        (None, AlertState.OK),
    ]


def test_short_spike_filtered_by_pending():
    assert run(RuleState(), [9, 0, 9, 0]) == [(None, AlertState.PENDING), (None, AlertState.OK)] * 2


def test_for_zero_fires_immediately_and_reopens_from_resolved():
    st = RuleState()
    assert st.step(1, 0, T0, timedelta(0), timedelta(minutes=5)) == Event.FIRING
    assert st.step(0, 0, T0, timedelta(0), timedelta(minutes=5)) == Event.RESOLVED
    assert st.step(2, 0, T0, timedelta(0), timedelta(minutes=5)) == Event.FIRING


def test_state_roundtrip():
    st = RuleState(AlertState.SUPPRESSED, 4.0, T0, T0)
    assert RuleState.from_dict(st.to_dict()) == st


class Clock:
    def __init__(self):
        self.t = T0

    def __call__(self):
        return self.t


class Broken:
    kind = "telegram"

    async def send(self, target, text):
        raise RuntimeError("network down")


@pytest.mark.anyio
async def test_evaluator_notifies_persists_and_survives_failures(tmp_path):
    values = iter([5, 5, 0])
    clock, log = Clock(), LogNotifier()

    async def counter(q):
        return next(values)

    rule = AlertRule.model_validate(RULE | {"channels": [{"type": "telegram", "target": "1"}, {"type": "log"}]})
    ev = AlertEvaluator([rule], counter, [log, Broken()], tmp_path / "st.json", clock)
    assert await ev.evaluate_once() == []
    clock.t += timedelta(seconds=30)
    assert await ev.evaluate_once() == [("pay-timeouts", Event.FIRING)]
    assert ev.delivery_errors == 1 and "[СПРАЦЮВАЛО] pay-timeouts" in log.sent[0][1]
    # перезапуск сервісу: стан відновлюється з файлу, повторного сповіщення немає
    ev2 = AlertEvaluator([rule], counter, [log], tmp_path / "st.json", clock)
    assert ev2.states["pay-timeouts"].state == AlertState.FIRING
    clock.t += timedelta(seconds=30)
    assert await ev2.evaluate_once() == [("pay-timeouts", Event.RESOLVED)]


@pytest.mark.anyio
async def test_evaluator_skips_rule_when_counter_fails():
    async def counter(q):
        raise httpx.ConnectError("loki down")

    ev = AlertEvaluator([AlertRule.model_validate(RULE)], counter, [LogNotifier()])
    assert await ev.evaluate_once() == []


@pytest.mark.anyio
async def test_loki_counter_and_telegram_adapter():
    seen = []

    def handler(request):
        seen.append(request)
        if "telegram" in str(request.url):
            return httpx.Response(200, json={"ok": True})
        res = [{"metric": {}, "value": [0, "7"]}] if "payment" in request.url.params["query"] else []
        return httpx.Response(200, json={"data": {"result": res}})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    count = loki_counter("http://loki:3100", client)
    assert await count('sum(count_over_time({service="payment"}[1m]))') == 7.0
    assert await count('sum(count_over_time({service="auth"}[1m]))') == 0.0
    await TelegramNotifier("TOKEN", client).send("42", "hi")
    assert seen[-1].url.path == "/botTOKEN/sendMessage"


def test_alert_api(tmp_path):
    (tmp_path / "r.yaml").write_text(
        "rules:\n  - {id: r1, selector: {level: fatal}, threshold: 0, channels: [{type: log}]}\n"
    )

    async def counter(q):
        return 0

    ev = AlertEvaluator([AlertRule.model_validate(RULE)], counter, [LogNotifier()])
    with TestClient(create_app(ev, str(tmp_path), period=0)) as c:
        assert c.get("/api/v1/rules").json()[0]["state"] == "OK"
        ok = c.post(
            "/api/v1/rules/validate",
            content="rules:\n  - {id: x1, selector: {level: error}, threshold: 1, channels: [{type: log}]}",
            headers={"Content-Type": "text/plain"},
        )
        assert ok.json() == {"valid": True, "rules": ["x1"]}
        bad = c.post("/api/v1/rules/validate", content="rules: [{id: X}]", headers={"Content-Type": "text/plain"})
        assert bad.status_code == 422
        assert c.post("/api/v1/rules/reload").json() == {"loaded": 1}
        assert [r["id"] for r in c.get("/api/v1/rules").json()] == ["r1"]
        assert "loghub_alert_firing" in c.get("/metrics").text
