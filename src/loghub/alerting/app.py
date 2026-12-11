"""alert-service: правила та стани (/api/v1/rules), перевірка YAML для CI, фонове оцінювання."""

from __future__ import annotations

import asyncio
import contextlib

import yaml
from fastapi import Body, FastAPI, HTTPException, status
from prometheus_client import CollectorRegistry, Counter, Gauge
from pydantic import ValidationError

from loghub.common.config import env
from loghub.common.observability import add_health_and_metrics, setup_logging

from .evaluator import AlertEvaluator, loki_counter
from .notifiers import LogNotifier, SmtpNotifier, TelegramNotifier
from .rules import AlertRule, load_rules


def create_app(evaluator: AlertEvaluator, rules_path: str | None = None, period: float = 30.0) -> FastAPI:
    metrics = CollectorRegistry()
    m_events = Counter("loghub_alert_events_total", "Події сповіщень", ["rule", "event"], registry=metrics)
    m_firing = Gauge("loghub_alert_firing", "Правил у стані Firing/Suppressed", registry=metrics)

    async def loop() -> None:
        while True:
            with contextlib.suppress(Exception):
                for rid, ev in await evaluator.evaluate_once():
                    m_events.labels(rid, ev.value).inc()
                m_firing.set(sum(s.state in ("Firing", "Suppressed") for s in evaluator.states.values()))
            await asyncio.sleep(period)

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI):
        task = asyncio.create_task(loop()) if period > 0 else None
        yield
        if task:
            task.cancel()

    app = FastAPI(title="LogHub alert-service", version="0.1.0", lifespan=lifespan)
    add_health_and_metrics(app, metrics)

    @app.get("/api/v1/rules", summary="Правила та їхні поточні стани")
    async def rules() -> list[dict]:
        return [
            {"id": r.id, "query": r.query(), "threshold": r.threshold, **evaluator.states[r.id].to_dict()}
            for r in evaluator.rules
        ]

    @app.post("/api/v1/rules/validate", summary="Перевірити YAML-опис правил без застосування")
    async def validate(text: str = Body(..., media_type="text/plain")) -> dict:
        try:
            data = yaml.safe_load(text) or {}
            parsed = [AlertRule.model_validate(r) for r in data.get("rules", [])]
        except (yaml.YAMLError, ValidationError, AttributeError) as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"valid": True, "rules": [r.id for r in parsed]}

    @app.post("/api/v1/rules/reload", summary="Перезавантажити правила з каталогу конфігурації")
    async def reload() -> dict:
        if not rules_path:
            raise HTTPException(status.HTTP_409_CONFLICT, "каталог правил не задано")
        try:
            evaluator.set_rules(load_rules(rules_path))
        except (ValueError, ValidationError) as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"loaded": len(evaluator.rules)}

    return app


def main() -> FastAPI:
    setup_logging(env("LOG_LEVEL", "INFO"))
    notifiers = [LogNotifier()]
    if env("TELEGRAM_TOKEN", ""):
        notifiers.append(TelegramNotifier(env("TELEGRAM_TOKEN", "")))
    if env("SMTP_HOST", ""):
        notifiers.append(
            SmtpNotifier(
                env("SMTP_HOST", ""),
                int(env("SMTP_PORT", "587")),
                env("SMTP_FROM", "loghub@localhost"),
                env("SMTP_USER", ""),
                env("SMTP_PASSWORD", ""),
            )
        )
    path = env("RULES_DIR", "/etc/loghub/rules")
    ev = AlertEvaluator(
        load_rules(path),
        loki_counter(env("LOKI_URL", "http://loki:3100")),
        notifiers,
        env("STATE_FILE", "/var/lib/loghub/alert-state.json"),
    )
    return create_app(ev, path, float(env("EVAL_PERIOD", "30")))
