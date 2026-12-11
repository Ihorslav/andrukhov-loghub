"""Правила сповіщень як код (ADR-06): опис у YAML, валідація, побудова LogQL."""

from __future__ import annotations

import re
from datetime import timedelta
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from loghub.common.config import load_yaml
from loghub.query.logql import LABEL_VALUE, LEVELS, quote

DURATION = re.compile(r"^(\d+)(s|m|h)$")


def parse_duration(text: str) -> timedelta:
    m = DURATION.match(text)
    if not m:
        raise ValueError(f"тривалість {text!r}: очікується формат 30s / 5m / 1h")
    n, unit = int(m[1]), m[2]
    return timedelta(seconds=n * {"s": 1, "m": 60, "h": 3600}[unit])


class Channel(BaseModel):
    type: Literal["telegram", "email", "log"]
    target: str = ""


class AlertRule(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,62}$")
    description: str = ""
    selector: dict[str, str]
    pattern: str | None = None
    threshold: int = Field(ge=0)
    window: str = "1m"
    for_: str = Field("0s", alias="for")
    suppress_for: str = "10m"
    channels: list[Channel] = Field(min_length=1)

    model_config = {"populate_by_name": True}

    @field_validator("selector")
    @classmethod
    def _selector(cls, v: dict[str, str]) -> dict[str, str]:
        if not v:
            raise ValueError("selector не може бути порожнім")
        for k, val in v.items():
            if k not in ("service", "env", "level"):
                raise ValueError(f"мітка {k!r} не підтримується (service, env, level)")
            if k == "level" and val not in LEVELS:
                raise ValueError(f"невідомий рівень {val!r}")
            if not LABEL_VALUE.match(val):
                raise ValueError(f"некоректне значення мітки {k}")
        return v

    @field_validator("window", "for_", "suppress_for")
    @classmethod
    def _dur(cls, v: str) -> str:
        parse_duration(v)
        return v

    @property
    def window_td(self) -> timedelta:
        return parse_duration(self.window)

    @property
    def for_td(self) -> timedelta:
        return parse_duration(self.for_)

    @property
    def suppress_td(self) -> timedelta:
        return parse_duration(self.suppress_for)

    def query(self) -> str:
        """LogQL: кількість відповідних записів у вікні (Information Expert)."""
        sel = "{" + ",".join(f"{k}={quote(v)}" for k, v in sorted(self.selector.items())) + "}"
        if self.pattern:
            sel += f" |= {quote(self.pattern)}"
        return f"sum(count_over_time({sel} [{self.window}]))"


def load_rules(path: str | Path) -> list[AlertRule]:
    """Завантажує всі *.yaml з каталогу або один файл; ідентифікатори мають бути унікальні."""
    p = Path(path)
    files = sorted(p.glob("*.yaml")) + sorted(p.glob("*.yml")) if p.is_dir() else [p]
    rules: list[AlertRule] = []
    for f in files:
        rules += [AlertRule.model_validate(r) for r in load_yaml(f).get("rules", [])]
    ids = [r.id for r in rules]
    dup = {i for i in ids if ids.count(i) > 1}
    if dup:
        raise ValueError(f"дубльовані ідентифікатори правил: {sorted(dup)}")
    return rules
