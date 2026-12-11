#!/usr/bin/env python3
"""Генерує контакт Telegram для Grafana Alerting із .env (ЛР5).

Grafana при підстановці ${VAR} у файлах provisioning перетворює числовий chat_id на число,
а інтеграція telegram очікує рядок, тому контакт рендериться заздалегідь з явними лапками.
Файл містить токен бота, тому не комітиться (.gitignore) і створюється з правами 0640.
Без TELEGRAM_TOKEN файл видаляється — сповіщення йдуть у стандартний контакт Grafana.
"""

import json
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "deploy/grafana/telegram-contact-point.yaml.tmpl"
TARGET = ROOT / "deploy/grafana/provisioning/alerting/telegram.yaml"


def load_env(path: pathlib.Path) -> dict[str, str]:
    env = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip() and not line.lstrip().startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip("'\"")
    env.update({k: v for k, v in os.environ.items() if k.startswith("TELEGRAM_")})
    return env


def main() -> int:
    env = load_env(ROOT / ".env")
    token, chat = env.get("TELEGRAM_TOKEN", ""), env.get("TELEGRAM_CHAT_ID", "")
    if not token or not chat:
        TARGET.unlink(missing_ok=True)
        print("TELEGRAM_TOKEN/TELEGRAM_CHAT_ID не задано — контакт Telegram не створено")
        return 0
    text = TEMPLATE.read_text(encoding="utf-8")
    # JSON-рядок у лапках є валідним YAML-рядком, тож chat_id лишається рядком
    text = text.replace("__TOKEN__", json.dumps(token)).replace("__CHAT__", json.dumps(chat))
    TARGET.write_text(text, encoding="utf-8")
    TARGET.chmod(0o644)  # Grafana (uid 472) читає файл через bind mount
    print(f"контакт Telegram записано в {TARGET.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
