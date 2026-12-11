"""query-service: пошук (UC-03) і перегляд запиту за trace_id (UC-04) з RBAC (NFR-01)."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import IntEnum

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Query, status
from prometheus_client import CollectorRegistry, Counter, Histogram

from loghub.common.config import env, load_yaml, secret_matches
from loghub.common.observability import add_health_and_metrics, setup_logging

from .logql import QueryError, SearchFilter, build_query

MAX_RANGE = timedelta(days=30)


class Role(IntEnum):
    VIEWER = 1
    OPERATOR = 2
    ADMIN = 3


@dataclass
class User:
    login: str
    role: Role
    token_sha256: str


def load_users(path: str) -> list[User]:
    return [User(u["login"], Role[u["role"]], u["token_sha256"]) for u in load_yaml(path).get("users", [])]


class LokiClient:
    def __init__(self, base_url: str, client: httpx.AsyncClient | None = None) -> None:
        self.base = base_url.rstrip("/")
        self.client = client or httpx.AsyncClient(timeout=30)

    async def query_range(self, query: str, start: datetime, end: datetime, limit: int) -> list[dict]:
        params = {
            "query": query,
            "start": str(int(start.timestamp() * 1e9)),
            "end": str(int(end.timestamp() * 1e9)),
            "limit": str(limit),
            "direction": "backward",
        }
        resp = await self.client.get(self.base + "/loki/api/v1/query_range", params=params)
        if resp.status_code != 200:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Loki: {resp.text[:200]}")
        out = []
        for stream in resp.json()["data"]["result"]:
            for ts, line in stream["values"]:
                try:
                    doc = json.loads(line)
                except json.JSONDecodeError:
                    doc = {"msg": line}
                out.append({**stream["stream"], **doc, "_ns": int(ts)})
        out.sort(key=lambda r: r["_ns"], reverse=True)
        return out[:limit]

    async def ready(self) -> bool:
        try:
            return (await self.client.get(self.base + "/ready")).status_code == 200
        except httpx.HTTPError:
            return False


def create_app(users: list[User], loki: LokiClient) -> FastAPI:
    metrics = CollectorRegistry()
    m_q = Counter("loghub_query_requests_total", "Пошукові запити", ["endpoint", "code"], registry=metrics)
    m_lat = Histogram("loghub_query_seconds", "Тривалість пошуку", registry=metrics)
    app = FastAPI(title="LogHub query-service", version="0.1.0")
    add_health_and_metrics(app, metrics, loki.ready)

    def current_user(authorization: str | None = Header(default=None)) -> User:
        token = authorization.removeprefix("Bearer ").strip() if authorization else None
        for u in users:
            if secret_matches(token, u.token_sha256):
                return u
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "потрібна автентифікація", headers={"WWW-Authenticate": "Bearer"}
        )

    def require(role: Role):
        def dep(user: User = Depends(current_user)) -> User:
            if user.role < role:
                raise HTTPException(status.HTTP_403_FORBIDDEN, "недостатньо прав")
            return user

        return dep

    async def run(endpoint: str, f: SearchFilter, start: datetime, end: datetime, limit: int) -> dict:
        t0 = time.perf_counter()
        if end <= start or end - start > MAX_RANGE:
            m_q.labels(endpoint, "400").inc()
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "некоректний проміжок часу (до 30 днів)")
        try:
            q = build_query(f)
        except QueryError as exc:
            m_q.labels(endpoint, "400").inc()
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
        items = await loki.query_range(q, start, end, limit)
        m_lat.observe(time.perf_counter() - t0)
        m_q.labels(endpoint, "200").inc()
        return {"query": q, "count": len(items), "items": items}

    @app.get("/api/v1/search", summary="Пошук записів за фільтрами")
    async def search(
        service: str | None = None,
        env_: str | None = Query(None, alias="env"),
        level: str | None = None,
        text: str | None = None,
        trace_id: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = Query(100, ge=1, le=1000),
        _: User = Depends(require(Role.VIEWER)),
    ) -> dict:
        end = end or datetime.now(UTC)
        start = start or end - timedelta(hours=1)
        return await run("search", SearchFilter(service, env_, level, text, trace_id), start, end, limit)

    @app.get("/api/v1/traces/{trace_id}", summary="Усі записи одного запиту за trace_id")
    async def trace(
        trace_id: str, hours: int = Query(24, ge=1, le=720), _: User = Depends(require(Role.VIEWER))
    ) -> dict:
        end = datetime.now(UTC)
        res = await run("trace", SearchFilter(trace_id=trace_id), end - timedelta(hours=hours), end, 1000)
        res["items"].sort(key=lambda r: r["_ns"])  # хронологічно: шлях запиту між сервісами
        res["services"] = sorted({r.get("service", "?") for r in res["items"]})
        return res

    return app


def main() -> FastAPI:
    setup_logging(env("LOG_LEVEL", "INFO"))
    return create_app(
        load_users(env("USERS_FILE", "/etc/loghub/users.yaml")), LokiClient(env("LOKI_URL", "http://loki:3100"))
    )
