"""Буферизація записів у пакети (Pure Fabrication)."""

from __future__ import annotations

import time
from collections import defaultdict

from loghub.core.domain import LogRecord

Streams = list[dict]


def to_streams(records: list[LogRecord]) -> Streams:
    """Групує за мітками та сортує за часом — Loki вимагає впорядкованих потоків."""
    groups: dict[tuple, list[LogRecord]] = defaultdict(list)
    for r in records:
        groups[tuple(sorted(r.labels().items()))].append(r)
    streams = []
    for key, items in groups.items():
        items.sort(key=lambda r: r.timestamp)
        streams.append({"stream": dict(key), "values": [[str(r.ns()), r.to_json()] for r in items]})
    return streams


class BatchBuffer:
    def __init__(self, max_size: int = 500, flush_interval: float = 1.0, clock=time.monotonic) -> None:
        self.max_size = max_size
        self.flush_interval = flush_interval
        self._clock = clock
        self._items: list[LogRecord] = []
        self._since = clock()

    def __len__(self) -> int:
        return len(self._items)

    def add(self, record: LogRecord) -> bool:
        """Додає запис; повертає True, якщо пакет готовий до скидання."""
        if not self._items:
            self._since = self._clock()
        self._items.append(record)
        return self.ready()

    def ready(self) -> bool:
        return len(self._items) >= self.max_size or (
            bool(self._items) and self._clock() - self._since >= self.flush_interval
        )

    def drain(self) -> list[LogRecord]:
        items, self._items = self._items, []
        return items
