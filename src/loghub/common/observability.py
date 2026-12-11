"""Метрики самої платформи (Prometheus) та журналювання сервісів у JSON."""

from __future__ import annotations

import json
import logging
import sys
import time
from datetime import UTC, datetime

from fastapi import FastAPI, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Histogram, generate_latest

_SKIP = {"/metrics", "/healthz", "/readyz"}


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


def add_http_metrics(app: FastAPI, registry: CollectorRegistry) -> None:
    """RED-метрики HTTP (Rate, Errors, Duration) для дашборда й алертів (ЛР5).

    Мітка route — шаблон маршруту FastAPI (/api/v1/traces/{trace_id}), а не фактичний шлях,
    щоб кардинальність не росла з кожним trace_id.
    """
    requests = Counter(
        "loghub_http_requests_total", "HTTP-запити", ["method", "route", "code"], registry=registry
    )
    duration = Histogram(
        "loghub_http_request_duration_seconds",
        "Тривалість HTTP-запиту",
        ["method", "route"],
        buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
        registry=registry,
    )

    @app.middleware("http")
    async def red_metrics(request: Request, call_next):
        started = time.perf_counter()
        code = 500
        try:
            response = await call_next(request)
            code = response.status_code
            return response
        finally:
            route = request.scope.get("route")
            path = getattr(route, "path", "unmatched")
            if path not in _SKIP:
                requests.labels(request.method, path, str(code)).inc()
                duration.labels(request.method, path).observe(time.perf_counter() - started)


def add_health_and_metrics(app: FastAPI, registry: CollectorRegistry, ready=lambda: True) -> None:
    add_http_metrics(app, registry)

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
