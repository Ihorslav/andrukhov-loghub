"""TC-I: API приймання (UC-01): автентифікація, обмеження, маскування, запис у сховище."""

import json

import pytest
from fastapi.testclient import TestClient

from loghub.common.config import sha256
from loghub.ingest.app import Source, create_app, load_sources
from loghub.ingest.buffer import BatchBuffer
from loghub.ingest.storage import MemoryStorage

KEY = "test-key"


@pytest.fixture
def env():
    storage = MemoryStorage()
    app = create_app([Source("demo", "json", sha256(KEY), "demo")], storage, BatchBuffer(max_size=2), flush_period=3600)
    with TestClient(app) as client:
        yield client, storage, app


def post(client, body, key=KEY):
    return client.post("/api/v1/logs", content=json.dumps(body), headers={"X-Api-Key": key} if key else {})


def test_accepts_batch_and_masks_before_storage(env):
    client, storage, _ = env
    r = post(
        client,
        [
            {"level": "error", "msg": "fail for a@b.com", "service": "payment"},
            {"level": "info", "msg": "ok", "service": "payment", "password": "123"},
        ],
    )
    assert r.status_code == 202 and r.json() == {"accepted": 2, "rejected": 0, "errors": []}
    client.portal.call(env[2].state.pipeline.wait_idle)  # фонове скидання буфера
    lines = storage.lines()
    assert {x["msg"] for x in lines} == {"fail for [EMAIL]", "ok"}
    assert any(x.get("attrs", {}).get("password") == "[REDACTED]" for x in lines)
    assert {x["_labels"]["env"] for x in lines} == {"demo"}


def test_records_envelope_and_partial_reject(env):
    client, _, _ = env
    r = post(client, {"records": [{"msg": "a"}, {"level": "info"}, "not-json"]})
    assert r.json()["accepted"] == 1 and r.json()["rejected"] == 2 and len(r.json()["errors"]) == 2


@pytest.mark.parametrize("key", [None, "wrong"])
def test_rejects_without_valid_key(env, key):
    assert post(env[0], [{"msg": "x"}], key).status_code == 401


def test_rejects_too_large_and_too_many(env):
    client = env[0]
    assert post(client, [{"msg": "x" * 1_100_000}]).status_code == 413
    assert post(client, [{"msg": "x"}] * 1001).status_code == 413
    bad = client.post("/api/v1/logs", content="{oops", headers={"X-Api-Key": KEY})
    assert bad.status_code == 400


def test_buffer_flushed_on_shutdown(env):
    client, storage, app = env
    post(client, [{"msg": "one"}])
    assert storage.streams == []  # ще в буфері (max_size=2)
    client.__exit__(None, None, None)
    assert storage.lines()[0]["msg"] == "one"


def test_backpressure_when_buffer_full(env, monkeypatch):
    client, _, _ = env
    monkeypatch.setattr("loghub.ingest.app.MAX_BUFFERED", 1)
    post(client, [{"msg": "one"}])
    r = post(client, [{"msg": "two"}])
    assert r.status_code == 503 and r.headers["Retry-After"] == "5"


def test_health_metrics_openapi(env):
    client = env[0]
    post(client, [{"msg": "x"}])
    assert client.get("/healthz").json() == {"status": "ok"}
    assert client.get("/readyz").status_code == 200
    assert 'loghub_ingest_records_total{result="accepted",source="demo"} 1.0' in client.get("/metrics").text
    assert "/api/v1/logs" in client.get("/openapi.json").json()["paths"]


def test_load_sources(tmp_path, monkeypatch):
    monkeypatch.setenv("H", "abc")
    f = tmp_path / "s.yaml"
    f.write_text("sources:\n  - {name: a, format: json, api_key_sha256: ${H}}\n")
    assert load_sources(str(f))[0].api_key_sha256 == "abc"
    f.write_text("sources:\n  - {name: a, format: json, api_key_sha256: x, retention_days: 60}\n")
    with pytest.raises(ValueError):
        load_sources(str(f))


def test_red_metrics_count_status_codes(env):
    client = env[0]
    post(client, [{"msg": "x"}], key=None)  # без ключа → 401
    body = client.get("/metrics").text
    assert 'loghub_http_requests_total{code="401",method="POST",route="/api/v1/logs"}' in body
    assert "loghub_http_request_duration_seconds_bucket" in body
    assert 'route="/metrics"' not in body
