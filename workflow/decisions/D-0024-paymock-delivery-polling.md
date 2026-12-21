---
id: D-0024
title: Доставка вебхуков и истечение платежа в paymock — опрос таблиц, без outbox и schedule_once
date: 2026-12-21
status: active
replaced_by: null
decided_by: owner
areas: [operator, infrastructure, payments]
rules: []
affects: [paymock.application, paymock.presentation.tasks]
resolve: null
immutable: false
---
# D-0024 Доставка вебхуков и истечение платежа в paymock — опрос таблиц, без outbox и schedule_once

## Контекст

Подфаза 3.2: доставка вебхуков с повторами и сбоями по заказу и таймер истечения неоплаченного платежа. Канон
(`stacks/fastapi-async/scheduling.md` § «Как ставить») ставит отложенное действие из консьюмера своего outbox-события,
потому что постановка сразу после commit — это dual write. [D-0004](D-0004-canon-infra-nats-taskiq.md) не заводит outbox/relay/consumer, пока нет
события между сервисами. У `paymock` нет outbox, есть только роль `api`. Брифинг —
`.claude/briefing-paymock-webhooks.md`.

## Решение

Источник правды — строки в БД, которые пишутся в той же транзакции, что и факт. Процессы Taskiq только опрашивают их
(паттерн Polling publisher):
- **доставка**: строка `webhook_delivery` пишется в транзакции события вместе с применением `fault_rule`. Диспетчер
  `every(1 с)` scheduler'а забирает созревшие строки (`next_attempt_at <= now`, `FOR UPDATE SKIP LOCKED`, аренда) и
  передаёт их задаче доставки воркера. Повторы, `delay` и ручная повторная доставка идут тем же путём, через
  `next_attempt_at`;
- **истечение**: периодическая сверка просроченных платежей раз в несколько секунд по частичному индексу
  `(expires_at) WHERE status = 'requires_payment'`, каждый платёж — своей транзакцией с блокировкой строки и проверкой
  состояния. `schedule_once` не используется, `api` в NATS не ходит.

Это отступление от канона, поэтому нужно правило проекта `.claude/rules/` с причиной.

## Отвергнуто

- Опрос для доставки + `schedule_once` на `expires_at` после commit `CreatePayment`: точно в срок, как в формулировке
  roadmap, но остаётся точка dual write, и `api` получает соединение с NATS.
- Канон целиком (outbox + relay + consumer + inbox, событие `payment.created`): примерно +40–50% труда, +2 роли на
  стенде, пересмотр [D-0004](D-0004-canon-infra-nats-taskiq.md). Повторы и `delay` всё равно ставились бы из воркера после commit, и сверка всё равно
  была бы нужна.
- Постановка сразу после commit (`kiq`/`schedule_once` из use case) + сверка: dual write в каждой точке. Microservices.io
  и AWS описывают такую схему как дефект, а не как паттерн.

## Последствия

- Опрос БД раз в секунду. Вебхук уходит в пределах примерно 1–2 с, платёж истекает с опозданием до интервала сверки
  (допущение в docs).
- Порядок доставок одного платежа не гарантирован (PostgreSQL 18: `ORDER BY` + `SKIP LOCKED`). Магазин дедуплицирует
  по `event_id` (4.1).
- Роли `paymock`: `api`, `worker`, `scheduler` (одна реплика). Relay и consumer не появляются.

## История

- 2026-12-21 — выбрано владельцем окном при `/investigate` 3.2, после сравнения трудозатрат и сверки с открытыми
  источниками (microservices.io Transactional outbox / Polling publisher, AWS Prescriptive Guidance, PostgreSQL 18
  SELECT § The Locking Clause).
