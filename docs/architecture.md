# Архитектура payrecon

Какие сервисы есть, из каких процессов они состоят, как их запустить; доменная модель и API — по мере реализации.

## Сервисы

| Сервис | Пакет | Назначение | Схема БД | Префикс HTTP |
|---|---|---|---|---|
| shop | `services/shop` | магазин: покупатели, заказы, баланс, пополнения, сверка | `shop` | `/api/shop` |
| paymock | `services/paymock` | мок платёжного оператора | `paymock` | `/api/paymock` |

Общий код — кит `packages/kit` (HTTP-приложение, health, БД, миграции, логирование, DI). Сервисы друг друга не
импортируют, кит не импортирует сервисы: это проверяет `lint-imports` (`pyproject.toml`, секция import-linter).

Слои сервиса: `domain` ← `application` ← `infrastructure` | `presentation` ← `bootstrap`. Домен — чистый Python,
из кита ему доступны только `kit.domain`, `kit.errors`, `kit.ids`.

## Процессы

Один образ на сервис (`Dockerfile`, `--build-arg SERVICE=<svc>`); что запускает процесс, решает роль — первый
аргумент: `python -m <svc> <role>`.

| Процесс | Команда | Что делает |
|---|---|---|
| `api` | `python -m <svc> api` | HTTP API сервиса на порту 8000 внутри контейнера |
| миграции | `alembic -c /app/alembic.ini upgrade head` | одноразовый процесс: схема сервиса и её ревизии, затем выход с кодом 0 |

Пока у сервисов есть только роль `api`. Фоновые роли (`worker`, `scheduler`) появятся вместе с первой задачей,
которой они нужны.

```
                 ┌─────────────┐
                 │ postgres 18 │◀──────────────┬───────────────┬──────────────┐
                 └─────────────┘               │               │              │
                        ▲                      │               │              │
         migrate-shop ──┘ (схема shop)   shop-api :8000   paymock-api :8001   │
         migrate-paymock ─────────────────────────────────────────────────────┘ (схема paymock)

                 ┌────────────────┐
                 │ nats JetStream │  брокер для фоновых ролей; API его не использует
                 └────────────────┘
```

Обе миграции идут параллельно в одну БД: у каждой своя схема и свой advisory-лок `alembic:<schema>`. Таблица
`alembic_version` лежит в схеме сервиса.

## shop: покупатели, demo-вход, каталог, заказы, баланс

Все адреса — под `/api/shop/v1`. Ошибки — `{code, message, extra}`; деньги — строка с двумя знаками (`"80.00"`), время —
ISO-8601 с зоной. Списки — страницы limit/offset (см. § «Списки»).

| Ручка | Доступ | Ответ |
|---|---|---|
| `GET /demo/customers` | публичная | покупатели `{id, name}` по возрастанию id |
| `POST /demo/login` `{customer_id}` | публичная | `{access_token, token_type: "bearer", expires_in, customer}`; неизвестный — 404 `customer_not_found` |
| `GET /products` | публичная | каталог `{id, sku, title, price}` по возрастанию id |
| `POST /orders` `{product_id}` | покупатель | 201 заказ `{id, product_id, amount, status: "unpaid", created_at, paid_at: null}`; неизвестный товар — 404 `product_not_found` |
| `GET /orders` | покупатель | свои заказы, новые первыми |
| `GET /orders/{order_id}` | покупатель | свой заказ; чужой и несуществующий одинаково — 404 `order_not_found` |
| `POST /orders/{order_id}/pay` | покупатель | 200 заказ `status: "paid"` с `paid_at`; повтор над оплаченным — 200, то же тело, ничего не пишется; не хватает — 422 `insufficient_funds` (`extra: {order_id, amount, balance}`); чужой и несуществующий — 404 `order_not_found`; нет счёта — 404 `account_not_found`; счёт занят дольше `lock_timeout` — 503 `busy` + `Retry-After` |
| `GET /account` | покупатель | свой счёт `{currency: "USD", balance}`; нет счёта — 404 `account_not_found` |
| `GET /account/ledger` | покупатель | свои проводки, новые первыми: `{id, kind, amount, balance_after, order_id, top_up_id, created_at}`; нет счёта или проводок — `items: []` |

