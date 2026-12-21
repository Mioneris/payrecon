---
id: D-0040
title: Ключи панелей SPA подставляет прокси Vite и nginx
date: 2026-12-21
status: active
replaced_by: null
decided_by: owner
areas: [frontend, api, delivery]
rules: []
affects: []
resolve: null
immutable: false
---
# D-0040 Ключи панелей SPA подставляет прокси Vite и nginx

## Контекст
Панели 5.3 ходят в ручки с серверными ключами: сверка `shop` — `Bearer <SHOP_PANEL_KEY>` ([D-0033](D-0033-shop-reconciliation-panel-key.md)), сбои
`paymock` — ключ магазина ([D-0025](D-0025-paymock-panel-merchant-key.md)). Оба решения велят подставлять ключ на прокси и не пускать его в бандл, но не
говорят, какой прокси. У SPA их два: dev-сервер Vite (`frontend/vite.config.ts`) и nginx контейнера
(`frontend/nginx.conf`, порт 8080, 5.2). Проверяющий поднимает `docker compose up` и открывает :8080.

## Решение
- Отдельный префикс `/panel/api/…` только для ручек панелей: `/panel/api/shop/v1/reconciliation/…` → `shop-api` с
  `Authorization: Bearer <SHOP_PANEL_KEY>`; `/panel/api/paymock/v1/{fault-rules, webhook-deliveries,
  events/{id}/redeliver}` → `paymock-api` с ключом магазина. Прочие ручки мерчанта через префикс не открываются;
  заголовок `Authorization` браузера прокси перезаписывает.
- Подставляют оба прокси: Vite (`npm run dev`, `vite preview`) из `frontend/.env*` без префикса `VITE_`, nginx — из
  env сервиса `frontend` в `docker-compose.yml` через шаблон `envsubst` образа (`/etc/nginx/templates`). В образе и
  бандле ключей нет; без переменных контейнер не стартует.
- Значения — dev-умолчания `.env.example` (`pk_payrecon_dev_panel_key`, `sk_test_payrecon_dev`).

## Отвергнуто
- Только прокси Vite: compose не трогается, но демо R3/R4 проверяющему — только через `npm run dev`.
- Ввод ключа на странице (`sessionStorage`): без правок прокси, но расходится с [D-0025](D-0025-paymock-panel-merchant-key.md), [D-0033](D-0033-shop-reconciliation-panel-key.md) и контрактом
  сверки (ключ не в браузерном хранилище), лишний шаг демо.

## Последствия
- Кто открыл :8080, управляет сбоями и сверкой: допущение демо, в сдаточном документе — «в проде панель за своей
  аутентификацией».
- Сервис `frontend` в `docker-compose.yml` получает `SHOP_PANEL_KEY` и `PAYMOCK_MERCHANT_API_KEY`; CI фронта
  проверяет, что ни одного ключа нет в `dist`.

## История
- 2026-12-21 — выбрано владельцем окном в `/plan` 5.3 (рекомендация).
