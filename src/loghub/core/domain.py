"""Предметна область: нормалізований запис журналу (модель логів OpenTelemetry)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import IntEnum
from typing import Any

_ALIASES = {
    "warning": "WARN",
    "err": "ERROR",
    "error": "ERROR",
    "critical": "FATAL",
    "crit": "FATAL",
    "fatal": "FATAL",
    "panic": "FATAL",
    "notice": "INFO",
    "information": "INFO",
    "dbg": "DEBUG",
}


class Severity(IntEnum):
    """Рівні важливості; числові значення — SeverityNumber моделі OpenTelemetry."""

    TRACE = 1
    DEBUG = 5
    INFO = 9
    WARN = 13
    ERROR = 17
    FATAL = 21

    @classmethod
    def parse(cls, value: Any, default: Severity | None = None) -> Severity:
        """Перетворює текстовий або числовий рівень (1–24 OTel) на Severity."""
        default = default or cls.INFO
        if value is None or value == "":
            return default
        if isinstance(value, int | float) and not isinstance(value, bool):
            n = int(value)
            if 1 <= n <= 24:
                return max((s for s in cls if s.value <= n), key=lambda s: s.value)
            return default
        text = str(value).strip()
        if text.isdigit():
            return cls.parse(int(text), default)
        key = _ALIASES.get(text.lower(), text.upper())
        return cls.__members__.get(key, default)


LABEL_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,62}$")


def _label(value: str, fallback: str) -> str:
    value = (value or "").strip().lower()
    return value if LABEL_RE.match(value) else fallback


@dataclass
class LogRecord:
    """Нормалізований запис журналу."""

    timestamp: datetime
    body: str
    severity: Severity = Severity.INFO
    service: str = "unknown"
    environment: str = "dev"
    trace_id: str | None = None
    span_id: str | None = None
    attributes: dict[str, Any] = field(default_factory=dict)
    observed_timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))

    def labels(self) -> dict[str, str]:
        """Низькокардинальні мітки — ключ потоку в Loki (Information Expert)."""
        return {
            "service": _label(self.service, "unknown"),
            "env": _label(self.environment, "dev"),
            "level": self.severity.name.lower(),
        }

    def to_json(self) -> str:
        """Рядок для зберігання: усі поля, крім міток, у JSON."""
        doc: dict[str, Any] = {
            "ts": self.timestamp.isoformat(),
            "observed_ts": self.observed_timestamp.isoformat(),
            "severity_number": int(self.severity),
            "msg": self.body,
        }
        if self.trace_id:
            doc["trace_id"] = self.trace_id
        if self.span_id:
            doc["span_id"] = self.span_id
        if self.attributes:
            doc["attrs"] = self.attributes
        return json.dumps(doc, ensure_ascii=False, separators=(",", ":"), default=str)

    def ns(self) -> int:
        """Час події в наносекундах (формат Loki Push API)."""
        return int(self.timestamp.timestamp() * 1_000_000_000)
