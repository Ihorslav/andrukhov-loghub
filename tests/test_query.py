"""TC-Q: побудова LogQL, RBAC і пошук (UC-03, UC-04, NFR-01, NFR-03)."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from loghub.common.config import sha256
from loghub.query.app import LokiClient, Role, User, create_app
from loghub.query.logql import QueryError, SearchFilter, build_query


def test_build_query_variants():
    assert build_query(SearchFilter()) == '{service=~".+"}'
    assert (
        build_query(SearchFilter(service="payment", level="warn", text="timeout"))
        == '{service="payment",level=~"warn|error|fatal"} |= "timeout"'
    )
    assert (
        build_query(SearchFilter(trace_id="4bf92f3577b34da6"))
        == '{service=~".+"} |= "4bf92f3577b34da6" | json | trace_id="4bf92f3577b34da6"'
    )


def test_text_is_escaped():
    assert build_query(SearchFilter(text='a" } or {x="')) == '{service=~".+"} |= "a\\" } or {x=\\""'


@pytest.mark.parametrize(
    "f",
    [
        SearchFilter(service='x"}'),
        SearchFilter(level="loud"),
        SearchFilter(trace_id="bad id!"),
        SearchFilter(text="x" * 201),
    ],
)
def test_injection_and_invalid_rejected(f):
    with pytest.raises(QueryError):
        build_query(f)


LOKI_RESULT = {
    "data": {
        "result": [
            {
                "stream": {"service": "order", "level": "info"},
                "values": [["1000", json.dumps({"msg": "order created", "trace_id": "t1t1t1t1t1"})]],
            },
            {
                "stream": {"service": "payment", "level": "error"},
                "values": [["3000", json.dumps({"msg": "timeout", "trace_id": "t1t1t1t1t1"})], ["2000", "plain line"]],
            },
        ]
    }
}


@pytest.fixture
def client():
    seen = []

    def handler(request):
        seen.append(request)
        if request.url.path == "/ready":
            return httpx.Response(200, text="ready")
        return httpx.Response(200, json=LOKI_RESULT)

    loki = LokiClient("http://loki:3100", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    users = [User("v", Role.VIEWER, sha256("vt")), User("a", Role.ADMIN, sha256("at"))]
    with TestClient(create_app(users, loki)) as c:
        c.seen = seen
        yield c


def auth(t="vt"):
    return {"Authorization": f"Bearer {t}"}


def test_search_requires_auth(client):
    assert client.get("/api/v1/search").status_code == 401
    assert client.get("/api/v1/search", headers=auth("nope")).status_code == 401


def test_search_returns_newest_first(client):
    r = client.get("/api/v1/search", params={"service": "payment", "level": "error", "limit": 2}, headers=auth())
    body = r.json()
    assert r.status_code == 200 and body["count"] == 2
    assert [i["_ns"] for i in body["items"]] == [3000, 2000]
    assert body["items"][1]["msg"] == "plain line"
    assert client.seen[-1].url.params["query"] == '{service="payment",level=~"error|fatal"}'


def test_search_validation(client):
    assert client.get("/api/v1/search", params={"service": "BAD NAME"}, headers=auth()).status_code == 400
    p = {"start": "2025-12-02T00:00:00Z", "end": "2025-11-01T00:00:00Z"}
    assert client.get("/api/v1/search", params=p, headers=auth()).status_code == 400
    assert client.get("/api/v1/search", params={"limit": 5000}, headers=auth()).status_code == 422


def test_trace_view_is_chronological_across_services(client):
    body = client.get("/api/v1/traces/t1t1t1t1t1", headers=auth()).json()
    assert [i["_ns"] for i in body["items"]] == [1000, 2000, 3000]
    assert body["services"] == ["order", "payment"]


def test_ready_and_metrics(client):
    assert client.get("/readyz").json() == {"ready": True}
    client.get("/api/v1/search", headers=auth())
    assert 'loghub_query_requests_total{code="200",endpoint="search"}' in client.get("/metrics").text


def test_loki_error_maps_to_502():
    loki = LokiClient("http://l", httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(500))))
    with TestClient(create_app([User("v", Role.VIEWER, sha256("vt"))], loki)) as c:
        assert c.get("/api/v1/search", headers=auth()).status_code == 502
        assert c.get("/readyz").status_code == 503