Ручки покупателя требуют `Authorization: Bearer <access_token>`: без заголовка — 401 `token_missing`, негодный или
чужой токен — 401 `token_invalid`, истёкший — 401 `token_expired`.

Данные — схема `shop`: `customers`, `accounts` (один счёт на покупателя, USD, баланс не ниже нуля), `products` (цена
больше нуля), `orders` (сумма больше нуля, статус `unpaid | paid`, `paid_at` заполнен ровно у `paid`),
`ledger_entries` (проводки, только вставка). Структура и демо-сид — разные ревизии. Сид: покупатели «Анна», «Борис» и «Fuzz» (учётная запись фаззинга) со счётом 0.00 каждый;
товары `HEADPHONES-80` (80.00), `MUG-15` (15.00), `BACKPACK-120` (120.50).

### Допущения

- **Demo-вход без пароля.** Токен выдаётся любому покупателю сида по его id — это смысл demo-входа; другого входа нет.
- **Ключ подписи в памяти.** Роль `api` при старте генерирует ключ Ed25519 и случайный `kid`; ключей нет ни в репо, ни в
  окружении. Следствия: после рестарта `api` прежние токены отвечают 401 `token_invalid` — клиент входит заново;
  `api` работает одной репликой. Отзыва токенов нет: токен действует до `exp` (`DEMO_AUTH_TOKEN_TTL_S`, по умолчанию
  86400 с). Настройки `DEMO_AUTH_*` (`ISSUER`, `AUDIENCE`, `TOKEN_TTL_S`, `LEEWAY_S`) имеют значения по умолчанию.
- **Каталог — сид без управления.** Ручек создания и изменения товаров нет; сумму заказа сервер берёт из цены
  товара на момент создания, клиент цену не передаёт (поле `amount` или `price` в теле — 422).
- **Заказ — один товар.** Количества и позиций нет.
- **Один счёт на покупателя.** Счёт не адресуется id: ручки баланса и ленты, оплата — всегда по счёту актора.
- **Пополнения пока нет.** Зачисление (`CreditTopUp`) есть в коде, но вызывает его приём пополнений — следующая
  подфаза; до неё баланс сидированных счетов — 0.00, и оплата отвечает `insufficient_funds`.

### Деньги и конкурентность

- **Лента проводок.** Каждое изменение баланса — строка `ledger_entries`: `order_debit` (оплата заказа) или
  `topup_credit` (зачисление пополнения). Сумма со знаком: списание отрицательное (`"-80.00"`), зачисление
  положительное. `balance_after` — баланс после проводки. Строки только вставляются.
- **Инварианты.** I1: `accounts.balance` = `SUM(amount)` проводок счёта ≥ 0. I3: заказ списывается не больше раза,
  отказ ничего не пишет. Страховка в БД: `uq_ledger_entries_order_id`, `uq_ledger_entries_top_up_id`, CHECK ссылки
  по виду, знака и `balance_after >= 0`, `ck_accounts_balance_not_negative`.
- **Блокировка.** Оплата и зачисление берут строку счёта `FOR NO KEY UPDATE`, оплата затем — строку заказа. Порядок
  везде «счёт → заказ», поэтому взаимных блокировок между командами нет. Две оплаты с одного счёта идут по очереди:
  вторая видит уже уменьшенный баланс (счёт 100.00, две оплаты по 80.00 — одна `paid`, вторая `insufficient_funds`).
- **503 `busy`.** Блокировку ждут не дольше `lock_timeout` соединения (2 с); дальше — 503 `busy` с `Retry-After`,
  ничего не записано, тот же запрос можно повторить.
