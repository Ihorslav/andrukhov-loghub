#!/usr/bin/env bash
# Smoke-тест після деплою (ЛР5): кожна точка входу має повернути HTTP 200,
# а запис, надісланий через ingest, — з'явитися в пошуку (наскрізна перевірка).
#   scripts/smoke_test.sh [BASE_URL]      за замовчуванням http://127.0.0.1 (проксі Caddy)
set -euo pipefail
BASE=${1:-http://127.0.0.1}
cd "$(dirname "$0")/.."
# Ключ: зі змінної INGEST_API_KEY (перевірка віддаленого сервера), інакше з локального .env
KEY=${INGEST_API_KEY:-$(grep -E '^INGEST_API_KEY=' .env | cut -d= -f2-)}
fail=0

check() {  # check <очікуваний код> <опис> <curl-аргументи…>
  local want=$1 what=$2; shift 2
  local code
  code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 "$@" || true)
  if [ "$code" = "$want" ]; then printf '  OK   %s %s\n' "$code" "$what"; else printf '  FAIL %s (очікувалось %s) %s\n' "$code" "$want" "$what"; fail=1; fi
}

echo "Smoke-тест $BASE"
check 200 "proxy /healthz"                 "$BASE/healthz"
check 200 "ingest-service /healthz"        "$BASE/ingest/healthz"
check 200 "query-service /healthz"         "$BASE/query/healthz"
check 200 "query-service /openapi.json"    "$BASE/query/openapi.json"
check 200 "grafana /api/health"            "$BASE/grafana/api/health"
check 401 "ingest без API-ключа → 401"     -X POST "$BASE/ingest/api/v1/logs" -H 'Content-Type: application/json' -d '[]'

TID=smoke$(date +%s)
check 202 "ingest запис з ключем → 202"    -X POST "$BASE/ingest/api/v1/logs" -H "X-Api-Key: $KEY" \
      -H 'Content-Type: application/json' -d "[{\"service\":\"smoke\",\"level\":\"info\",\"trace_id\":\"$TID\",\"msg\":\"smoke test\"}]"
found=0
for _ in $(seq 1 15); do
  resp=$(curl -s --max-time 5 -H 'Authorization: Bearer viewer-demo-token' "$BASE/query/api/v1/traces/$TID?hours=1" || true)
  if grep -q "$TID" <<<"$resp"; then found=1; break; fi
  sleep 1
done
if [ $found = 1 ]; then echo "  OK   запис знайдено в пошуку"; else echo "  FAIL запис не з'явився в пошуку за 15 с"; fail=1; fi

[ $fail = 0 ] && echo "SMOKE PASSED" || { echo "SMOKE FAILED"; exit 1; }
