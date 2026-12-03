"""Скінченний автомат стану правила (шаблон State, рис. 2.4)."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from enum import StrEnum


class AlertState(StrEnum):
    OK = "OK"
    PENDING = "Pending"
    FIRING = "Firing"
    SUPPRESSED = "Suppressed"
    RESOLVED = "Resolved"


class Event(StrEnum):
    FIRING = "firing"        # перше сповіщення
    REPEAT = "repeat"        # нагадування після suppress_for
    RESOLVED = "resolved"    # відновлення


@dataclass
class RuleState:
    state: AlertState = AlertState.OK
    value: float = 0.0
    pending_since: datetime | None = None
    notified_at: datetime | None = None

    def step(self, value: float, threshold: float, now: datetime, for_: timedelta,
             suppress_for: timedelta) -> Event | None:
        """Один крок оцінювання; повертає подію для сповіщення або None."""
        self.value = value
        breach = value > threshold
        s = self.state
        if s in (AlertState.OK, AlertState.RESOLVED):
            if not breach:
                self.state = AlertState.OK
                return None
            self.state, self.pending_since = AlertState.PENDING, now
            s = AlertState.PENDING
        if s == AlertState.PENDING:
            if not breach:
                self.state, self.pending_since = AlertState.OK, None
                return None
            if now - self.pending_since >= for_:
                self.state, self.notified_at = AlertState.FIRING, now
                return Event.FIRING
            return None
        if not breach:  # Firing або Suppressed → Resolved
            self.state, self.pending_since = AlertState.RESOLVED, None
            return Event.RESOLVED
        if s == AlertState.FIRING:
            self.state = AlertState.SUPPRESSED
            return None
        if now - self.notified_at >= suppress_for:  # Suppressed → Firing (нагадування)
            self.state, self.notified_at = AlertState.FIRING, now
            return Event.REPEAT
        return None

    def to_dict(self) -> dict:
        d = asdict(self)
        return {k: (v.isoformat() if isinstance(v, datetime) else str(v) if k == "state" else v)
                for k, v in d.items()}

    @classmethod
    def from_dict(cls, d: dict) -> RuleState:
        def dt(v):
            return datetime.fromisoformat(v) if v else None
        return cls(AlertState(d["state"]), d.get("value", 0.0), dt(d.get("pending_since")),
                   dt(d.get("notified_at")))