- **Идемпотентность.** Оплата — по заказу: повтор над оплаченным отвечает тем же заказом. Зачисление — по
  `top_up_id`: вставка `ON CONFLICT DO NOTHING`, повтор — без изменений.
- **`fillfactor = 70` у `accounts`.** Строка счёта обновляется при каждой оплате; свободное место на странице
  оставляет обновление HOT.

## Списки

Один формат во всех сервисах (D-0018): запрос `?limit=&offset=`, `limit` 1..100 (по умолчанию 20), `offset`
0..2147483647 (по умолчанию 0); вне диапазона или не целое — 422 `validation_failed`. Ответ
`{items, total, limit, offset}`: `total` — число строк, видимых актору, `limit` и `offset` — эхо запроса;
`offset ≥ total` — 200 с `items: []`. Порядок стабилен: ключ сортировки, при равенстве — `id`.

Страница и `total` читаются двумя запросами без транзакции: при параллельной записи они могут разойтись на строку,
а вставка в начало списка «новые первыми» сдвигает следующие страницы. Для экранов это допустимо; ленту сверки
(`GET /api/paymock/v1/events`) это не касается — см. § paymock.

**Breaking-изменение API `shop` (подфаза 3.1).** У `GET /demo/customers`, `GET /products`, `GET /orders`,
`GET /account/ledger` параметр `cursor` убран (лишний параметр игнорируется), в ответе вместо `next_cursor` —
`total`, `limit`, `offset`; 422 `invalid_cursor` больше нет. Внешних потребителей не было: SPA появится в 5.1.

## paymock: платежи и лента событий

Мок платёжного оператора в форме PaymentIntents/Events (D-0009), статусы — D-0010. Все адреса — под
`/api/paymock/v1`, ошибки и деньги — как у `shop`.

| Ручка | Доступ | Ответ |
|---|---|---|
| `POST /payments` `{amount, currency: "USD", merchant_reference}` + заголовок `Idempotency-Key` | ключ магазина | 201 платёж `{id, merchant_reference, amount, currency, status: "requires_payment", client_secret, card_last4: null, failure_code: null, expires_at, created_at, updated_at}`; повтор с тем же ключом и теми же параметрами — 201, тот же платёж в текущем состоянии и `Idempotent-Replayed: true`; тот же ключ с другими `amount`/`merchant_reference` — 409 `idempotency_key_reused`; `amount` `"0"` — 422 `amount_invalid` |
| `GET /payments/{payment_id}` | ключ магазина | платёж; несуществующий — 404 `payment_not_found` |
| `GET /events?limit=&offset=` | ключ магазина | лента событий по `seq`: `{items: [{id, type, seq, created_at, data: {object: платёж без client_secret}}], total, limit, offset}` |
| `POST /payments/{payment_id}/confirm` `{client_secret, card: {number, exp_month, exp_year, cvc}}` | публичная, по `client_secret` | 200 `{id, status, amount, currency, card_last4, failure_code, expires_at}`; нет платежа или секрет не совпал — 404 `payment_not_found`; платёж уже финальный — 409 `payment_status_conflict` (`extra.status`); срок вышел — 409 `payment_expired` (`extra.expires_at`); номер не тестовый — 422 `card_not_supported` (`extra.last4`) |

Ключ магазина — `Authorization: Bearer <PAYMOCK_MERCHANT_API_KEY>`: без заголовка — 401 `api_key_missing`, чужая
схема или неверный ключ — 401 `api_key_invalid`, оба с `WWW-Authenticate: Bearer`.

Порядок проверок confirm: схема тела (422 `validation_failed`) → платёж и секрет (404) → статус (409) → срок (409) →
карта (422) → исход. Исход карты:

| Номер | Статус | `failure_code` | Событие |
|---|---|---|---|
| `4242424242424242` | `succeeded` | — | `payment.succeeded` |
| `4000000000000002` | `failed` | `card_declined` | `payment.failed` |
| `4000000000009995` | `failed` | `insufficient_funds` | `payment.failed` |

