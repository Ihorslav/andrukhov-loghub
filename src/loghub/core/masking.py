"""Маскування персональних даних до запису у сховище (ADR-05, NFR-02).

Шаблон Chain of Responsibility: Masker послідовно застосовує незалежні правила MaskingRule.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any

from .domain import LogRecord


def luhn_ok(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
        alt = not alt
    return total % 10 == 0


@dataclass(frozen=True)
class MaskingRule:
    name: str
    regex: re.Pattern[str]
    replacement: str
    check: Callable[[str], bool] | None = None

    def apply(self, text: str) -> tuple[str, int]:
        count = 0

        def sub(m: re.Match[str]) -> str:
            nonlocal count
            if self.check and not self.check(m.group(0)):
                return m.group(0)
            count += 1
            return self.replacement

        return self.regex.sub(sub, text), count


def _card_check(s: str) -> bool:
    digits = re.sub(r"\D", "", s)
    return 13 <= len(digits) <= 19 and luhn_ok(digits)


DEFAULT_RULES = (
    MaskingRule("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[EMAIL]"),
    MaskingRule("iban", re.compile(r"\bUA\d{27}\b"), "[IBAN]"),
    MaskingRule("card", re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)"), "[CARD]", _card_check),
    MaskingRule(
        "phone",
        re.compile(r"(?<![\d+])(?:\+?38[\s-]?)?\(?0[\s-]?\d{2}\)?[\s-]?\d{3}[\s-]?\d{2}[\s-]?\d{2}(?!\d)"),
        "[PHONE]",
    ),
)
SECRET_KEYS = re.compile(r"pass(word)?|secret|token|api[_-]?key|authorization|cookie", re.I)


class Masker:
    def __init__(self, rules: tuple[MaskingRule, ...] = DEFAULT_RULES) -> None:
        self.rules = rules
        self.stats: dict[str, int] = {r.name: 0 for r in rules}

    def mask_text(self, text: str) -> str:
        for rule in self.rules:
            text, n = rule.apply(text)
            self.stats[rule.name] += n
        return text

    def _mask_value(self, key: str, value: Any) -> Any:
        if SECRET_KEYS.search(key):
            return "[REDACTED]"
        if isinstance(value, str):
            return self.mask_text(value)
        if isinstance(value, dict):
            return {k: self._mask_value(k, v) for k, v in value.items()}
        if isinstance(value, list):
            return [self._mask_value(key, v) for v in value]
        return value

    def apply(self, record: LogRecord) -> LogRecord:
        return replace(
            record,
            body=self.mask_text(record.body),
            attributes={k: self._mask_value(k, v) for k, v in record.attributes.items()},
        )
