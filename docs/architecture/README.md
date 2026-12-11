# Архітектура LogHub (C4 model, architecture as code)

Джерело правди — [`workspace.dsl`](workspace.dsl) (Structurizr DSL). Діаграми не малюються вручну: `./render.sh` валідує модель і генерує Mermaid (`generated/*.mmd`, рендериться прямо на GitHub) та C4-PlantUML → PNG для звітів. Зміна архітектури = pull request зі зміною DSL, що проходить code review разом із кодом.

| Рівень / уявлення | Що показує | PNG |
|---|---|---|
| C1 System Context | LogHub, користувачі, застосунки-джерела, Telegram/SMTP, GitHub | [C1](generated/structurizr-C1_Context.png) |
| C2 Container | 7 контейнерів платформи, протоколи й технології | [C2](generated/structurizr-C2_Container.png) |
| Deployment (4+1, фізичне уявлення) | Mac → VM Multipass (Ubuntu 24.04) → Docker Engine → мережі app_net / internal_net; GitHub Actions + GHCR | [Deployment](generated/structurizr-Deployment.png) |

Пов'язані документи: [вимоги](../requirements.md), [життєвий цикл](../lifecycle.md), [ADR](../adr/).

## C1 — System Context

```mermaid
graph LR
  linkStyle default fill:#ffffff

  subgraph diagram ["System Context View: LogHub"]
    style diagram fill:#ffffff,stroke:#ffffff

    1["<div style='font-weight: bold'>Розробник</div><div style='font-size: 70%; margin-top: 0px'>[Person]</div><div style='font-size: 80%; margin-top:10px'>Шукає записи за сервісом,<br />рівнем і trace_id, переглядає<br />дашборди.</div>"]
    style 1 fill:#1f4e78,stroke:#153654,color:#ffffff
    2["<div style='font-weight: bold'>Черговий інженер (SRE)</div><div style='font-size: 70%; margin-top: 0px'>[Person]</div><div style='font-size: 80%; margin-top:10px'>Отримує сповіщення, розслідує<br />інциденти, веде правила<br />сповіщень як код.</div>"]
    style 2 fill:#1f4e78,stroke:#153654,color:#ffffff
    4["<div style='font-weight: bold'>Розподілені застосунки</div><div style='font-size: 70%; margin-top: 0px'>[Software System]</div><div style='font-size: 80%; margin-top:10px'>Контейнеризовані сервіси<br />(order, payment, auth), що<br />пишуть структуровані логи у<br />stdout.</div>"]
    style 4 fill:#8c8c8c,stroke:#626262,color:#ffffff
    5["<div style='font-weight: bold'>Telegram Bot API</div><div style='font-size: 70%; margin-top: 0px'>[Software System]</div><div style='font-size: 80%; margin-top:10px'>Канал доставки сповіщень.</div>"]
    style 5 fill:#8c8c8c,stroke:#626262,color:#ffffff
    6["<div style='font-weight: bold'>SMTP-сервер</div><div style='font-size: 70%; margin-top: 0px'>[Software System]</div><div style='font-size: 80%; margin-top:10px'>Резервний канал доставки<br />сповіщень e-mail.</div>"]
    style 6 fill:#8c8c8c,stroke:#626262,color:#ffffff
    7["<div style='font-weight: bold'>GitHub</div><div style='font-size: 70%; margin-top: 0px'>[Software System]</div><div style='font-size: 80%; margin-top:10px'>Репозиторій коду й<br />конфігурації, GitHub Actions<br />(CI/CD), GHCR (реєстр<br />образів).</div>"]
    style 7 fill:#8c8c8c,stroke:#626262,color:#ffffff
    8["<div style='font-weight: bold'>LogHub</div><div style='font-size: 70%; margin-top: 0px'>[Software System]</div><div style='font-size: 80%; margin-top:10px'>Збирає, нормалізує, маскує,<br />зберігає логи; пошук,<br />дашборди, сповіщення.</div>"]
    style 8 fill:#2e75b6,stroke:#20517f,color:#ffffff

    4-. "<div>Надсилає логи</div><div style='font-size: 70%'>[stdout → fluentd / HTTP JSON]</div>" .->8
    1-. "<div>Шукає логи, переглядає<br />дашборди</div><div style='font-size: 70%'>[HTTPS]</div>" .->8
    2-. "<div>Розслідує інциденти, змінює<br />правила (через PR)</div><div style='font-size: 70%'>[HTTPS]</div>" .->8
    8-. "<div>Надсилає сповіщення</div><div style='font-size: 70%'>[HTTPS]</div>" .->5
    8-. "<div>Надсилає сповіщення</div><div style='font-size: 70%'>[SMTP/TLS]</div>" .->6
    7-. "<div>Збирає образи й розгортає<br />нові версії</div><div style='font-size: 70%'>[GitHub Actions, SSH]</div>" .->8

  end
```

