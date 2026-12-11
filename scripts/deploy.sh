#!/usr/bin/env bash
# Розгортання версії на сервері (викликається CD-джобою, ЛР5).
#   scripts/deploy.sh <tag>        напр. sha-3f2c…; без аргументу — тег із .env
# Кроки: тег → .env, docker compose pull, up -d --wait, smoke-тест; при збої — відкат на попередній тег.
set -euo pipefail
cd "$(dirname "$0")/.."
NEW=${1:-$(grep -E '^TAG=' .env | cut -d= -f2-)}
PREV=$(cat .deployed_tag 2>/dev/null || echo "")

set_tag() { if grep -qE '^TAG=' .env; then sed -i.bak "s|^TAG=.*|TAG=$1|" .env && rm -f .env.bak; else echo "TAG=$1" >> .env; fi; }

rollout() {
  set_tag "$1"
  python3 scripts/render_alerting.py
  [ "${DEPLOY_SKIP_PULL:-0}" = 1 ] || docker compose pull --quiet   # DEPLOY_SKIP_PULL=1 — локальна перевірка без реєстру
  docker compose up -d --no-build --remove-orphans --wait --wait-timeout 180
}

echo "==> Розгортання $NEW (попередня версія: ${PREV:-немає})"
started=$(date +%s)
if rollout "$NEW" && scripts/smoke_test.sh; then
  echo "$NEW" > .deployed_tag
  echo "==> Успіх за $(( $(date +%s) - started )) с: $NEW"
  docker image prune -f --filter "until=168h" >/dev/null
  exit 0
fi

echo "==> Збій розгортання $NEW"
if [ -n "$PREV" ] && [ "$PREV" != "$NEW" ]; then
  echo "==> Відкат на $PREV"
  rollout "$PREV" && scripts/smoke_test.sh && echo "==> Відкат успішний ($(( $(date +%s) - started )) с)"
fi
exit 1
