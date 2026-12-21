---
id: D-0015
title: Сумма проводки в ленте — со знаком
date: 2026-12-21
status: active
replaced_by: null
decided_by: owner
areas: [ledger, api]
rules: []
affects: [shop.ledger_entries]
resolve: null
immutable: false
---
# D-0015 Сумма проводки в ленте — со знаком

## Контекст

Подфаза 2.2 вводит неизменяемую ленту `ledger_entries` (списание заказа, зачисление пополнения). Инвариант I1 —
баланс счёта = сумма его проводок ≥ 0 (`knowledge/roadmap.md` § «Сущности shop»). `Money` домена неотрицателен
(`services/shop/src/shop/domain/money.py:27-34`). Брифинг `.claude/briefing-ledger-order-payment.md`.

## Решение

`ledger_entries.amount` хранится и отдаётся API со знаком: списание `order_debit` отрицательное (`-80.00`),
зачисление `topup_credit` положительное. CHECK знака по `kind`. I1 — простой `SUM(amount) = balance`. В домене
`LedgerEntry.amount` — положительный `Money` плюс `kind`; знак — одно свойство домена `LedgerEntry.delta`, его
пишут маппер (в БД) и view (в API).

## Отвергнуто

- Положительная сумма и направление только в `kind`: I1 считается через `CASE` в SQL и тестах, фронт сам расставляет
  знак в истории.

## Последствия

- Ответ `GET /api/shop/v1/account/ledger` несёт `amount` строкой со знаком; `balance_after` — неотрицательный.

## История

- 2026-12-21 — выбрано владельцем окном при `/plan ledger-order-payment`.
