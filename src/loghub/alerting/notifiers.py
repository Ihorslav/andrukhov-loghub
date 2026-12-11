"""Канали сповіщень. Шаблони Adapter + Observer: кожен Notifier підписаний на події правил."""

from __future__ import annotations

import asyncio
import logging
import smtplib
from email.message import EmailMessage
from typing import Protocol

import httpx

from .rules import AlertRule
from .state import Event, RuleState

log = logging.getLogger("loghub.notify")
ICON = {Event.FIRING: "🔴", Event.REPEAT: "🟠", Event.RESOLVED: "🟢"}


def render(rule: AlertRule, event: Event, st: RuleState) -> str:
    head = {Event.FIRING: "СПРАЦЮВАЛО", Event.REPEAT: "ТРИВАЄ", Event.RESOLVED: "ВІДНОВЛЕНО"}[event]
    return (
        f"{ICON[event]} [{head}] {rule.id}\n{rule.description}\n"
        f"Значення: {st.value:g} (поріг {rule.threshold}) за {rule.window}\nЗапит: {rule.query()}"
    )


class Notifier(Protocol):
    kind: str

    async def send(self, target: str, text: str) -> None: ...


class LogNotifier:
    kind = "log"

    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []

    async def send(self, target: str, text: str) -> None:
        self.sent.append((target, text))
        log.warning("ALERT → %s: %s", target or "-", text.splitlines()[0])


class TelegramNotifier:
    kind = "telegram"

    def __init__(self, token: str, client: httpx.AsyncClient | None = None) -> None:
        self.url = f"https://api.telegram.org/bot{token}/sendMessage"
        self.client = client or httpx.AsyncClient(timeout=10)

    async def send(self, target: str, text: str) -> None:
        resp = await self.client.post(self.url, json={"chat_id": target, "text": text})
        resp.raise_for_status()


class SmtpNotifier:
    kind = "email"

    def __init__(self, host: str, port: int, sender: str, user: str = "", password: str = "") -> None:
        self.host, self.port, self.sender, self.user, self.password = host, port, sender, user, password

    def _send_sync(self, target: str, text: str) -> None:
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = self.sender, target, text.splitlines()[0]
        msg.set_content(text)
        with smtplib.SMTP(self.host, self.port, timeout=10) as s:
            s.starttls()
            if self.user:
                s.login(self.user, self.password)
            s.send_message(msg)

    async def send(self, target: str, text: str) -> None:
        await asyncio.to_thread(self._send_sync, target, text)