## C2 — Container

```mermaid
graph LR
  linkStyle default fill:#ffffff

  subgraph diagram ["Container View: LogHub"]
    style diagram fill:#ffffff,stroke:#ffffff

    1["<div style='font-weight: bold'>Розробник</div><div style='font-size: 70%; margin-top: 0px'>[Person]</div><div style='font-size: 80%; margin-top:10px'>Шукає записи за сервісом,<br />рівнем і trace_id, переглядає<br />дашборди.</div>"]
    style 1 fill:#1f4e78,stroke:#153654,color:#ffffff
    2["<div style='font-weight: bold'>Черговий інженер (SRE)</div><div style='font-size: 70%; margin-top: 0px'>[Person]</div><div style='font-size: 80%; margin-top:10px'>Отримує сповіщення, розслідує<br />інциденти, веде правила<br />сповіщень як код.</div>"]
    style 2 fill:#1f4e78,stroke:#153654,color:#ffffff
    4["<div style='font-weight: bold'>Розподілені застосунки</div><div style='font-size: 70%; margin-top: 0px'>[Software System]</div><div style='font-size: 80%; margin-top:10px'>Контейнеризовані сервіси<br />(order, payment, auth), що<br />пишуть структуровані логи у<br />stdout.</div>"]
    style 4 fill:#8c8c8c,stroke:#626262,color:#ffffff
    5["<div style='font-weight: bold'>Telegram Bot API</div><div style='font-size: 70%; margin-top: 0px'>[Software System]</div><div style='font-size: 80%; margin-top:10px'>Канал доставки сповіщень.</div>"]
    style 5 fill:#8c8c8c,stroke:#626262,color:#ffffff
    6["<div style='font-weight: bold'>SMTP-сервер</div><div style='font-size: 70%; margin-top: 0px'>[Software System]</div><div style='font-size: 80%; margin-top:10px'>Резервний канал доставки<br />сповіщень e-mail.</div>"]
    style 6 fill:#8c8c8c,stroke:#626262,color:#ffffff

    subgraph 8 ["LogHub"]
      style 8 fill:#ffffff,stroke:#20517f,color:#20517f

      10["<div style='font-weight: bold'>ingest-service</div><div style='font-size: 70%; margin-top: 0px'>[Container: Python 3.12, FastAPI]</div><div style='font-size: 80%; margin-top:10px'>Перевіряє API-ключ, розбирає,<br />нормалізує (OTel), маскує ПД,<br />буферизує, пише в Loki; спул<br />при збоях.</div>"]
      style 10 fill:#5b9bd5,stroke:#3f6c95,color:#ffffff
      11["<div style='font-weight: bold'>query-service</div><div style='font-size: 70%; margin-top: 0px'>[Container: Python 3.12, FastAPI]</div><div style='font-size: 80%; margin-top:10px'>REST API пошуку й перегляду<br />trace, RBAC, будує LogQL з<br />екрануванням.</div>"]
      style 11 fill:#5b9bd5,stroke:#3f6c95,color:#ffffff
      12["<div style='font-weight: bold'>alert-service</div><div style='font-size: 70%; margin-top: 0px'>[Container: Python 3.12, FastAPI]</div><div style='font-size: 80%; margin-top:10px'>Обчислює правила сповіщень<br />(YAML у Git), автомат станів,<br />доставляє сповіщення.</div>"]
      style 12 fill:#5b9bd5,stroke:#3f6c95,color:#ffffff
      13[("<div style='font-weight: bold'>Сховище логів</div><div style='font-size: 70%; margin-top: 0px'>[Container: Grafana Loki 3.4]</div><div style='font-size: 80%; margin-top:10px'>Індексує лише мітки<br />service/env/level, вміст —<br />стиснуті чанки; ротація 14<br />днів.</div>")]
      style 13 fill:#5b9bd5,stroke:#3f6c95,color:#ffffff
      14[("<div style='font-weight: bold'>Prometheus</div><div style='font-size: 70%; margin-top: 0px'>[Container: Prometheus 3.2]</div><div style='font-size: 80%; margin-top:10px'>Збирає метрики сервісів<br />платформи (/metrics).</div>")]
      style 14 fill:#5b9bd5,stroke:#3f6c95,color:#ffffff
      15["<div style='font-weight: bold'>Grafana</div><div style='font-size: 70%; margin-top: 0px'>[Container: Grafana 11.5]</div><div style='font-size: 80%; margin-top:10px'>Дашборди «LogHub — огляд<br />сервісів», Explore по LogQL.</div>"]
      style 15 fill:#5b9bd5,stroke:#3f6c95,color:#ffffff
      9["<div style='font-weight: bold'>Агент збору</div><div style='font-size: 70%; margin-top: 0px'>[Container: Fluent Bit 3.2]</div><div style='font-size: 80%; margin-top:10px'>Читає stdout контейнерів<br />через драйвер fluentd,<br />буферизує на диску, пересилає<br />пакетами.</div>"]
      style 9 fill:#5b9bd5,stroke:#3f6c95,color:#ffffff
    end

    4-. "<div>Пише логи у stdout</div><div style='font-size: 70%'>[Docker fluentd driver, TCP 24224]</div>" .->9
    4-. "<div>Надсилає логи без агента</div><div style='font-size: 70%'>[HTTP POST /api/v1/logs, JSON]</div>" .->10
    9-. "<div>Пересилає пакети записів</div><div style='font-size: 70%'>[HTTP POST /api/v1/logs, X-Api-Key]</div>" .->10
    10-. "<div>Записує потоки</div><div style='font-size: 70%'>[HTTP Push API, ≤ 1 МБ]</div>" .->13
    11-. "<div>Виконує запити</div><div style='font-size: 70%'>[HTTP, LogQL]</div>" .->13
    12-. "<div>Обчислює правила кожні 30 с</div><div style='font-size: 70%'>[HTTP, LogQL]</div>" .->13
    15-. "<div>Читає логи для дашбордів</div><div style='font-size: 70%'>[HTTP, LogQL]</div>" .->13
    15-. "<div>Читає метрики</div><div style='font-size: 70%'>[HTTP, PromQL]</div>" .->14
    14-. "<div>Збирає метрики</div><div style='font-size: 70%'>[HTTP GET /metrics]</div>" .->10
    14-. "<div>Збирає метрики</div><div style='font-size: 70%'>[HTTP GET /metrics]</div>" .->11
    14-. "<div>Збирає метрики</div><div style='font-size: 70%'>[HTTP GET /metrics]</div>" .->12
    12-. "<div>Доставляє сповіщення</div><div style='font-size: 70%'>[HTTPS]</div>" .->5
    12-. "<div>Доставляє сповіщення</div><div style='font-size: 70%'>[SMTP/TLS]</div>" .->6
    1-. "<div>Пошук, перегляд trace</div><div style='font-size: 70%'>[HTTPS, REST, Bearer]</div>" .->11
    1-. "<div>Дашборди</div><div style='font-size: 70%'>[HTTPS]</div>" .->15
    2-. "<div>Дашборди, Explore</div><div style='font-size: 70%'>[HTTPS]</div>" .->15

  end
```

