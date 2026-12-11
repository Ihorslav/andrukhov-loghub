"""Навантажувальний тест (NFR-06, NFR-07). Запуск: python scripts/loadtest.py --seconds 60 --workers 8"""

import argparse
import asyncio
import json
import random
import statistics
import time
import uuid
from datetime import UTC, datetime, timedelta

import httpx

KEY = {"X-Api-Key": "demo-ingest-key-change-me"}
VIEWER = {"Authorization": "Bearer viewer-demo-token"}
SERVICES = ["order", "payment", "auth", "catalog", "delivery"]
LEVELS = ["debug", "info", "info", "info", "warn", "error"]


def p95(xs):
    return statistics.quantiles(xs, n=20)[18] if len(xs) >= 20 else max(xs)


def make_batch(n, run):
    now = datetime.now(UTC).isoformat()
    return [
        {
            "ts": now,
            "service": f"load-{random.choice(SERVICES)}",
            "level": random.choice(LEVELS),  # noqa: S311
            "trace_id": uuid.uuid4().hex,
            "run": run,
            "msg": f"request handled user{random.randint(1, 9999)}@example.com in {random.randint(1, 900)} ms",
        }  # noqa: S311
        for _ in range(n)
    ]


async def writer(client, args, stop, stats, run):
    interval = args.workers / args.rate if args.rate else 0  # --rate: пакетів за секунду сумарно
    nxt = time.monotonic()
    while time.monotonic() < stop:
        if interval:
            nxt += interval
            await asyncio.sleep(max(0, nxt - time.monotonic()))
        body = json.dumps(make_batch(args.batch, run))
        t0 = time.perf_counter()
        r = await client.post(f"{args.ingest}/api/v1/logs", content=body, headers=KEY)
        stats["lat"].append(time.perf_counter() - t0)
        if r.status_code == 202:
            stats["sent"] += r.json()["accepted"]
        else:
            stats["errors"] += 1
            stats["codes"][r.status_code] = stats["codes"].get(r.status_code, 0) + 1


async def prober(client, args, stop, delays):
    while time.monotonic() < stop:
        tid = uuid.uuid4().hex
        t0 = time.monotonic()
        r = await client.post(
            f"{args.ingest}/api/v1/logs", headers=KEY, json=[{"service": "probe", "trace_id": tid, "msg": "probe"}]
        )
        if r.status_code != 202:  # зворотний тиск — пробу повторюємо, затримку не рахуємо
            await asyncio.sleep(0.5)
            continue
        while time.monotonic() - t0 < 30:
            r = await client.get(f"{args.query}/api/v1/traces/{tid}", params={"hours": 1}, headers=VIEWER)
            if r.status_code == 200 and r.json()["count"]:
                delays.append(time.monotonic() - t0)
                break
            await asyncio.sleep(0.2)
        await asyncio.sleep(0.5)


async def search_bench(client, args):
    lat = []
    start = (datetime.now(UTC) - timedelta(hours=24)).isoformat()
    for i in range(30):
        params = {"service": f"load-{SERVICES[i % 5]}", "level": "error", "text": "user1", "start": start, "limit": 100}
        t0 = time.perf_counter()
        r = await client.get(f"{args.query}/api/v1/search", params=params, headers=VIEWER)
        r.raise_for_status()
        lat.append(time.perf_counter() - t0)
    return lat


async def main(args):
    run = uuid.uuid4().hex[:8]
    stats = {"sent": 0, "errors": 0, "lat": [], "codes": {}}
    delays: list[float] = []
    async with httpx.AsyncClient(timeout=30, limits=httpx.Limits(max_connections=args.workers + 4)) as client:
        t0 = time.monotonic()
        stop = t0 + args.seconds
        await asyncio.gather(
            *(writer(client, args, stop, stats, run) for _ in range(args.workers)), prober(client, args, stop, delays)
        )
        elapsed = time.monotonic() - t0
        search = await search_bench(client, args)
    res = {
        "run": run,
        "duration_s": round(elapsed, 1),
        "workers": args.workers,
        "batch": args.batch,
        "rate_batches_s": args.rate,
        "records_sent": stats["sent"],
        "http_errors": stats["errors"],
        "error_codes": stats["codes"],
        "throughput_rps": round(stats["sent"] / elapsed),
        "ingest_request_p95_ms": round(p95(stats["lat"]) * 1000, 1),
        "ingest_to_search_p50_s": round(statistics.median(delays), 2) if delays else None,
        "ingest_to_search_p95_s": round(p95(delays), 2) if delays else None,
        "probes": len(delays),
        "search_24h_p95_s": round(p95(search), 3),
        "search_24h_median_s": round(statistics.median(search), 3),
    }
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--ingest", default="http://127.0.0.1:8080")
    ap.add_argument("--query", default="http://127.0.0.1:8081")
    ap.add_argument("--seconds", type=int, default=60)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--batch", type=int, default=500)
    ap.add_argument("--rate", type=float, default=0, help="пакетів/с сумарно; 0 — без обмеження (насичення)")
    asyncio.run(main(ap.parse_args()))
