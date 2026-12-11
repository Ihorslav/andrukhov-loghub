#!/usr/bin/env bash
# Демонстрація збереження даних (ЛР2): запис → docker compose down → up → запис на місці.
# Дані Loki лежать в іменованому томі loghub_loki_data, який `down` (без -v) не видаляє.
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; source .env; set +a
INGEST=http://127.0.0.1:8080 QUERY=http://127.0.0.1:8081
TID=$(python3 -c 'import uuid;print(uuid.uuid4().hex)')

step() { printf '\n\033[1m# %s\033[0m\n' "$*"; }
count() { curl -s -H 'Authorization: Bearer viewer-demo-token' "$QUERY/api/v1/traces/$TID?hours=1" \
          | python3 -c 'import json,sys;print(len(json.load(sys.stdin)["items"]))'; }

step "1. Записуємо подію з trace_id=$TID"
curl -s -o /dev/null -w 'HTTP %{http_code}\n' -X POST "$INGEST/api/v1/logs" \
     -H "X-Api-Key: $INGEST_API_KEY" -H 'Content-Type: application/json' \
     -d "[{\"service\":\"persistence-demo\",\"level\":\"info\",\"trace_id\":\"$TID\",\"msg\":\"запис до перезапуску\"}]"
for _ in $(seq 1 20); do [ "$(count)" = 1 ] && break; sleep 1; done
echo "знайдено записів: $(count)"

step "2. Зупиняємо й видаляємо всі контейнери та мережі (томи лишаються)"
docker compose down 2>/dev/null
echo "контейнерів проєкту: $(docker ps -aq --filter label=com.docker.compose.project=loghub | wc -l | tr -d ' ')"
echo "іменовані томи:"
docker volume ls --filter name=loghub --format '{{.Name}}'

step "3. Піднімаємо платформу заново"
docker compose up -d --wait --wait-timeout 180 >/dev/null 2>&1
docker compose ps --format '{{.Service}}: {{.Status}}' | sort

step "4. Шукаємо той самий trace_id у нових контейнерах"
echo "знайдено записів після перезапуску: $(count)"
