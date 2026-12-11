"""TC-P: розбір і нормалізація записів (UC-02)."""

from datetime import UTC, datetime

import pytest

from loghub.core.domain import LogRecord, Severity
from loghub.core.parsing import JsonParser, ParseError, ParserRegistry, RegexParser, SyslogParser, parse_time


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("warning", Severity.WARN),
        ("ERR", Severity.ERROR),
        ("critical", Severity.FATAL),
        ("info", Severity.INFO),
        (17, Severity.ERROR),
        ("10", Severity.INFO),
        (None, Severity.INFO),
        ("nonsense", Severity.INFO),
        (99, Severity.INFO),
        (True, Severity.INFO),
    ],
)
def test_severity_parse(raw, expected):
    assert Severity.parse(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [1764633600, 1764633600000, 1764633600000000000, "1764633600", "2025-12-02T00:00:00Z", "2025-12-02T02:00:00+02:00"],
)
def test_parse_time_formats(raw):
    assert parse_time(raw) == datetime(2025, 12, 2, tzinfo=UTC)


def test_parse_time_naive_is_utc_and_bad_raises():
    assert parse_time("2025-12-02T00:00:00").tzinfo is not None
    with pytest.raises(ParseError):
        parse_time("вчора")


def test_json_parser_maps_fields_to_schema():
    r = JsonParser().parse(
        {
            "ts": "2025-12-02T10:00:00Z",
            "timestamp": "2025-12-02T10:00:05Z",
            "level": "error",
            "msg": "boom",
            "service": "payment",
            "trace_id": "abc123def456",
            "amount": 10,
        }
    )
    assert r.timestamp == datetime(2025, 12, 2, 10, tzinfo=UTC)  # час застосунку важливіший за час агента
    assert (r.severity, r.service, r.trace_id, r.body) == (Severity.ERROR, "payment", "abc123def456", "boom")
    assert r.attributes == {"amount": 10}


def test_json_parser_unwraps_fluent_bit_log_field():
    r = JsonParser().parse(
        {
            "date": 1764633600.5,
            "container_name": "/loghub-demo-order-1",
            "log": '{"level":"WARN","msg":"slow","service":"order"}',
        }
    )
    assert (r.service, r.severity, r.body) == ("order", Severity.WARN, "slow")


def test_json_parser_defaults_and_errors():
    r = JsonParser().parse('{"message": "hi"}', {"env": "demo"})
    assert (r.service, r.environment) == ("unknown", "demo")
    for bad in ("{oops", "[1,2]", {"level": "info"}):
        with pytest.raises(ParseError):
            JsonParser().parse(bad)


def test_regex_parser():
    r = RegexParser().parse("2025-12-02T10:00:00Z ERROR disk full")
    assert (r.severity, r.body) == (Severity.ERROR, "disk full")
    with pytest.raises(ParseError):
        RegexParser().parse("no match here")
    with pytest.raises(ValueError):
        RegexParser(r"(?P<time>\S+)")


def test_syslog_parser_rfc5424():
    r = SyslogParser().parse("<11>1 2025-12-02T10:00:00Z host1 billing 42 ID47 - payment failed")
    assert (r.severity, r.service, r.body, r.attributes["host"]) == (
        Severity.ERROR,
        "billing",
        "payment failed",
        "host1",
    )
    with pytest.raises(ParseError):
        SyslogParser().parse("plain text")


def test_registry_open_closed():
    reg = ParserRegistry.default()
    assert reg.formats() == ["json", "syslog", "text"]

    class CsvParser:
        def parse(self, raw, defaults=None):
            ts, lvl, msg = raw.split(";")
            return JsonParser().parse({"ts": ts, "level": lvl, "msg": msg}, defaults)

    reg.register("csv", CsvParser())  # новий формат без зміни конвеєра (NFR-08)
    assert reg.get("csv").parse("1764633600;error;x").severity == Severity.ERROR
    with pytest.raises(ParseError):
        reg.get("xml")


def test_labels_are_low_cardinality_and_safe():
    r = LogRecord(datetime.now(UTC), "m", Severity.WARN, service="Order Service!", environment="PROD")
    assert r.labels() == {"service": "unknown", "env": "prod", "level": "warn"}
    assert '"msg":"m"' in r.to_json() and r.ns() > 0