Отказ карты — исход, а не ошибка: 200 со статусом `failed`, событие пишется. Статусы: `requires_payment` →
`succeeded | failed | expired`, из финальных переходов нет. Переход в `expired` делает таймер (3.2); до него
просроченный платёж остаётся `requires_payment`, а confirm отвечает 409 `payment_expired`.

**Лента без пропусков.** Событие пишется в транзакции подтверждения. Перед вставкой она берёт
`pg_advisory_xact_lock(1885436269)` и до commit получает `seq` из `paymock.events_seq`, поэтому порядок `seq`
совпадает с порядком commit. Видимая часть ленты всегда префикс, строки только добавляются: магазин хранит
смещение и читает `offset − K` с перекрытием. Цена — финализации платежей идут строго по одной. Ожидание блокировки
дольше `lock_timeout` (2 с) даёт 503 `busy`, ничего не записано.

Данные — схема `paymock`: `payments` (`uq (merchant_id, idempotency_key)`, сумма больше нуля, валюта `USD`, CHECK
согласованности `card_last4`/`failure_code` со статусом) и `events` (`seq bigint` unique, FK на платёж, только
вставка).

### Допущения

- **Один магазин из окружения.** Таблицы магазинов нет: `PAYMOCK_MERCHANT_ID` и `PAYMOCK_MERCHANT_API_KEY` задаёт
  окружение (в dev-compose — `sk_test_payrecon_dev`). Ключ сравнивается по SHA-256 за постоянное время. Лента
  отдаёт все события: магазин один.
- **Срок оплаты — 30 минут** (`PAYMOCK_PAYMENT_TTL_S`, по умолчанию 1800). Граница включительная: в `expires_at`
  платёж уже не оплатить.
- **Тестовые карты** — номера и коды docs.stripe.com/testing. Полный номер не хранится и не попадает в ответы, только
  `card_last4`.
- **`failed` — финальный.** У Stripe отказ возвращает intent в `requires_payment_method`; здесь новая попытка — новый
  платёж (D-0010).
- **`client_secret` хранится открыто:** повтор создания обязан вернуть его снова. Это доступ к одному платежу, а не
  учётные данные.
- **`Idempotency-Key` бессрочный**, повтор отвечает текущим состоянием платежа, а не сохранённым первым ответом.
- **Браузер и confirm — один origin** через прокси SPA (5.1); CORS выключен.

## Health

| Путь | Ответ |
|---|---|
| `GET /api/<svc>/health` | 200 `{"status":"ok"}`: процесс жив |
| `GET /api/<svc>/ready` | 200 `{"status":"ready","failed":[]}`, если доступен PostgreSQL; иначе 503 `{"status":"unavailable","failed":["postgres"]}` |

OpenAPI — `/api/<svc>/openapi.json`, Swagger UI — `/api/<svc>/docs`.

## Порты dev-окружения

| Сервис compose | Порт на хосте |
|---|---|
| `postgres` | 5432 |
| `nats` | 4222 (клиенты), 8222 (мониторинг) |
| `shop-api` | 8000 |
| `paymock-api` | 8001 |

## Запуск

```bash
docker compose up -d --build --wait   # postgres, nats, миграции обеих схем, оба API (ждёт healthcheck)
curl localhost:8000/api/shop/ready
curl localhost:8001/api/paymock/ready
docker compose down                   # тома pgdata и natsdata остаются; -v удаляет данные
```

`.env` не нужен: у переменных есть значения по умолчанию прямо в `docker-compose.yml`, а `.env.example`
перечисляет их на случай переопределения.

## Проверки кода

Локально и в GitHub Actions (`.github/workflows/gates.yml`) выполняются одни и те же команды:

```bash
uv sync --all-packages
uv run ruff check --no-fix .
uv run ruff format --check .
uv run pyright -p pyproject.toml
uv run lint-imports
```

Acceptance против запущенного compose и порядок всех проверок — [testing.md](testing.md).
