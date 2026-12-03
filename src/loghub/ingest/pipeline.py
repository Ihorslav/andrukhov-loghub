"""Конвеєр приймання (Pipes and Filters): розбір → нормалізація → маскування → буфер."""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field

from loghub.core.domain import LogRecord
from loghub.core.masking import Masker
from loghub.core.parsing import ParseError, ParserRegistry

from .buffer import BatchBuffer, to_streams
from .storage import StorageGateway

log = logging.getLogger("loghub.pipeline")


@dataclass
class Result:
    accepted: int = 0
    rejected: int = 0
    errors: list[str] = field(default_factory=list)


class IngestPipeline:
    def __init__(self, registry: ParserRegistry, masker: Masker, buffer: BatchBuffer,
                 storage: StorageGateway) -> None:
        self.registry = registry
        self.masker = masker
        self.buffer = buffer
        self.storage = storage
        self._lock = asyncio.Lock()
        self._task: asyncio.Task | None = None

    def process(self, raw_items: list, fmt: str, defaults: dict[str, str]) -> tuple[list[LogRecord], Result]:
        parser = self.registry.get(fmt)
        out: list[LogRecord] = []
        res = Result()
        for i, raw in enumerate(raw_items):
            try:
                out.append(self.masker.apply(parser.parse(raw, defaults)))
                res.accepted += 1
            except ParseError as exc:
                res.rejected += 1
                if len(res.errors) < 10:
                    res.errors.append(f"#{i}: {exc}")
        return out, res

    async def submit(self, records: list[LogRecord]) -> None:
        """Додає записи в буфер; скидання у сховище виконується у фоні, не затримуючи відповідь."""
        ready = False
        for r in records:
            ready = self.buffer.add(r) or ready
        if ready and (self._task is None or self._task.done()):
            self._task = asyncio.create_task(self.flush())

    async def wait_idle(self) -> None:
        if self._task is not None:
            await self._task

    async def flush(self) -> int:
        async with self._lock:
            items = self.buffer.drain()
            if items:
                await self.storage.push(to_streams(items))
            return len(items)
