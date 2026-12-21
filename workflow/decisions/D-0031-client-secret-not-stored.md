---
id: D-0031
title: 'client_secret платежа не хранится в shop: на повторе — запрос к оператору'
date: 2026-12-21
status: active
replaced_by: null
decided_by: owner
areas: [payments, operator, security]
rules: []
affects: [shop.application, shop.infrastructure]
resolve: null
immutable: false
---
# D-0031 client_secret платежа не хранится в shop: на повторе — запрос к оператору

## Контекст

Подфаза 4.1: SPA подтверждает платёж в публичной ручке `paymock` по `client_secret` ([D-0009](D-0009-embedded-payment-form-mock.md)). Если повторить
создание пополнения, которое уже `pending` (перезагрузка, потерянный ответ), SPA снова нужен `client_secret`. Stripe:
«It should not be stored, logged, or exposed to anyone other than the customer»
(https://docs.stripe.com/api/payment_intents/object, 2026-12-21).

## Решение

- `client_secret` не хранится в БД `shop` и не пишется в логи.
- Первое создание отдаёт его из ответа `create_payment`.
- Повтор с тем же `Idempotency-Key`:
  - `pending` → `get_payment(operator_payment_id)` у оператора;
  - `created` → `create_payment` с тем же ключом (id пополнения);
  - финальное пополнение → `client_secret = null`.
- Статус пополнения из ответа оператора не меняется ([D-0010](D-0010-payment-page-status-expiry.md): магазин у оператора статус не спрашивает).
- `GET /top-ups/{id}` и список `client_secret` не отдают.

## Отвергнуто

- Хранить в `top_ups`: повтор без внешнего вызова, но против первоисточника Stripe — секрет оплаты лежит в БД магазина.
- Отдавать только в первом ответе: ни хранения, ни вызова, но после потерянного ответа или перезагрузки пополнение
  нельзя оплатить, остаётся ждать `expired`.

## Последствия

- Повтор создания зависит от доступности оператора: при сбое — 503 `operator_unavailable`, клиент повторяет.
- Порт оператора: `create_payment` и `get_payment`.

## История

- 2026-12-21 — выбрано владельцем окном `/resolve` после `/investigate` 4.1.
