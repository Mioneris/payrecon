---
id: D-0030
title: 'Приём вебхука оператора: дедупликация inbox кита, журнал — строка на приём'
date: 2026-12-21
status: active
replaced_by: null
decided_by: owner
areas: [payments, operator, infrastructure]
rules: []
affects: [shop.application, shop.presentation, shop.infrastructure]
resolve: null
immutable: false
---
# D-0030 Приём вебхука оператора: дедупликация inbox кита, журнал — строка на приём

## Контекст

Подфаза 4.1 (`.claude/briefing-top-up-webhook.md`). `paymock` может доставить одно событие несколько раз: повторы B8,
ручная повторная доставка, дубль POST при истёкшей аренде (`.claude/rules/paymock-background.md`). В модели roadmap у
`webhook_event` одновременно уникальный `event_id` и исход `duplicate`. Это несовместимо: строку повтора с тем же
`event_id` записать нельзя. Канон приёма вебхуков не описывает (B12). Stripe рекомендует «logging the event IDs you've
processed, and then not processing already-logged events», а также отвечать 2xx быстро и не полагаться на порядок
событий (https://docs.stripe.com/webhooks, 2026-12-21).

## Решение

- Повтор отсекает `SqlEventInbox` кита (`consumer="operator-webhook"`, `event_id` берётся из подписанного тела) в
  транзакции эффекта, по образцу `reference/orders/.../reactions.py:51-54`.
- `webhook_events` — журнал, одна строка на каждую доставку. `event_id` — обычный индекс без уникальности.
  Исходы: `applied`, `duplicate`, `late`, `rejected`.
- Обработка синхронная, в запросе: одна короткая транзакция (inbox → блокировки → зачисление или переход → строка
  журнала). Очереди нет.

## Отвергнуто

- Журнал как отметка: частичный `unique(event_id) WHERE signature_ok`, повтор пишется только в лог. Одна таблица и без
  очистки, но исход `duplicate` пропадает из данных, и «повтор не меняет баланс» нечем показать.
- Асинхронно — принять и поставить в очередь, как советует Stripe. Для этого `shop` нужны роли `worker`/`scheduler` и
  NATS уже в 4.1, то есть пересмотр [D-0004](D-0004-canon-infra-nats-taskiq.md), а баланс меняется с задержкой. Выигрыша нет: обработка занимает
  миллисекунды, а таймаут доставки — 5 с.

## Последствия

- Три новые таблицы `shop`: `top_ups`, `webhook_events`, `inbox`. Сущность `webhook_event` в roadmap правится:
  «`event_id` — индекс; уникальность приёма — inbox».
- Очистка `inbox` (`purge_inbox_once`) ждёт ролей `shop` из 4.2.
- Правило проекта о приёме вебхуков (B12) — `.claude/rules/` в 4.1.

## История

- 2026-12-21 — выбрано владельцем окном `/resolve` после `/investigate` 4.1.