## Deployment View

```mermaid
graph LR
  linkStyle default fill:#ffffff

  subgraph diagram ["Deployment View: LogHub - Production"]
    style diagram fill:#ffffff,stroke:#ffffff

    subgraph 39 ["Mac розробника (хост)"]
      style 39 fill:#ffffff,stroke:#444444,color:#444444

      subgraph 40 ["loghub-vm"]
        style 40 fill:#ffffff,stroke:#444444,color:#444444

        subgraph 41 ["Docker Engine + Compose plugin"]
          style 41 fill:#ffffff,stroke:#444444,color:#444444

          subgraph 42 ["app_net"]
            style 42 fill:#ffffff,stroke:#444444,color:#444444

            43["<div style='font-weight: bold'>Агент збору</div><div style='font-size: 70%; margin-top: 0px'>[Container: Fluent Bit 3.2]</div><div style='font-size: 80%; margin-top:10px'>Читає stdout контейнерів<br />через драйвер fluentd,<br />буферизує на диску, пересилає<br />пакетами.</div>"]
            style 43 fill:#5b9bd5,stroke:#3f6c95,color:#ffffff
          end

          subgraph 44 ["app_net + internal_net"]
            style 44 fill:#ffffff,stroke:#444444,color:#444444

            45["<div style='font-weight: bold'>ingest-service</div><div style='font-size: 70%; margin-top: 0px'>[Container: Python 3.12, FastAPI]</div><div style='font-size: 80%; margin-top:10px'>Перевіряє API-ключ, розбирає,<br />нормалізує (OTel), маскує ПД,<br />буферизує, пише в Loki; спул<br />при збоях.</div>"]
            style 45 fill:#5b9bd5,stroke:#3f6c95,color:#ffffff
            47["<div style='font-weight: bold'>query-service</div><div style='font-size: 70%; margin-top: 0px'>[Container: Python 3.12, FastAPI]</div><div style='font-size: 80%; margin-top:10px'>REST API пошуку й перегляду<br />trace, RBAC, будує LogQL з<br />екрануванням.</div>"]
            style 47 fill:#5b9bd5,stroke:#3f6c95,color:#ffffff
          end

          subgraph 48 ["ops_net + internal_net"]
            style 48 fill:#ffffff,stroke:#444444,color:#444444

            49["<div style='font-weight: bold'>alert-service</div><div style='font-size: 70%; margin-top: 0px'>[Container: Python 3.12, FastAPI]</div><div style='font-size: 80%; margin-top:10px'>Обчислює правила сповіщень<br />(YAML у Git), автомат станів,<br />доставляє сповіщення.</div>"]
            style 49 fill:#5b9bd5,stroke:#3f6c95,color:#ffffff
            50["<div style='font-weight: bold'>Grafana</div><div style='font-size: 70%; margin-top: 0px'>[Container: Grafana 11.5]</div><div style='font-size: 80%; margin-top:10px'>Дашборди «LogHub — огляд<br />сервісів», Explore по LogQL.</div>"]
            style 50 fill:#5b9bd5,stroke:#3f6c95,color:#ffffff
          end

          subgraph 51 ["internal_net"]
            style 51 fill:#ffffff,stroke:#444444,color:#444444

            52[("<div style='font-weight: bold'>Сховище логів</div><div style='font-size: 70%; margin-top: 0px'>[Container: Grafana Loki 3.4]</div><div style='font-size: 80%; margin-top:10px'>Індексує лише мітки<br />service/env/level, вміст —<br />стиснуті чанки; ротація 14<br />днів.</div>")]
            style 52 fill:#5b9bd5,stroke:#3f6c95,color:#ffffff
            57[("<div style='font-weight: bold'>Prometheus</div><div style='font-size: 70%; margin-top: 0px'>[Container: Prometheus 3.2]</div><div style='font-size: 80%; margin-top:10px'>Збирає метрики сервісів<br />платформи (/metrics).</div>")]
            style 57 fill:#5b9bd5,stroke:#3f6c95,color:#ffffff
          end

        end

      end

    end

    subgraph 62 ["GitHub"]
      style 62 fill:#ffffff,stroke:#444444,color:#444444

      63["<div style='font-weight: bold'>GitHub Actions</div><div style='font-size: 70%; margin-top: 0px'>[Infrastructure Node: Runner]</div><div style='font-size: 80%; margin-top:10px'>CI/CD: lint → test → build →<br />Trivy → push → deploy</div>"]
      style 63 fill:#ffffff,stroke:#444444,color:#444444
      64["<div style='font-weight: bold'>GHCR</div><div style='font-size: 70%; margin-top: 0px'>[Infrastructure Node: Container Registry]</div><div style='font-size: 80%; margin-top:10px'>Реєстр образів<br />ghcr.io/ihorslav/andrukhov-loghub/*:<sha></div>"]
      style 64 fill:#ffffff,stroke:#444444,color:#444444
    end

    43-. "<div>Пересилає пакети записів</div><div style='font-size: 70%'>[HTTP POST /api/v1/logs, X-Api-Key]</div>" .->45
    45-. "<div>Записує потоки</div><div style='font-size: 70%'>[HTTP Push API, ≤ 1 МБ]</div>" .->52
    47-. "<div>Виконує запити</div><div style='font-size: 70%'>[HTTP, LogQL]</div>" .->52
    49-. "<div>Обчислює правила кожні 30 с</div><div style='font-size: 70%'>[HTTP, LogQL]</div>" .->52
    50-. "<div>Читає логи для дашбордів</div><div style='font-size: 70%'>[HTTP, LogQL]</div>" .->52
    57-. "<div>Збирає метрики</div><div style='font-size: 70%'>[HTTP GET /metrics]</div>" .->45
    57-. "<div>Збирає метрики</div><div style='font-size: 70%'>[HTTP GET /metrics]</div>" .->47
    57-. "<div>Збирає метрики</div><div style='font-size: 70%'>[HTTP GET /metrics]</div>" .->49
    50-. "<div>Читає метрики</div><div style='font-size: 70%'>[HTTP, PromQL]</div>" .->57

  end
```
