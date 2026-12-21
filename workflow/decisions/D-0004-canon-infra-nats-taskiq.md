---
id: D-0004
title: 'Инфраструктура по канону: Postgres + NATS/Taskiq'
date: 2026-12-21
status: active
replaced_by: null
decided_by: owner
areas: [infrastructure, reconciliation]
rules: []
affects: []
resolve: null
immutable: false
---
# D-0004 Инфраструктура по канону: Postgres + NATS/Taskiq

## Контекст

Нужны периодическая сверка с оператором и доставка вебхуков мока с повторами; ТЗ требует выдерживать всплески
нагрузки. Канон стека (`~/.claude/architecture/canon/stacks/fastapi-async/scheduling.md`) — Taskiq на NATS JetStream,
кит это уже держит (`kit.scheduling`).

## Решение

PostgreSQL + NATS JetStream. Роли процессов из кита: `api`, `worker`, `scheduler`; периодическая сверка — `every()`
кита, тот же use case, что и ручная сверка; доставка и повторы вебхуков мока — задачи Taskiq. Outbox/relay/consumer —
только если появится событие между сервисами. Redis не заводится, пока его ничто не требует.

## Отвергнуто

- Только Postgres (цикл с advisory lock, очередь на `SKIP LOCKED`): проще запуск, но отступление от канона и свой код
  вместо готового кита.

## Последствия

- NATS в compose и на qa-стенде; планировщик — ровно одна реплика (канон).
- Больше движущихся частей для читающего: схема процессов — в сдаточном документе.

## История

- 2026-12-21 — выбрано владельцем окном при разборе условий.
