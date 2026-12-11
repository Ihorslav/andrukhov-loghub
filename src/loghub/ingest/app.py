"""ingest-service: POST /api/v1/logs (UC-01, UC-02)."""

from __future__ import annotations

import asyncio
import contextlib
import json
import time
from dataclasses import dataclass

from fastapi import FastAPI, Header, HTTPException, Request, status
from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram
from pydantic import BaseModel

from loghub.common.config import env, load_yaml, secret_matches
from loghub.common.observability import add_health_and_metrics, setup_logging
from loghub.core.masking import Masker
from loghub.core.parsing import ParserRegistry

from .buffer import BatchBuffer
from .pipeline import IngestPipeline
from .storage import LokiWriter, StorageGateway

MAX_BODY = 1_048_576
MAX_RECORDS = 1000
MAX_BUFFERED = 50_000  # зворотний тиск: агент повторить надсилання пізніше


@dataclass
class Source:
    name: str
    format: str
    api_key_sha256: str
    environment: str = "dev"
    retention_days: int = 14
    enabled: bool = True


class Ack(BaseModel):
    accepted: int
    rejected: int
    errors: list[str] = []


def load_sources(path: str) -> list[Source]:
    data = load_yaml(path)
    sources = [Source(**s) for s in data.get("sources", [])]
    for s in sources:
        if not 1 <= s.retention_days <= 30:
            raise ValueError(f"{s.name}: retention_days має бути 1..30 (NFR-11)")
    return sources


def create_app(
    sources: list[Source],
    storage: StorageGateway,
    buffer: BatchBuffer | None = None,
    registry: ParserRegistry | None = None,
    flush_period: float = 1.0,
) -> FastAPI:
    metrics = CollectorRegistry()
    m_records = Counter(
        "loghub_ingest_records_total", "Прийняті/відхилені записи", ["source", "result"], registry=metrics
    )
    m_latency = Histogram("loghub_ingest_request_seconds", "Тривалість обробки запиту", registry=metrics)
    m_buffer = Gauge("loghub_ingest_buffer_size", "Записів у буфері", registry=metrics)
    m_spool = Gauge("loghub_ingest_spool_batches", "Пакетів у спулі", registry=metrics)

    reg = registry or ParserRegistry.default()
    pipeline = IngestPipeline(reg, Masker(), buffer if buffer is not None else BatchBuffer(), storage)

    async def flusher() -> None:
        while True:
            await asyncio.sleep(flush_period)
            with contextlib.suppress(Exception):
                if pipeline.buffer.ready():
                    await pipeline.flush()
                if isinstance(storage, LokiWriter):
                    await storage.replay_spool()
                    m_spool.set(storage.spooled())
            m_buffer.set(len(pipeline.buffer))

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI):
        task = asyncio.create_task(flusher())
        yield
        task.cancel()
        await pipeline.wait_idle()
        await pipeline.flush()

    app = FastAPI(title="LogHub ingest-service", version="0.1.0", lifespan=lifespan)
    app.state.pipeline = pipeline
    add_health_and_metrics(app, metrics)

    def authenticate(key: str | None) -> Source:
        for s in sources:
            if s.enabled and secret_matches(key, s.api_key_sha256):
                return s
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "невірний API-ключ")

    @app.post(
        "/api/v1/logs",
        response_model=Ack,
        status_code=status.HTTP_202_ACCEPTED,
        summary="Прийняти пакет записів журналу",
    )
    async def post_logs(request: Request, x_api_key: str | None = Header(default=None)) -> Ack:
        started = time.perf_counter()
        source = authenticate(x_api_key)
        if int(request.headers.get("content-length") or 0) > MAX_BODY:
            raise HTTPException(413, "пакет більший за 1 МБ")
        body = await request.body()
        if len(body) > MAX_BODY:
            raise HTTPException(413, "пакет більший за 1 МБ")
        try:
            payload = json.loads(body)
        except json.JSONDecodeError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "тіло запиту не є JSON") from exc
        items = payload.get("records") if isinstance(payload, dict) else payload
        if not isinstance(items, list):
            items = [payload]
        if len(items) > MAX_RECORDS:
            raise HTTPException(413, f"більше {MAX_RECORDS} записів")
        if len(pipeline.buffer) >= MAX_BUFFERED:
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "буфер переповнений, повторіть пізніше",
                headers={"Retry-After": "5"},
            )
        records, res = pipeline.process(items, source.format, {"env": source.environment})
        await pipeline.submit(records)
        m_records.labels(source.name, "accepted").inc(res.accepted)
        m_records.labels(source.name, "rejected").inc(res.rejected)
        m_latency.observe(time.perf_counter() - started)
        return Ack(accepted=res.accepted, rejected=res.rejected, errors=res.errors)

    return app


def main() -> FastAPI:  # точка входу для uvicorn --factory
    setup_logging(env("LOG_LEVEL", "INFO"))
    storage = LokiWriter(env("LOKI_URL", "http://loki:3100"), env("SPOOL_DIR", "/var/lib/loghub/spool"))
    buf = BatchBuffer(int(env("BATCH_SIZE", "500")), float(env("FLUSH_INTERVAL", "1.0")))
    return create_app(load_sources(env("SOURCES_FILE", "/etc/loghub/sources.yaml")), storage, buf)
