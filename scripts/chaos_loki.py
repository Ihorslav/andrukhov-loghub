"""Перевірка NFR-04: зупинка сховища під навантаженням не призводить до втрати записів.

Сценарій: протягом --seconds щосекунди надсилається пакет із --batch записів з міткою запуску;
на --stop-at секунді контейнер Loki зупиняється на --down секунд. Після відновлення кількість
знайдених записів порівнюється з кількістю надісланих.
"""

import argparse
import subprocess
import time
import uuid

import httpx

KEY = {"X-Api-Key": "demo-ingest-key-change-me"}
VIEWER = {"Authorization": "Bearer viewer-demo-token"}


def count(query_url, run):
    try:
        r = httpx.get(
            f"{query_url}/api/v1/search",
            headers=VIEWER,
            timeout=30,
            params={"service": "chaos", "text": run, "limit": 1000},
        )
    except httpx.HTTPError:
        return -1
    return r.json()["count"] if r.status_code == 200 else -1


def compose(*args):
    subprocess.run(["docker", "compose", *args], check=True, capture_output=True)  # noqa: S603, S607


def main(a):
    run = uuid.uuid4().hex[:10]
    sent, errors, t0 = 0, 0, time.monotonic()
    stopped = started = 0.0
    for sec in range(a.seconds):
        if sec == a.stop_at:
            compose("stop", "loki")
            stopped = time.monotonic() - t0
        if sec == a.stop_at + a.down:
            compose("start", "loki")
            started = time.monotonic() - t0
        batch = [{"service": "chaos", "level": "info", "msg": f"{run} seq={sec * a.batch + i}"} for i in range(a.batch)]
        try:
            r = httpx.post(f"{a.ingest}/api/v1/logs", json=batch, headers=KEY, timeout=15)
            if r.status_code == 202:
                sent += r.json()["accepted"]
            else:
                errors += 1
        except httpx.HTTPError:
            errors += 1
        time.sleep(max(0, sec + 1 - (time.monotonic() - t0)))
    print(f"run={run} надіслано={sent} помилок HTTP={errors} loki stop={stopped:.0f}s start={started:.0f}s")
    t1 = time.monotonic()
    found = 0
    while time.monotonic() - t1 < a.settle:
        found = count(a.query, run)
        if found >= sent:
            break
        time.sleep(3)
    print(f"знайдено={found} з {sent}; втрачено={sent - found}; час дозапису після кінця={time.monotonic() - t1:.0f}s")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--ingest", default="http://127.0.0.1:8080")
    ap.add_argument("--query", default="http://127.0.0.1:8081")
    ap.add_argument("--seconds", type=int, default=120)
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--stop-at", type=int, default=20)
    ap.add_argument("--down", type=int, default=60)
    ap.add_argument("--settle", type=int, default=180)
    main(ap.parse_args())
