---
paths:
  - "services/paymock/**"
---

# Фоновая работа paymock — опрос таблиц, без outbox и `schedule_once`

Перекрывает канон центра `~/.claude/architecture/canon/stacks/fastapi-async/scheduling.md` § «Как ставить» для
`paymock` ([D-0024](../../decisions/D-0024-paymock-delivery-polling.md)). Причина: событие оператора не уходит в брокер ([D-0004](../../decisions/D-0004-canon-infra-nats-taskiq.md)), outbox + relay + consumer ради
одной отложенной постановки — +40–50% труда и две роли; постановка сразу после commit — dual write.

- **Источник правды — строка в БД**, записанная в транзакции факта:
  - доставка вебхука — `webhook_deliveries` пишется `PlanDeliveries` сразу после `events.append` (под блокировкой
    ленты), с применением `fault_rules`; повтор, `delay` и ручная доставка — тем же `next_attempt_at`;
  - истечение — сам платёж (`status = 'requires_payment' AND expires_at <= now`), частичный индекс.
- **Процессы только опрашивают:** scheduler (одна реплика) кикает периодические задачи `PERIODIC`
  (`presentation/tasks.py`), worker их исполняет. Диспетчер арендует строки одной командой (`MATERIALIZED` CTE,
  `FOR UPDATE SKIP LOCKED`) и ставит задачу доставки **после commit** аренды: потерянная постановка лишь ждёт конца аренды.
- **Не делать в `paymock`:** `kiq` / `schedule_once` из use case после commit; NATS в роли `api`; повторы доставки через
  `TaskRetryMiddleware` кита (его паузы ограничены `ack_wait` 120 с, расписанию вебхуков нужны минуты) — middleware
  остаётся для сбоев инфраструктуры.
- **Идемпотентность попытки:** задача доставки пишет исход, только если доставка ещё `scheduled` с тем же `attempt`;
  неудача HTTP — исход в строке, не исключение. Дубль POST возможен (аренда истекла при живой отправке) — получатель
  дедуплицирует по `event_id`.
- Новая фоновая работа `paymock` идёт тем же путём; иной путь — сначала решение.
