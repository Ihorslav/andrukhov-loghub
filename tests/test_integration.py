"""TC-E2E: інтеграційні тести на запущеній платформі (docker compose up). Запуск: pytest -m integration"""

import os
import subprocess
import time
import uuid

import httpx
import pytest

pytestmark = pytest.mark.integration
INGEST = os.environ.get("INGEST_URL", "http://127.0.0.1:8080")
QUERY = os.environ.get("QUERY_URL", "http://127.0.0.1:8081")
KEY = {"X-Api-Key": os.environ.get("INGEST_API_KEY", "demo-ingest-key-change-me")}
VIEWER = {"Authorization": "Bearer viewer-demo-token"}


def wait_for(fn, timeout=30.0, step=0.5):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        res = fn()
        if res:
            return res
        time.sleep(step)
    return None


def trace(tid):
    r = httpx.get(f"{QUERY}/api/v1/traces/{tid}", headers=VIEWER, params={"hours": 1}, timeout=10)
    return r.json()["items"] if r.status_code == 200 else []


def test_end_to_end_ingest_mask_search():
    tid = uuid.uuid4().hex
    batch = [
        {"service": "e2e", "level": "error", "trace_id": tid, "msg": "card 4111 1111 1111 1111, x@y.com"},
        {"service": "e2e", "level": "info", "trace_id": tid, "msg": "second"},
    ]
    t0 = time.monotonic()
    r = httpx.post(f"{INGEST}/api/v1/logs", json=batch, headers=KEY, timeout=10)
    assert r.status_code == 202 and r.json()["accepted"] == 2

    def both():
        items = trace(tid)
        return items if len(items) == 2 else None

    items = wait_for(both, timeout=15)
    assert items, "записи не з'явилися в пошуку за 15 с"
    print(f"затримка приймання→пошук: {time.monotonic() - t0:.2f} с")
    assert items[0]["msg"] == "card [CARD], [EMAIL]"


def test_demo_services_traced_through_agent():
    def payment_logs():
        r = httpx.get(f"{QUERY}/api/v1/search", headers=VIEWER, params={"service": "payment", "limit": 50})
        return [i for i in r.json()["items"] if i.get("trace_id")]

    items = wait_for(payment_logs, timeout=60, step=2)
    assert items, "логи демо-сервісів не надходять через Fluent Bit"

    def services():
        s = {i["service"] for i in trace(items[0]["trace_id"])}
        return s if {"order", "payment"} <= s else None

    assert wait_for(services, timeout=20)
    assert all("4111" not in i["msg"] for i in items)


def test_security_controls():
    assert httpx.post(f"{INGEST}/api/v1/logs", json=[{"msg": "x"}]).status_code == 401
    assert httpx.get(f"{QUERY}/api/v1/search").status_code == 401
    assert httpx.get(f"{QUERY}/api/v1/search", headers=VIEWER, params={"service": 'x"}'}).status_code == 400


def test_alert_service_loaded_rules():
    code = "import urllib.request;print(urllib.request.urlopen('http://127.0.0.1:8082/api/v1/rules').read().decode())"
    out = subprocess.run(
        ["docker", "compose", "exec", "-T", "alert-service", "python", "-c", code],  # noqa: S603, S607
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    assert "payment-gateway-timeouts" in out.stdout
