# Життєвий цикл і методологія

## Scrum + DevOps

Проєкт ведеться за **Scrum** з двотижневими спринтами; фази ітеративної моделі (Inception → Elaboration → Construction → Transition) з курсового проєкту відповідають етапам наповнення беклогу, але кожен спринт закінчується **працездатним інкрементом, який автоматично доставляється** на сервер. Саме це відрізняє процес від класичного RUP: там розгортання — окрема фаза Transition наприкінці ітерації, яку виконує інша команда; тут розгортання — крок конвеєра, що виконується після кожного злиття в main.

| Подія / артефакт Scrum | DevOps-практика, що його підтримує |
|---|---|
| Product Backlog (User Stories US-01…US-10, NFR-01…NFR-14) | НФВ мають вимірювані критерії й перевіряються автоматично (тести, метрики, алерти) |
| Sprint Planning | Кожна історія має Definition of Done: код + тести + оновлений ADR/діаграма + зелений CI |
| Щоденна розробка | Короткі гілки (GitHub Flow), pull request, code review, CI на кожен push |
| Інкремент | Docker-образ із тегом SHA у GHCR — незмінний артефакт «build once, deploy anywhere» |
| Sprint Review | Демонстрація на сервері, куди версія потрапила автоматично (CD) |
| Sprint Retrospective | Дашборди Grafana і метрики DORA (частота деплоїв, lead time, MTTR) як дані для ретроспективи |

## Нескінченний цикл DevOps для LogHub

| Етап | Інструмент у проєкті | Лабораторна |
|---|---|---|
| Plan | GitHub Issues, User Stories, ADR | ЛР1 |
| Code | Git, GitHub Flow, ruff | ЛР1–3 |
| Build | Multi-stage Dockerfile, Docker Compose | ЛР2 |
| Test | pytest (модульні, компонентні, інтеграційні), hadolint | ЛР3 |
| Release | GitHub Actions → GHCR, теги SHA/SemVer, Trivy | ЛР3 |
| Deploy | Terraform (VM Multipass) + Ansible + CD-джоба | ЛР4–5 |
| Operate | Docker restart policy, healthchecks | ЛР2, ЛР5 |
| Monitor | Prometheus, Node Exporter, cAdvisor, Grafana, алерти в Telegram, Loki | ЛР5 |

Архітектура, документація й інфраструктура зберігаються в тому самому репозиторії, що й код (architecture as code, infrastructure as code), тому будь-яка зміна проходить ту саму процедуру: pull request → CI → review → merge → автоматичний деплой.
