# ADR-0003: Агент збору — Fluent Bit

Статус: прийнято (02.12.2026)

## Контекст

Потрібен легкий агент із виходом HTTP JSON. Альтернативи: Filebeat, Vector, Promtail.

## Рішення

Fluent Bit, вхід forward (драйвер Docker fluentd), вихід http у ingest-service.

## Наслідки

Малий обсяг пам'яті; конфігурація в deploy/fluent-bit.conf; сервіс приймання не прив'язаний до агента.
