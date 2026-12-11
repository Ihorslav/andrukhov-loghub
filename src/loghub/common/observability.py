"""Метрики самої платформи (Prometheus) та журналювання сервісів у JSON."""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime

from fastapi import FastAPI, Response
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, generate_latest


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return json.dumps(
            {
                "ts": datetime.now(UTC).isoformat(),
                "level": record.levelname,
                "logger": record.name,
                "msg": record.getMessage(),
            },
            ensure_ascii=False,
        )


def setup_logging(level: str = "INFO") -> None:
    h = logging.StreamHandler(sys.stdout)
    h.setFormatter(JsonFormatter())
    logging.basicConfig(level=level, handlers=[h], force=True)
    logging.getLogger("httpx").setLevel(logging.WARNING)  # не журналювати кожен запит до Loki


def add_health_and_metrics(app: FastAPI, registry: CollectorRegistry, ready=lambda: True) -> None:
    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> dict:
        return {"status": "ok"}

    @app.get("/readyz", include_in_schema=False)
    async def readyz(response: Response) -> dict:
        ok = await ready() if callable(ready) and _is_coro(ready) else ready()
        response.status_code = 200 if ok else 503
        return {"ready": bool(ok)}

    @app.get("/metrics", include_in_schema=False)
    async def metrics() -> Response:
        return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)


def _is_coro(fn) -> bool:
    import inspect

    return inspect.iscoroutinefunction(fn)
