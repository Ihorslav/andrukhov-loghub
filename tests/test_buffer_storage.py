"""TC-S: буферизація, формат Loki Push API, спул і повтори (NFR-04)."""
import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from loghub.core.domain import LogRecord, Severity
from loghub.ingest.buffer import BatchBuffer, to_streams
from loghub.ingest.storage import LokiWriter, MemoryStorage

T0 = datetime(2025, 12, 2, tzinfo=UTC)


def rec(sec, svc="order", sev=Severity.INFO):
    return LogRecord(T0 + timedelta(seconds=sec), f"m{sec}", sev, service=svc)


def test_streams_grouped_by_labels_and_sorted():
    streams = to_streams([rec(3), rec(1, "payment"), rec(2), rec(0, "order", Severity.ERROR)])
    by = {(s["stream"]["service"], s["stream"]["level"]): s["values"] for s in streams}
    assert len(streams) == 3
    assert [json.loads(v[1])["msg"] for v in by[("order", "info")]] == ["m2", "m3"]
    assert all(int(a[0]) < int(b[0]) for a, b in zip(by[("order", "info")], by[("order", "info")][1:], strict=False))


def test_batch_buffer_size_and_time():
    now = [0.0]
    b = BatchBuffer(max_size=3, flush_interval=1.0, clock=lambda: now[0])
    assert not b.add(rec(0)) and not b.add(rec(1))
    assert b.add(rec(2)) and len(b.drain()) == 3 and len(b) == 0
    b.add(rec(3))
    now[0] = 1.5
    assert b.ready()


def transport(statuses, seen):
    it = iter(statuses)

    def handler(request):
        seen.append(json.loads(request.content))
        code = next(it, 204)
        if code == "error":
            raise httpx.ConnectError("refused")
        return httpx.Response(code)

    return httpx.MockTransport(handler)


@pytest.mark.anyio
async def test_loki_writer_retries_then_succeeds(tmp_path):
    seen = []
    w = LokiWriter("http://loki:3100", tmp_path, httpx.AsyncClient(transport=transport([503, "error", 204], seen)),
                   backoff=0)
    await w.push(to_streams([rec(1)]))
    assert len(seen) == 3 and w.spooled() == 0


@pytest.mark.anyio
async def test_loki_down_spools_and_replays_without_loss(tmp_path):
    seen = []
    w = LokiWriter("http://loki:3100", tmp_path, httpx.AsyncClient(transport=transport([503] * 7, seen)),
                   retries=3, backoff=0)
    await w.push(to_streams([rec(1)]))
    await w.push(to_streams([rec(2)]))
    assert w.spooled() == 2
    assert await w.replay_spool() == 0 and w.spooled() == 2  # Loki ще недоступний
    assert await w.replay_spool() == 2 and w.spooled() == 0  # Loki відновився
    msgs = [json.loads(v[1])["msg"] for p in seen[-2:] for s in p["streams"] for v in s["values"]]
    assert msgs == ["m1", "m2"]  # порядок збережено


@pytest.mark.anyio
async def test_loki_4xx_not_retried(tmp_path):
    seen = []
    w = LokiWriter("http://loki:3100", tmp_path, httpx.AsyncClient(transport=transport([400], seen)), backoff=0)
    await w.push(to_streams([rec(1)]))
    assert len(seen) == 1 and w.spooled() == 0


@pytest.mark.anyio
async def test_large_batch_split_under_loki_limit(tmp_path):
    """Регресійний тест дефекту, виявленого навантажувальним тестом: пакет > 4 МБ відхилявся Loki."""
    seen = []
    w = LokiWriter("http://loki:3100", tmp_path, httpx.AsyncClient(transport=transport([], seen)), backoff=0)
    big = [LogRecord(T0 + timedelta(milliseconds=i), "x" * 900, service=f"s{i % 3}") for i in range(6000)]
    await w.push(to_streams(big))
    sizes = [len(json.dumps(p)) for p in seen]
    assert len(seen) >= 6 and max(sizes) < 1_200_000
    assert sum(len(s["values"]) for p in seen for s in p["streams"]) == 6000


@pytest.mark.anyio
async def test_spooled_oversized_batch_is_split_on_replay(tmp_path):
    seen = []
    w = LokiWriter("http://loki:3100", tmp_path, httpx.AsyncClient(transport=transport([], seen)), backoff=0)
    big = to_streams([LogRecord(T0 + timedelta(milliseconds=i), "y" * 900) for i in range(3000)])
    (tmp_path / "1-old.json").write_text(json.dumps({"streams": big}))
    assert await w.replay_spool() == 1 and len(seen) >= 3 and w.spooled() == 0


@pytest.mark.anyio
async def test_memory_storage():
    m = MemoryStorage()
    await m.push(to_streams([rec(1)]))
    assert m.lines()[0]["_labels"]["service"] == "order"
