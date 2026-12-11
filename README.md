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
cp .env.example .env              # обов'язково: секрети й версія образів; без .env compose не стартує
docker compose up -d --build --wait
docker compose ps                 # усі сервіси зі станом (healthy)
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

### Контейнери, мережі, томи (ЛР2, [ADR-0008](docs/adr/0008-container-images-and-network-topology.md))

| Мережа | Тип | Учасники |
|---|---|---|
| `app_net` | bridge | демо-сервіси, Fluent Bit, ingest-service, query-service |
| `ops_net` | bridge | Grafana (порт 3000), alert-service (вихід до Telegram API) |
| `internal_net` | bridge, `internal: true` | Loki, Prometheus + сервіси, що до них звертаються |

- Образ `platform` — багатоетапний (`python:3.12-slim`), процес від `uid 10001`, коренева ФС лише для читання; демо-образ — distroless `nonroot`.
- Дані — в іменованих томах `loki_data`, `prom_data`, `grafana_data`, `spool`, `alert_state`, `fb_buffer`.
- `./scripts/persistence_demo.sh` — запис → `docker compose down` → `up` → запис на місці.

Зупинити платформу: `docker compose down` (дані лишаються); `docker compose down -v` видаляє й томи.

## CI/CD (ЛР3, [ADR-0009](docs/adr/0009-ci-pipeline-versioning-quality-gates.md))

GitHub Flow ([docs/branching.md](docs/branching.md)): зміни — лише через PR у `main` із зеленим CI.
Конвеєр `.github/workflows/ci.yml`: `lint` ‖ `test` ‖ `sca` → `build` (Trivy) → `integration`.
Образи публікуються в GHCR лише з `main` і тегів `v*`:

```
ghcr.io/ihorslav/andrukhov-loghub/platform:sha-<commit>   # незмінний, однозначно відповідає коміту
ghcr.io/ihorslav/andrukhov-loghub/platform:edge           # остання збірка main
ghcr.io/ihorslav/andrukhov-loghub/platform:1.0.0          # реліз із тегу v1.0.0
```

## Деплой і обсервабіліті (ЛР4–ЛР5)

- Інфраструктура: [infra/README.md](infra/README.md) — Terraform (ВМ Multipass) + Ansible ([ADR-0010](docs/adr/0010-terraform-ansible-split.md)).
- CD: джоба `deploy` на self-hosted runner у ВМ → `scripts/deploy.sh sha-<commit>` (pull, up --wait, smoke-тест, автовідкат) ([ADR-0011](docs/adr/0011-cd-and-observability.md)).
- Метрики: `compose.observability.yaml` — Node Exporter, cAdvisor; дашборди «LogHub — огляд сервісів» і «LogHub — інфраструктура та RED»; алерти Grafana → Telegram (`python3 scripts/render_alerting.py` створює контакт із `.env`).
- На ВМ назовні лише `:80` (Caddy): `/grafana/`, `/ingest/…`, `/query/…`; перевірка — `INGEST_API_KEY=<ключ> scripts/smoke_test.sh http://<ip>`.
- Ретроспектива НФВ після ЛР5: [docs/nfr-retrospective.md](docs/nfr-retrospective.md).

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
.github/workflows/ci.yml   lint ‖ test ‖ sca → build + Trivy → GHCR → integration
```
