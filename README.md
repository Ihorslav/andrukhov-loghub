# LogHub

Платформа агрегації та аналізу логів розподілених застосунків: прототип до курсового проєкту з дисципліни «Життєвий цикл ПЗ та DevOps-технології» (ТНТУ, 2026).

Ланцюжок даних: демо-сервіси → Fluent Bit → **ingest-service** (розбір, нормалізація, маскування ПД, буфер, спул) → Grafana Loki → **query-service** (REST, RBAC) / Grafana. Правила сповіщень обчислює **alert-service** і надсилає в Telegram або email.

## Документація

- [Вимоги: User Stories і вимірювані НФВ](docs/requirements.md)
- [Життєвий цикл: Scrum + DevOps](docs/lifecycle.md)
- [Архітектура C4 як код (Structurizr DSL, Mermaid)](docs/architecture/README.md)
- [Журнал архітектурних рішень (ADR)](docs/adr/)

## Швидкий старт

Потрібні Docker Desktop (або Docker Engine з Compose v2) і близько 2 ГБ вільного місця.

```bash
cp .env.example .env              # за потреби змініть паролі й токени
docker compose up -d --build --wait
```

| Адреса | Що там |
|---|---|
| http://localhost:3000 | Grafana: `admin` / значення `GRAFANA_ADMIN_PASSWORD`, дашборд «LogHub — огляд сервісів» |
| http://localhost:8081/docs | query-service (OpenAPI); токен `viewer-demo-token` |
| http://localhost:8080/docs | ingest-service (OpenAPI); ключ `demo-ingest-key-change-me` |

Надіслати запис і знайти його за trace_id:

```bash
curl -s -X POST localhost:8080/api/v1/logs -H 'X-Api-Key: demo-ingest-key-change-me' \
  -H 'Content-Type: application/json' \
  -d '[{"service":"demo","level":"error","trace_id":"abc12345","msg":"oplata kartkoiu 4111 1111 1111 1111"}]'
curl -s -H 'Authorization: Bearer viewer-demo-token' localhost:8081/api/v1/traces/abc12345
```

Зупинити платформу: `docker compose down` (додайте `-v`, щоб видалити дані).

## Тести

```bash
pip install -e ".[dev]"
ruff check src tests demo scripts
python -m loghub.alerting.validate rules
pytest --cov                                   # модульні та компонентні (84)
pytest -m integration                          # інтеграційні; потрібна запущена платформа
python scripts/loadtest.py --seconds 90 --workers 5 --rate 5   # NFR-06/07: ~2500 записів/с
python scripts/chaos_loki.py                   # NFR-04: зупинка Loki на 60 с під навантаженням
```

Результати вимірювань, наведені в пояснювальній записці, лежать у `docs/test-results/`.

## Структура

```
src/loghub/core       предметна область, розбір форматів, маскування ПД
src/loghub/ingest     API приймання, буфер, адаптер Loki (спул, повтори, поділ ≤ 1 МБ)
src/loghub/query      LogQL з екрануванням, RBAC, пошук і перегляд trace
src/loghub/alerting   правила як код, автомат станів, нотифікатори
config/, rules/       джерела, користувачі, правила сповіщень (YAML у Git)
deploy/               конфігурація Fluent Bit, Loki, Prometheus, Grafana
demo/                 демо-сервіси order → payment → auth
docs/adr, docs/diagrams (PlantUML, PNG, експорт Visual Paradigm), docs/test-results
.github/workflows/ci.yml   lint-test → build-scan (Trivy) → integration
```
