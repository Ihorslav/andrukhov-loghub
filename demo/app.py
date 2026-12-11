"""Демонстраційний сервіс (order / payment / auth). Лише стандартна бібліотека.

Пише структуровані JSON-логи у stdout і передає trace_id у заголовку traceparent наступному сервісу,
тож один запит користувача можна відстежити в LogHub через усі три сервіси.
"""

import json
import os
import random
import secrets
import sys
import threading
import time
import urllib.request
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SERVICE = os.environ.get("SERVICE", "order")
DOWNSTREAM = os.environ.get("DOWNSTREAM", "")
ERROR_RATE = float(os.environ.get("ERROR_RATE", "0.05"))
LOAD_RPS = float(os.environ.get("LOAD_RPS", "0"))
PORT = int(os.environ.get("PORT", "8000"))


def log(level, msg, trace_id=None, **attrs):
    rec = {"ts": datetime.now(UTC).isoformat(), "level": level, "service": SERVICE, "msg": msg, **attrs}
    if trace_id:
        rec["trace_id"] = trace_id
        rec["span_id"] = secrets.token_hex(8)
    sys.stdout.write(json.dumps(rec, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def call(url, trace_id):
    tp = f"00-{trace_id}-{secrets.token_hex(8)}-01"
    req = urllib.request.Request(url, method="POST", headers={"traceparent": tp})  # noqa: S310
    with urllib.request.urlopen(req, timeout=3) as r:  # noqa: S310 — внутрішня адреса з конфігурації
        return r.status


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")

    def do_POST(self):
        tp = self.headers.get("traceparent", "")
        trace_id = tp.split("-")[1] if tp.count("-") >= 3 else secrets.token_hex(16)
        t0 = time.perf_counter()
        status = 200
        try:
            handle(trace_id)
        except Exception as exc:  # noqa: BLE001
            status = 502
            log("ERROR", f"обробку запиту не завершено: {exc}", trace_id)
        log(
            "INFO",
            "запит оброблено",
            trace_id,
            http_status=status,
            duration_ms=round((time.perf_counter() - t0) * 1000, 1),
        )
        self.send_response(status)
        self.end_headers()


def handle(trace_id):
    if SERVICE == "order":
        oid = random.randint(10000, 99999)  # noqa: S311
        log("INFO", f"створено замовлення {oid} для клієнта ivan.petrenko@example.com", trace_id, order_id=oid)
    elif SERVICE == "payment":
        amount = round(random.uniform(100, 5000), 2)  # noqa: S311
        log("INFO", f"оплата {amount} UAH карткою 4111 1111 1111 1111", trace_id, amount=amount)
        if random.random() < ERROR_RATE:  # noqa: S311
            log("ERROR", "timeout під час звернення до платіжного шлюзу", trace_id, gateway="bank-api")
            raise RuntimeError("payment gateway timeout")
    else:
        log(
            "DEBUG", "перевірено токен користувача, телефон +380 67 123 45 67", trace_id, password="secret-from-request"
        )  # noqa: S106 — демонстрація маскування
        if random.random() < ERROR_RATE / 2:  # noqa: S311
            log("WARN", "повторна спроба входу з невірним паролем", trace_id)
    if DOWNSTREAM:
        call(DOWNSTREAM, trace_id)


def load():
    time.sleep(5)
    while True:
        try:
            call(f"http://127.0.0.1:{PORT}/", secrets.token_hex(16))
        except Exception:  # noqa: BLE001, S110
            pass
        time.sleep(1 / LOAD_RPS)


if __name__ == "__main__":
    log("INFO", f"сервіс {SERVICE} запущено на порту {PORT}")
    if LOAD_RPS > 0:
        threading.Thread(target=load, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()  # noqa: S104
