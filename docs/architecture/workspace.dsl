/*
 * LogHub — архітектура як код (C4 model, Structurizr DSL).
 * Рівень 1: System Context, рівень 2: Container, Deployment View (модель 4+1, фізичне уявлення).
 * Рендеринг: docs/architecture/render.sh (structurizr/cli → Mermaid → PNG).
 */
workspace "LogHub" "Платформа агрегації та аналізу логів розподілених застосунків" {

    !identifiers hierarchical

    model {
        dev   = person "Розробник" "Шукає записи за сервісом, рівнем і trace_id, переглядає дашборди."
        sre   = person "Черговий інженер (SRE)" "Отримує сповіщення, розслідує інциденти, веде правила сповіщень як код."
        admin = person "Адміністратор платформи" "Реєструє джерела, керує доступом і політикою зберігання через pull request."

        apps     = softwareSystem "Розподілені застосунки" "Контейнеризовані сервіси (order, payment, auth), що пишуть структуровані логи у stdout." "External"
        telegram = softwareSystem "Telegram Bot API" "Канал доставки сповіщень." "External"
        smtp     = softwareSystem "SMTP-сервер" "Резервний канал доставки сповіщень e-mail." "External"
        github   = softwareSystem "GitHub" "Репозиторій коду й конфігурації, GitHub Actions (CI/CD), GHCR (реєстр образів)." "External"

        loghub = softwareSystem "LogHub" "Збирає, нормалізує, маскує, зберігає логи; пошук, дашборди, сповіщення." {
            agent   = container "Агент збору" "Читає stdout контейнерів через драйвер fluentd, буферизує на диску, пересилає пакетами." "Fluent Bit 3.2" "Agent"
            ingest  = container "ingest-service" "Перевіряє API-ключ, розбирає, нормалізує (OTel), маскує ПД, буферизує, пише в Loki; спул при збоях." "Python 3.12, FastAPI"
            query   = container "query-service" "REST API пошуку й перегляду trace, RBAC, будує LogQL з екрануванням." "Python 3.12, FastAPI"
            alert   = container "alert-service" "Обчислює правила сповіщень (YAML у Git), автомат станів, доставляє сповіщення." "Python 3.12, FastAPI"
            loki    = container "Сховище логів" "Індексує лише мітки service/env/level, вміст — стиснуті чанки; ротація 14 днів." "Grafana Loki 3.4" "Database"
            prom    = container "Prometheus" "Збирає метрики сервісів платформи (/metrics)." "Prometheus 3.2" "Database"
            grafana = container "Grafana" "Дашборди «LogHub — огляд сервісів», Explore по LogQL." "Grafana 11.5" "WebApp"
        }

        # ---------- рівень 1: контекст
        apps   -> loghub "Надсилає логи" "stdout → fluentd / HTTP JSON"
        dev    -> loghub "Шукає логи, переглядає дашборди" "HTTPS"
        sre    -> loghub "Розслідує інциденти, змінює правила (через PR)" "HTTPS"
        admin  -> github "Змінює конфігурацію як код" "Git, pull request"
        loghub -> telegram "Надсилає сповіщення" "HTTPS"
        loghub -> smtp "Надсилає сповіщення" "SMTP/TLS"
        github -> loghub "Збирає образи й розгортає нові версії" "GitHub Actions, SSH"

        # ---------- рівень 2: контейнери
        apps -> loghub.agent "Пише логи у stdout" "Docker fluentd driver, TCP 24224"
        apps -> loghub.ingest "Надсилає логи без агента" "HTTP POST /api/v1/logs, JSON"
        loghub.agent  -> loghub.ingest "Пересилає пакети записів" "HTTP POST /api/v1/logs, X-Api-Key"
        loghub.ingest -> loghub.loki "Записує потоки" "HTTP Push API, ≤ 1 МБ"
        loghub.query  -> loghub.loki "Виконує запити" "HTTP, LogQL"
        loghub.alert  -> loghub.loki "Обчислює правила кожні 30 с" "HTTP, LogQL"
        loghub.grafana -> loghub.loki "Читає логи для дашбордів" "HTTP, LogQL"
        loghub.grafana -> loghub.prom "Читає метрики" "HTTP, PromQL"
        loghub.prom   -> loghub.ingest "Збирає метрики" "HTTP GET /metrics"
        loghub.prom   -> loghub.query "Збирає метрики" "HTTP GET /metrics"
        loghub.prom   -> loghub.alert "Збирає метрики" "HTTP GET /metrics"
        loghub.alert  -> telegram "Доставляє сповіщення" "HTTPS"
        loghub.alert  -> smtp "Доставляє сповіщення" "SMTP/TLS"
        dev -> loghub.query "Пошук, перегляд trace" "HTTPS, REST, Bearer"
        dev -> loghub.grafana "Дашборди" "HTTPS"
        sre -> loghub.grafana "Дашборди, Explore" "HTTPS"

        # ---------- фізичне уявлення (4+1: Deployment View)
        production = deploymentEnvironment "Production" {
            deploymentNode "Mac розробника (хост)" "Apple M1, macOS" "Multipass" {
                vm = deploymentNode "loghub-vm" "Ubuntu 24.04 LTS, 2 vCPU, 4 ГБ RAM; створюється Terraform, налаштовується Ansible" "Multipass VM" {
                    deploymentNode "Docker Engine + Compose plugin" "Контейнери запускає CD-конвеєр: docker compose pull && up -d" "Docker 28" {
                        appNet = deploymentNode "app_net" "Застосунки й агент збору; порт 24224 лише на 127.0.0.1" "Docker bridge" {
                            containerInstance loghub.agent
                        }
                        both = deploymentNode "app_net + internal_net" "Точки входу: опубліковані порти 8080, 8081" "Docker bridge" {
                            containerInstance loghub.ingest
                            containerInstance loghub.query
                        }
                        ops = deploymentNode "ops_net + internal_net" "Grafana (порт 3000) і alert-service (вихід до Telegram API)" "Docker bridge" {
                            containerInstance loghub.alert
                            containerInstance loghub.grafana
                        }
                        intNet = deploymentNode "internal_net" "internal: true — без шлюзу в інтернет і без опублікованих портів" "Docker bridge, internal" {
                            containerInstance loghub.loki
                            containerInstance loghub.prom
                        }
                    }
                }
            }
            deploymentNode "GitHub" "github.com" "SaaS" {
                infrastructureNode "GitHub Actions" "CI/CD: lint → test → build → Trivy → push → deploy" "Runner"
                infrastructureNode "GHCR" "Реєстр образів ghcr.io/ihorslav/andrukhov-loghub/*:<sha>" "Container Registry"
            }
        }
    }

    views {
        systemContext loghub "C1_Context" "Рівень 1: контекст системи LogHub" {
            include *
            autoLayout lr
        }
        container loghub "C2_Container" "Рівень 2: контейнери системи LogHub" {
            include *
            autoLayout lr
        }
        deployment loghub production "Deployment" "Фізичне уявлення: розгортання на VM Multipass" {
            include *
            autoLayout lr
        }

        styles {
            element "Person" {
                shape Person
                background #1F4E78
                color #ffffff
            }
            element "Software System" {
                background #2E75B6
                color #ffffff
            }
            element "External" {
                background #8C8C8C
                color #ffffff
            }
            element "Container" {
                background #5B9BD5
                color #ffffff
            }
            element "Database" {
                shape Cylinder
            }
            element "WebApp" {
                shape WebBrowser
            }
            element "Agent" {
                shape Hexagon
            }
        }
    }
}
