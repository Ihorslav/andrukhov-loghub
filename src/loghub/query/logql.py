"""Побудова запитів LogQL з параметрів фільтра з екрануванням (захист від ін'єкцій)."""

from __future__ import annotations

import re
from dataclasses import dataclass

LABEL_VALUE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,62}$")
TRACE_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")
LEVELS = ("trace", "debug", "info", "warn", "error", "fatal")


class QueryError(ValueError):
    pass


def quote(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


@dataclass
class SearchFilter:
    service: str | None = None
    env: str | None = None
    level: str | None = None  # мінімальний рівень
    text: str | None = None
    trace_id: str | None = None


def build_selector(f: SearchFilter) -> str:
    matchers = []
    for name, value in (("service", f.service), ("env", f.env)):
        if value:
            if not LABEL_VALUE.match(value):
                raise QueryError(f"некоректне значення {name}")
            matchers.append(f"{name}={quote(value)}")
    if f.level:
        if f.level not in LEVELS:
            raise QueryError("невідомий рівень")
        matchers.append(f"level=~{quote('|'.join(LEVELS[LEVELS.index(f.level) :]))}")
    if not matchers:
        matchers.append('service=~".+"')  # Loki вимагає хоча б один непорожній матчер
    return "{" + ",".join(matchers) + "}"


def build_query(f: SearchFilter) -> str:
    q = build_selector(f)
    if f.trace_id:
        if not TRACE_ID.match(f.trace_id):
            raise QueryError("некоректний trace_id")
        q += f" |= {quote(f.trace_id)} | json | trace_id={quote(f.trace_id)}"
    if f.text:
        if len(f.text) > 200:
            raise QueryError("текст пошуку довший за 200 символів")
        q += f" |= {quote(f.text)}"
    return q
