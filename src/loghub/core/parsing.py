"""Розбір форматів журналів. Шаблон Strategy: Parser + ParserRegistry."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import Any, Protocol

from .domain import LogRecord, Severity

TIME_KEYS = ("ts", "@timestamp", "time", "timestamp", "date")  # час застосунку має пріоритет над часом агента
LEVEL_KEYS = ("level", "severity", "lvl", "loglevel", "severity_text")
BODY_KEYS = ("msg", "message", "body", "log")
SERVICE_KEYS = ("service", "service.name", "app", "container_name")
TRACE_KEYS = ("trace_id", "traceId", "traceid")
SPAN_KEYS = ("span_id", "spanId", "spanid")
ENV_KEYS = ("env", "environment", "deployment.environment")


class ParseError(ValueError):
    """Запис не відповідає очікуваному формату."""


def parse_time(value: Any) -> datetime:
    """Підтримує epoch (с, мс, нс) та ISO 8601; без часової зони вважає UTC."""
    if value is None or value == "":
        return datetime.now(UTC)
    if isinstance(value, int | float) and not isinstance(value, bool):
        v = float(value)
        if v > 1e17:
            v /= 1e9
        elif v > 1e12:
            v /= 1e3
        return datetime.fromtimestamp(v, UTC)
    text = str(value).strip()
    try:
        return parse_time(float(text))
    except ValueError:
        pass
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ParseError(f"невідомий формат часу: {text!r}") from exc
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _pop(d: dict[str, Any], keys: tuple[str, ...]) -> Any:
    """Вилучає всі синоніми поля; повертає перше непорожнє значення за пріоритетом."""
    found = [d.pop(k) for k in keys if k in d]
    return next((v for v in found if v not in (None, "")), None)


def record_from_fields(fields: dict[str, Any], defaults: dict[str, str] | None = None) -> LogRecord:
    """Маппінг довільного словника полів на схему LogRecord."""
    d = dict(fields)
    defaults = defaults or {}
    nested = d.get("log")
    if isinstance(nested, str) and nested.lstrip().startswith("{"):
        try:  # агент передав сирий JSON-рядок контейнера в полі log
            inner = json.loads(nested)
            if isinstance(inner, dict):
                d.pop("log")
                d = {**d, **inner}
        except json.JSONDecodeError:
            pass
    ts = _pop(d, TIME_KEYS)
    level = _pop(d, LEVEL_KEYS)
    body = _pop(d, BODY_KEYS)
    service = _pop(d, SERVICE_KEYS) or defaults.get("service", "unknown")
    env = _pop(d, ENV_KEYS) or defaults.get("env", "dev")
    trace = _pop(d, TRACE_KEYS)
    span = _pop(d, SPAN_KEYS)
    if body is None:
        raise ParseError("відсутнє поле повідомлення (msg/message/body/log)")
    return LogRecord(
        timestamp=parse_time(ts),
        body=str(body).rstrip("\n"),
        severity=Severity.parse(level),
        service=str(service).lstrip("/"),
        environment=str(env),
        trace_id=str(trace) if trace else None,
        span_id=str(span) if span else None,
        attributes=d,
    )


class Parser(Protocol):
    def parse(self, raw: Any, defaults: dict[str, str] | None = None) -> LogRecord: ...


class JsonParser:
    """Структуровані логи: словник або JSON-рядок."""

    def parse(self, raw: Any, defaults: dict[str, str] | None = None) -> LogRecord:
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise ParseError("некоректний JSON") from exc
        if not isinstance(raw, dict):
            raise ParseError("очікувався JSON-об'єкт")
        return record_from_fields(raw, defaults)


class RegexParser:
    """Текстові логи: регулярний вираз з іменованими групами time, level, msg, ..."""

    DEFAULT = r"^(?P<time>\S+)\s+(?P<level>[A-Za-z]+)\s+(?P<msg>.*)$"

    def __init__(self, pattern: str = DEFAULT) -> None:
        self.pattern = re.compile(pattern)
        if "msg" not in self.pattern.groupindex:
            raise ValueError("шаблон має містити групу msg")

    def parse(self, raw: Any, defaults: dict[str, str] | None = None) -> LogRecord:
        line = raw.get("log", "") if isinstance(raw, dict) else str(raw)
        m = self.pattern.match(line.rstrip("\n"))
        if not m:
            raise ParseError("рядок не відповідає шаблону")
        return record_from_fields({k: v for k, v in m.groupdict().items() if v is not None}, defaults)


class SyslogParser:
    """RFC 5424: <PRI>1 TIMESTAMP HOST APP PROCID MSGID [SD] MSG."""

    RE = re.compile(
        r"^<(?P<pri>\d{1,3})>1 (?P<ts>\S+) (?P<host>\S+) (?P<app>\S+) (?P<proc>\S+) "
        r"(?P<msgid>\S+) (?P<sd>-|\[.*?\]) ?(?P<msg>.*)$"
    )
    SEVERITY = [Severity.FATAL] * 3 + [Severity.ERROR, Severity.WARN, Severity.INFO, Severity.INFO, Severity.DEBUG]

    def parse(self, raw: Any, defaults: dict[str, str] | None = None) -> LogRecord:
        line = raw.get("log", "") if isinstance(raw, dict) else str(raw)
        m = self.RE.match(line.strip())
        if not m:
            raise ParseError("рядок не відповідає формату RFC 5424")
        pri = int(m["pri"])
        fields: dict[str, Any] = {
            "time": m["ts"],
            "msg": m["msg"],
            "host": m["host"],
            "level": self.SEVERITY[pri % 8].name,
            "facility": pri // 8,
        }
        if m["app"] != "-":
            fields["service"] = m["app"]
        return record_from_fields(fields, defaults)


class ParserRegistry:
    """Реєстр стратегій розбору (Pure Fabrication); новий формат — новий запис у реєстрі."""

    def __init__(self) -> None:
        self._parsers: dict[str, Parser] = {}

    def register(self, fmt: str, parser: Parser) -> None:
        self._parsers[fmt] = parser

    def get(self, fmt: str) -> Parser:
        try:
            return self._parsers[fmt]
        except KeyError as exc:
            raise ParseError(f"формат {fmt!r} не зареєстровано") from exc

    def formats(self) -> list[str]:
        return sorted(self._parsers)

    @classmethod
    def default(cls) -> ParserRegistry:
        reg = cls()
        reg.register("json", JsonParser())
        reg.register("text", RegexParser())
        reg.register("syslog", SyslogParser())
        return reg
