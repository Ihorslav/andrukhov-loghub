"""Шлюз до сховища. Шаблони Adapter + Protected Variations: StorageGateway / LokiWriter."""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from pathlib import Path
from typing import Protocol

import httpx

log = logging.getLogger("loghub.storage")


class StorageError(RuntimeError):
    pass


MAX_PUSH_BYTES = 1_000_000  # Loki відхиляє gRPC-повідомлення > 4 МБ; беремо запас


def split_streams(streams: list[dict], max_bytes: int = MAX_PUSH_BYTES) -> list[list[dict]]:
    """Ділить потоки на частини, серіалізований розмір яких не перевищує max_bytes."""
    parts: list[list[dict]] = []
    cur: dict[tuple, dict] = {}
    size = 0
    for s in streams:
        key = tuple(sorted(s["stream"].items()))
        for v in s["values"]:
            n = len(v[1].encode()) + 40
            if size + n > max_bytes and cur:
                parts.append(list(cur.values()))
                cur, size = {}, 0
            cur.setdefault(key, {"stream": s["stream"], "values": []})["values"].append(v)
            size += n
    if cur:
        parts.append(list(cur.values()))
    return parts


class StorageGateway(Protocol):
    async def push(self, streams: list[dict]) -> None: ...


class MemoryStorage:
    """Тестовий двійник сховища."""

    def __init__(self) -> None:
        self.streams: list[dict] = []

    async def push(self, streams: list[dict]) -> None:
        self.streams.extend(streams)

    def lines(self) -> list[dict]:
        return [json.loads(v[1]) | {"_labels": s["stream"]} for s in self.streams for v in s["values"]]


class LokiWriter:
    """Адаптер до Loki Push API зі спулом на диску та повторними спробами (NFR-04)."""

    def __init__(
        self,
        base_url: str,
        spool_dir: str | Path,
        client: httpx.AsyncClient | None = None,
        retries: int = 3,
        backoff: float = 0.5,
        tenant: str | None = None,
    ) -> None:
        self.url = base_url.rstrip("/") + "/loki/api/v1/push"
        self.spool = Path(spool_dir)
        self.spool.mkdir(parents=True, exist_ok=True)
        self.client = client or httpx.AsyncClient(timeout=10)
        self.retries = retries
        self.backoff = backoff
        self.headers = {"X-Scope-OrgID": tenant} if tenant else {}

    async def _send(self, payload: dict) -> None:
        resp = await self.client.post(self.url, json=payload, headers=self.headers)
        if resp.status_code >= 500 or resp.status_code == 429:
            raise StorageError(f"Loki {resp.status_code}")
        if resp.status_code >= 400:  # помилка даних: повтор не допоможе
            log.error("Loki відхилив пакет: %s %s", resp.status_code, resp.text[:200])

    async def push(self, streams: list[dict]) -> None:
        for part in split_streams(streams):
            await self._push_part(part)

    async def _push_part(self, streams: list[dict]) -> None:
        payload = {"streams": streams}
        for attempt in range(self.retries):
            try:
                await self._send(payload)
                return
            except (httpx.HTTPError, StorageError) as exc:
                log.warning("спроба %d надсилання в Loki невдала: %s", attempt + 1, exc)
                await asyncio.sleep(self.backoff * 2**attempt)
        self._to_spool(payload)

    def _to_spool(self, payload: dict) -> None:
        name = self.spool / f"{time.time_ns()}-{uuid.uuid4().hex[:8]}.json"
        tmp = name.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        tmp.rename(name)  # атомарний запис
        log.error("пакет збережено у спул: %s", name.name)

    def spooled(self) -> int:
        return len(list(self.spool.glob("*.json")))

    async def replay_spool(self) -> int:
        """Повторно надсилає пакети зі спулу в порядку створення."""
        sent = 0
        for f in sorted(self.spool.glob("*.json")):
            try:
                for part in split_streams(json.loads(f.read_text(encoding="utf-8"))["streams"]):
                    await self._send({"streams": part})
            except (httpx.HTTPError, StorageError):
                break
            f.unlink()
            sent += 1
        return sent
