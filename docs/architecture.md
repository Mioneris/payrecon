# Архитектура payrecon

Баланс магазина, который пополняется через платёжного оператора и сверяется с ним. Документ описывает, какие сервисы
и процессы есть и как они связаны, какие данные хранят, как идёт пополнение от платежа до проводки, а затем — ручки
каждого сервиса, вебхуки, здоровье и запуск. Что делать, когда сценарий сломался, — [operations.md](operations.md).

## Обзор

Два сервиса в одном репозитории: `shop` — магазин с балансом покупателя, `paymock` — мок платёжного оператора. Браузер
ходит на один адрес — nginx контейнера `frontend` (:8080): он отдаёт SPA и проксирует `/api/shop/` в `shop-api` и
`/api/paymock/` в `paymock-api`, а ручки панелей под `/panel/api/` — туда же, подставляя серверный ключ (D-0040). Сервисы общаются по HTTP: магазин создаёт платежи и читает ленту событий оператора,
оператор присылает магазину подписанные вебхуки. NATS нужен только фоновым ролям (очереди задач Taskiq), PostgreSQL один —
у каждого сервиса своя схема.

```mermaid
flowchart LR
    browser(["Браузер"])

    subgraph stand["docker compose"]
        frontend["frontend<br/>nginx :8080"]

        subgraph shop_svc["shop"]
            shop_api["shop-api :8000"]
            shop_worker["shop-worker"]
            shop_sched["shop-scheduler"]
            migrate_shop["migrate-shop<br/>(разово)"]
        end

        subgraph paymock_svc["paymock"]
            paymock_api["paymock-api :8000"]
            paymock_worker["paymock-worker"]
            paymock_sched["paymock-scheduler"]
            migrate_paymock["migrate-paymock<br/>(разово)"]
        end

        nats[["NATS JetStream<br/>SHOP_TASKS · PAYMOCK_TASKS"]]
        pg[("PostgreSQL 18<br/>схемы shop и paymock")]
    end

    browser -->|"HTTP :8080"| frontend
    frontend -->|"/api/shop/"| shop_api
    frontend -->|"/api/paymock/"| paymock_api
    frontend -.->|"/panel/api/ + ключ панели"| shop_api
    frontend -.->|"/panel/api/ + ключ магазина"| paymock_api

    shop_api -->|"POST /payments<br/>GET /payments/id"| paymock_api
    paymock_worker -->|"POST /webhooks/operator<br/>подпись Paymock-Signature"| shop_api
    shop_worker -->|"GET /events<br/>лента для сверки"| paymock_api
    shop_api -.->|"GET /events<br/>ручная сверка"| paymock_api

    shop_sched -->|"задачи"| nats
    paymock_sched -->|"задачи"| nats
    nats -->|"задачи"| shop_worker
    nats -->|"задачи"| paymock_worker

    shop_api --> pg
    shop_worker --> pg
    paymock_api --> pg
    paymock_worker --> pg
    migrate_shop -->|"схема shop"| pg
    migrate_paymock -->|"схема paymock"| pg
```

Порты хоста — § «Порты dev-окружения». Внутри сети compose все API слушают :8000.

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
| `api` | `python -m <svc> api` | HTTP API сервиса на порту 8000 внутри контейнера; `HTTP_WORKERS` воркеров uvicorn на одном сокете (в compose `shop` — 4, `paymock` — 2), см. [Воркеры API и соединения PostgreSQL](#воркеры-api-и-соединения-postgresql) |
| `worker` | `python -m paymock worker` | задачи Taskiq: диспетчер и отправка вебхуков, истечение неоплаченных платежей; реплик сколько угодно |
| `scheduler` | `python -m paymock scheduler` | кикает периодические задачи (диспетчер доставок раз в 1 с, сверка истечения раз в 2 с); **ровно одна реплика** |
| `worker` | `python -m shop worker` | задачи Taskiq: сверка с лентой оператора по расписанию, очистка отметок inbox; реплик сколько угодно (второй запуск сверки при живом первом пропускается) |
| `scheduler` | `python -m shop scheduler` | кикает сверку (раз в `SHOP_RECONCILIATION_INTERVAL_S`, 60 с) и очистку inbox (раз в `SHOP_INBOX_PURGE_INTERVAL_S`, 300 с); **ровно одна реплика** |
| миграции | `alembic -c /app/alembic.ini upgrade head` | одноразовый процесс: схема сервиса и её ревизии, затем выход с кодом 0 |

Фоновые роли есть у обоих сервисов: у `paymock` (D-0024) и у `shop` (сверка с лентой оператора). Они опрашивают таблицы и ленту
оператора, outbox, relay и consumer нет, `api` в NATS не ходит. У фоновой роли нет HTTP: liveness-проба — `python -m kit.heartbeat` (файл,
который обновляет event loop процесса).

NATS — только потоки задач Taskiq `PAYMOCK_TASKS` и `SHOP_TASKS` (work queue): scheduler кладёт туда периодические
задачи, диспетчер `paymock` — задачу доставки на каждую арендованную строку. API брокер не использует.

Обе миграции идут параллельно в одну БД: у каждой своя схема и свой advisory-лок `alembic:<schema>`. Таблица
`alembic_version` лежит в схеме сервиса.

## Сущности

Одна БД, две схемы; сервисы читают только свою. Ограничения и индексы — в моделях (`persistence/models.py`) и ревизиях
миграций; ниже — связи и то, что держит инварианты. Подробности по таблицам — в разделах каждого сервиса.

**Схема `shop`** (11 таблиц и служебная `alembic_version`):

```mermaid
erDiagram
    customers ||--|| accounts : "один счёт"
    customers ||--o{ orders : "заказы"
    products ||--o{ orders : "товар"
    customers ||--o{ top_ups : "пополнения"
    accounts ||--o{ ledger_entries : "проводки"
    orders |o--o| ledger_entries : "order_debit"
    top_ups |o--o| ledger_entries : "topup_credit"
    reconciliation_runs ||--o{ reconciliation_items : "операции запуска"
    reconciliation_runs |o--o{ top_ups : "recovered_by_run_id"
    top_ups |o--o{ reconciliation_items : "top_up_id"

    accounts {
        uuid id PK
        uuid customer_id FK
        numeric balance
    }
    ledger_entries {
        uuid id PK
        uuid account_id FK
        uuid order_id FK
        uuid top_up_id FK
        numeric amount
        numeric balance_after
    }
    top_ups {
        uuid id PK
        uuid customer_id FK
        string status
        uuid operator_payment_id
        string credited_via
        uuid recovered_by_run_id FK
    }
    webhook_events {
        uuid id PK
        uuid event_id
        boolean signature_ok
        string outcome
    }
    inbox {
        string consumer PK
        uuid event_id PK
    }
    reconciliation_cursor {
        smallint id PK
        bigint position
    }
```

`webhook_events`, `inbox` и `reconciliation_cursor` ни с чем не связаны внешним ключом: журнал приёма вебхука, отметки
применённых событий и позиция в ленте оператора. Покупатели, товары и заказы — сид и оплата заказа; проводки только
вставляются.

**Схема `paymock`** (4 таблицы и служебная `alembic_version`):

```mermaid
erDiagram
    payments ||--o{ events : "события"
    events ||--o{ webhook_deliveries : "доставки"
    fault_rules |o--o{ webhook_deliveries : "применённое правило"
    payments |o--o{ fault_rules : "правило для платежа"

    payments {
        uuid id PK
        string merchant_reference
        string idempotency_key
        numeric amount
        string status
        datetime expires_at
    }
    events {
        uuid id PK
        uuid payment_id FK
        string type
        bigint seq
    }
    webhook_deliveries {
        uuid id PK
        uuid event_id FK
        uuid fault_rule_id FK
        string status
        int attempt
        datetime next_attempt_at
    }
    fault_rules {
        uuid id PK
        string mode
        int remaining
        uuid payment_id FK
    }
```

Лента `events` растёт только вставками, порядок задаёт `seq`; правило сбоя снимается мягким удалением (`is_deleted`).

### Инварианты shop

| | Инвариант | Чем держится |
|---|---|---|
| I1 | баланс счёта = сумма его проводок и не ниже нуля | проводка и `accounts.balance` меняются в одной транзакции под блокировкой строки счёта; в БД — `ck_accounts_balance_not_negative`, `ck_ledger_entries_balance_after_not_negative`, `ck_ledger_entries_amount_sign`. Равенства «баланс = сумма» ограничение БД не проверяет — его проверяет запрос из [operations.md](operations.md) |
| I2 | пополнение зачисляется не больше одного раза, каким бы путём оно ни пришло (вебхук, сверка, повтор, гонка) | `uq_ledger_entries_top_up_id`; `ck_top_ups_credit_matches_status` (`succeeded` ровно у зачисленного); первичный ключ `inbox (consumer, event_id)` гасит повтор вебхука; финальное пополнение отвечает `late`, а не зачисляет снова |
| I3 | заказ списывается не больше одного раза; отказ по нехватке средств ничего не пишет | `uq_ledger_entries_order_id`, `ck_orders_paid_at_matches_status`; повтор оплаты оплаченного заказа — 200 без записи |
| I4 | вебхук и сверка зачисляют одной и той же командой `SettleTopUp`; различает их только `credited_via` | `ck_top_ups_recovered_matches_credit`: `recovered_by_run_id` задан тогда и только тогда, когда `credited_via = reconciliation` |

## Потоки

Пополнение от создания до проводки. Сплошная линия — основной путь через вебхук; ветка `alt` — вебхук потерян, баланс
доводит сверка. Имена ручек и полей — из § «shop» и § «paymock» ниже.

Клиент — страница `/top-up` SPA ([frontend.md](frontend.md#пополнение)) или любой HTTP-клиент с токеном покупателя.

```mermaid
sequenceDiagram
    autonumber
    actor C as Клиент (SPA)
    participant S as shop-api
    participant P as paymock-api
    participant PW as paymock-worker
    participant SW as shop-worker
    participant DB as PostgreSQL

    C->>S: POST /api/shop/v1/top-ups {amount} + Idempotency-Key
    S->>DB: top_ups: status created
    S->>P: POST /api/paymock/v1/payments {amount, currency, merchant_reference = top_up.id}
    P-->>S: 201 платёж requires_payment, client_secret
    S->>DB: top_ups: status pending, operator_payment_id
    S-->>C: 201 {id, status pending, payment_id, client_secret}

    C->>P: POST /api/paymock/v1/payments/{id}/confirm {client_secret, card}
    P->>DB: платёж succeeded, events (seq), webhook_deliveries scheduled
    P-->>C: 200 {status succeeded}

    alt вебхук дошёл
        PW->>DB: диспетчер арендует доставку (раз в 1 с)
        PW->>S: POST /api/shop/v1/webhooks/operator, Paymock-Signature
        S->>DB: inbox, SettleTopUp: ledger_entries topup_credit, accounts.balance, top_ups succeeded (credited_via webhook), webhook_events applied
        S-->>PW: 200 {outcome applied}
    else вебхук потерян (сбой drop, отказ получателя на всех попытках)
        Note over SW,DB: раз в SHOP_RECONCILIATION_INTERVAL_S (60 с)
        SW->>P: GET /api/paymock/v1/events?offset&limit (ключ магазина)
        P-->>SW: страница ленты
        SW->>DB: SettleTopUp: ledger_entries topup_credit, balance, top_ups succeeded (credited_via reconciliation), reconciliation_items recovered
    end

    opt вебхук пришёл после сверки
        PW->>S: POST /api/shop/v1/webhooks/operator
        S-->>PW: 200 {outcome late}, баланс не меняется
    end

    C->>S: GET /api/shop/v1/account
    S-->>C: баланс с зачисленной суммой
```

Основной канал — вебхук: пополнение зачисляется через секунды после confirm (опрос диспетчера — раз в секунду).
Сверка — страховка; запускается по расписанию или вручную из панели ([reconciliation.md](reconciliation.md)). Оба пути
вызывают один шаг `SettleTopUp`, поэтому гонка вебхука и сверки зачисляет ровно один раз (I2, I4): проигравший видит
финальное пополнение и отвечает `late` (вебхук) или `already_applied` (сверка).

Если оператор недоступен при создании, `POST /top-ups` отвечает 503 `operator_unavailable`: пополнение остаётся
`created`, тот же запрос с тем же `Idempotency-Key` безопасно повторить.

## shop: покупатели, demo-вход, каталог, заказы, баланс, пополнения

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
| `POST /top-ups` `{amount}` + `Idempotency-Key` | покупатель | 201 `{id, amount, currency, status, credited_via, credited_at, created_at, payment_id, client_secret}`; повтор с тем же ключом и суммой — 201, то же пополнение, `Idempotent-Replayed: true`; другая сумма — 409 `idempotency_key_reused`; вне 1.00–10 000.00 — 422 `top_up_amount_out_of_range`; оператор недоступен — 503 `operator_unavailable` |
| `GET /top-ups` | покупатель | свои пополнения, новые первыми, без `payment_id` и `client_secret` |
| `GET /top-ups/{top_up_id}` | покупатель | своё пополнение; чужое и несуществующее — 404 `top_up_not_found` |
| `POST /webhooks/operator` | оператор, подпись `Paymock-Signature` | 200 `{outcome: applied \| duplicate \| late \| rejected}`; нет или неверная подпись — 400 `webhook_signature_invalid` |
| `POST /reconciliation/runs` | панель, `SHOP_PANEL_KEY` | 201 запуск сверки — итог `succeeded` или `failed`; идёт другой запуск — 409 `reconciliation_in_progress` (`extra.run_id`) |
| `GET /reconciliation/runs` | панель | запуски, новые первыми (`started_at`, затем `id`) |
| `GET /reconciliation/runs/{run_id}` | панель | запуск; нет такого — 404 `reconciliation_run_not_found` |
| `GET /reconciliation/runs/{run_id}/items?action=` | панель | что запуск сделал с каждым событием, в порядке обработки; фильтр по действию; нет запуска — 404 |

Ручки покупателя требуют `Authorization: Bearer <access_token>`: без заголовка — 401 `token_missing`, негодный или
чужой токен — 401 `token_invalid`, истёкший — 401 `token_expired`. Ручки панели (D-0033) — `Authorization: Bearer
<SHOP_PANEL_KEY>`: без заголовка — 401 `api_key_missing`, неверный ключ, иная схема или токен покупателя — 401
`api_key_invalid`. Подробно — [reconciliation.md](reconciliation.md).

Данные — схема `shop`: `customers`, `accounts` (один счёт на покупателя, USD, баланс не ниже нуля), `products` (цена
больше нуля), `orders` (сумма больше нуля, статус `unpaid | paid`, `paid_at` заполнен ровно у `paid`),
`ledger_entries` (проводки, только вставка; `top_up_id` — FK на пополнение), `top_ups` (пополнения: ключ уникален у
покупателя, платёж оператора — у одного пополнения, `succeeded` ровно у зачисленного), `webhook_events` (журнал
приёма вебхука, строка на запрос), `inbox` (отметки применённых событий оператора; старше 14 дней удаляются),
`reconciliation_runs` / `reconciliation_items` / `reconciliation_cursor` (запуски сверки, их операции, позиция в ленте
оператора; `top_ups.recovered_by_run_id` — запуск, восстановивший пополнение). Структура и демо-сид — разные
ревизии. Сид: покупатели «Анна», «Борис», «Fuzz» (учётная запись фаззинга), «Вера», «Глеб», «Дина», «Егор» со счётом
0.00 каждый; товары `HEADPHONES-80` (80.00), `MUG-15` (15.00), `BACKPACK-120` (120.50).

### Допущения

- **Demo-вход без пароля.** Токен выдаётся любому покупателю сида по его id — это смысл demo-входа; другого входа нет.
- **Ключ подписи — из окружения** (D-0043, заменил ключ в памяти D-0013). `DEMO_AUTH_SIGNING_SEED` — сид Ed25519,
  64 hex-символа, один на все воркеры и реплики `api`: токен, выданный одним воркером, принимает любой, и рестарт `api`
  токены не обесценивает. `kid` — первые 16 hex SHA-256 открытого ключа: со сменой сида прежние токены отвечают 401
  `token_invalid`, клиент входит заново. Без сида или с сидом не того вида `api` не стартует. Dev-значение — в
  `docker-compose.yml` и `.env.example`, оно не секрет; вне dev сид задаётся своим
  (`python -c "import secrets; print(secrets.token_hex(32))"`). Отзыва токенов нет: токен действует до `exp`
  (`DEMO_AUTH_TOKEN_TTL_S`, по умолчанию 86400 с). Остальные `DEMO_AUTH_*` (`ISSUER`, `AUDIENCE`, `TOKEN_TTL_S`,
  `LEEWAY_S`) имеют значения по умолчанию.
- **Каталог — сид без управления.** Ручек создания и изменения товаров нет; сумму заказа сервер берёт из цены
  товара на момент создания, клиент цену не передаёт (поле `amount` или `price` в теле — 422).
- **Заказ — один товар.** Количества и позиций нет.
- **Один счёт на покупателя.** Счёт не адресуется id: ручки баланса и ленты, оплата — всегда по счёту актора.
- **Пределы пополнения** — 1.00–10 000.00 USD включительно (D-0032).
- **Ключ идемпотентности пополнения** хранится бессрочно и свой у каждого покупателя. Повтор с другой суммой — 409, как
  у `paymock`; IETF draft-ietf-httpapi-idempotency-key-header-09 § 2.7 советует 422 — расхождение принято.
- **`client_secret` не хранится** (D-0031): есть только в ответе создания; на повторе магазин спрашивает платёж у
  оператора.
- **Вызов оператора** — таймаут 5 с, соединение 2 с (`OPERATOR_TIMEOUT_S`, `OPERATOR_CONNECT_TIMEOUT_S`); не сверено
  с первоисточником. Пополнение, для которого оператор так и не создал платёж, остаётся `created`: уборки нет.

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
  ничего не записано, тот же запрос можно повторить. На горячем счёте один запрос к БД ждёт блокировку несколько раз
  подряд: `lock_timeout` ограничивает каждое ожидание, а не их сумму, её обрывает `statement_timeout` (15 с, SQLSTATE
  57014). Ответ тот же — 503 `busy` с `Retry-After`; в логе случаи различает поле `sqlstate` (`55P03`, `40P01`, `57014`).
- **Идемпотентность.** Оплата — по заказу: повтор над оплаченным отвечает тем же заказом. Зачисление — по
  `top_up_id`: вставка `ON CONFLICT DO NOTHING`, повтор — без изменений.
- **`fillfactor = 70` у `accounts`.** Строка счёта обновляется при каждой оплате; свободное место на странице
  оставляет обновление HOT.

### Пополнение и приём вебхука

**Создание.** `POST /top-ups` — три шага, внешний вызов вне транзакции:
1. Транзакция 1: пополнение `created` (`ON CONFLICT` по ключу покупателя: повтор читает существующее и сверяет сумму).
2. Вызов оператора `POST /api/paymock/v1/payments` ключом магазина; `Idempotency-Key` и `merchant_reference` — id
   пополнения, поэтому повтор после потерянного ответа находит тот же платёж. У `pending` — `GET /payments/{id}`
   ради `client_secret`; финальное — без вызова.
3. Транзакция 2: блокировка пополнения, `pending` с id платежа (если пополнение уже сдвинулось — без изменений).

Таймаут, сбой соединения, 5xx и 429 оператора — 503 `operator_unavailable` + `Retry-After`, пополнение остаётся
`created`, тот же запрос безопасно повторить. Иной 4xx оператора — пополнение `failed` (лог `error`), ответ 201.
Статус в ответе — только магазина (D-0010).

**Приём вебхука** (`POST /webhooks/operator`, D-0030):
1. Подпись `Paymock-Signature` проверяется над сырым телом до разбора (`kit.webhooks.verify`, окно 300 с). Нет или
   неверна — 400 `webhook_signature_invalid` и строка журнала `signature_ok = false, rejected`; причина — только в
   логе. Id события берётся из подписанного тела, заголовок `Paymock-Event-Id` не читается.
2. Подписанное событие — одна транзакция: отметка inbox (`operator-webhook`, id события) → расчёт пополнения → строка
   журнала. Повтор события — `duplicate`, без эффекта.
3. Расчёт: пополнение ищется по `merchant_reference`. Нет такого, не UUID, чужие сумма, валюта или платёж,
   неизвестный тип, тело не событие — `rejected`. Финальное — `late`. `payment.succeeded` блокирует счёт, затем
   пополнение, пишет проводку `topup_credit` и `succeeded` с `credited_via = webhook`; `payment.failed` /
   `payment.expired` — `failed` / `expired`, проводки нет. Из `created` событие заполняет id платежа.

Всё, кроме неверной подписи, отвечает 200: повтор оператора исхода не изменит. 503 `busy` — только сбой хранилища,
оператор повторит. Тот же шаг расчёта вызывает сверка с `credited_via = reconciliation` — см.
[reconciliation.md](reconciliation.md).

| Переменная `shop-api` | По умолчанию | Что |
|---|---|---|
| `OPERATOR_API_URL` | — (dev: `http://paymock-api:8000/api/paymock`) | API оператора |
| `OPERATOR_API_KEY` | — (dev: `${PAYMOCK_MERCHANT_API_KEY}`) | ключ магазина у оператора |
| `OPERATOR_WEBHOOK_SECRET` | — (dev: `${PAYMOCK_MERCHANT_WEBHOOK_SECRET}`), не короче 16 | секрет подписи вебхука; только `shop-api`, `shop-worker` его не получает |
| `SHOP_PANEL_KEY` | — (dev: `pk_payrecon_dev_panel_key`), не короче 16 | ключ панели сверки (D-0033) |
| `DEMO_AUTH_SIGNING_SEED` | — (dev: значение в compose), 64 hex | сид Ed25519 подписи токенов demo-входа (D-0043) |
| `HTTP_WORKERS` | 1 (compose: `${SHOP_API_WORKERS:-4}`) | воркеры uvicorn роли `api` |
| `OPERATOR_TIMEOUT_S` / `OPERATOR_CONNECT_TIMEOUT_S` | 5 / 2 | таймауты вызова оператора |

## Списки

Один формат во всех сервисах (D-0018): запрос `?limit=&offset=`, `limit` 1..100 (по умолчанию 20), `offset`
0..2147483647 (по умолчанию 0); вне диапазона или не целое — 422 `validation_failed`. Ответ
`{items, total, limit, offset}`: `total` — число строк, видимых актору, `limit` и `offset` — эхо запроса;
`offset ≥ total` — 200 с `items: []`. Порядок стабилен: ключ сортировки, при равенстве — `id`.

Страница и `total` читаются двумя запросами без транзакции: при параллельной записи они могут разойтись на строку,
а вставка в начало списка «новые первыми» сдвигает следующие страницы. Для экранов это допустимо; ленту сверки
(`GET /api/paymock/v1/events`) это не касается — см. § paymock.

**Breaking-изменение API `shop` (курсорная пагинация убрана).** У `GET /demo/customers`, `GET /products`, `GET /orders`,
`GET /account/ledger` параметр `cursor` убран (лишний параметр игнорируется), в ответе вместо `next_cursor` —
`total`, `limit`, `offset`; 422 `invalid_cursor` больше нет. SPA (`frontend/`, [frontend.md](frontend.md)) читает страницы по `limit`/`offset`.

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

Порядок проверок confirm: схема тела (422 `validation_failed`) → платёж и секрет (404) → срок (409 `payment_expired`,
в том числе у уже истёкшего платежа) → статус (409 `payment_status_conflict`) → карта (422) → исход. Исход карты:

| Номер | Статус | `failure_code` | Событие |
|---|---|---|---|
| `4242424242424242` | `succeeded` | — | `payment.succeeded` |
| `4000000000000002` | `failed` | `card_declined` | `payment.failed` |
| `4000000000009995` | `failed` | `insufficient_funds` | `payment.failed` |

Отказ карты — исход, а не ошибка: 200 со статусом `failed`, событие пишется. Статусы: `requires_payment` →
`succeeded | failed | expired`, из финальных переходов нет. В `expired` платёж переводит фоновая сверка
(§ «Истечение платежа»); confirm после срока отвечает 409 `payment_expired` и до сверки, и после неё.

**Лента без пропусков.** Событие пишется в транзакции подтверждения. Перед вставкой она берёт
`pg_advisory_xact_lock(1885436269)` и до commit получает `seq` из `paymock.events_seq`, поэтому порядок `seq`
совпадает с порядком commit. Видимая часть ленты всегда префикс, строки только добавляются: магазин хранит
смещение и читает `offset − K` с перекрытием. Цена — финализации платежей идут строго по одной. Ожидание блокировки
дольше `lock_timeout` (2 с) даёт 503 `busy`, ничего не записано.

Данные — схема `paymock`: `payments` (`uq (merchant_id, idempotency_key)`, сумма больше нуля, валюта `USD`, CHECK
согласованности `card_last4`/`failure_code` со статусом, частичный индекс `expires_at WHERE status =
'requires_payment'` для сверки) и `events` (`seq bigint` unique, FK на платёж, только вставка); `fault_rules` и
`webhook_deliveries` — § «Вебхуки оператора».

**Истечение платежа** (D-0024). Периодическая задача `paymock-expire-overdue-payments` раз в 2 с берёт до 100
платежей `requires_payment` с `expires_at <= now` (старший срок первым) и истекает каждый своей транзакцией:
блокировка строки → `expired` → событие `payment.expired` → план доставки вебхука. Платёж, оплаченный в ту же
секунду, не истекает: блокировка строки и проверка статуса дают ровно один исход и одно событие. Отказ одного платежа
— WARNING в лог, следующий запуск попробует снова. Опоздание истечения — до интервала сверки (2 с) плюс очередь.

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
- **Браузер и confirm — один origin** через nginx контейнера `frontend` (и прокси Vite в `npm run dev`); CORS выключен.
- **Истечение — только сверкой** раз в 2 с, без таймера на каждый платёж (D-0024): `expired` наступает в пределах
  нескольких секунд после `expires_at`, а не ровно в срок.

## Вебхуки оператора

Второй канал сведений `paymock` после ленты: каждое событие отправляется магазину подписанным POST с повторами.
Через панель можно заказать сбой доставки. Решения — D-0024 (опрос таблиц), D-0025 (панель по ключу магазина),
D-0026 (ручная доставка мимо правил).

**Поток.**
1. Событие (`ConfirmPayment`, `ExpirePayment`) в своей транзакции, под блокировкой ленты, выбирает правило сбоя и
   пишет строку `webhook_deliveries`. Подтверждённое событие всегда имеет доставку, откатившееся — никогда.
2. Диспетчер `paymock-dispatch-webhook-deliveries` (раз в 1 с) одной командой арендует до 100 созревших строк
   (`next_attempt_at <= now`, `MATERIALIZED` CTE + `FOR UPDATE SKIP LOCKED`; аренда — сдвиг `next_attempt_at` на
   таймауты + 30 с). После commit он ставит задачу `paymock-deliver-webhook` на каждую строку; пачки повторяются, пока
   приходят полными, но не больше 10 за запуск.
3. Задача доставки читает доставку и событие, шлёт POST вне транзакции и записывает исход, только если доставка ещё
   ждёт той же попытки. Неудача HTTP — исход в строке, не исключение.

**Запрос.** `POST <PAYMOCK_MERCHANT_WEBHOOK_URL>`, тело — элемент ленты `GET /events` (`{id, type, seq, created_at,
data: {object}}`, та же сериализация). Заголовки:

| Заголовок | Значение |
|---|---|
| `Content-Type` | `application/json` |
| `Paymock-Event-Id` | id события — ключ дедупликации у получателя |
| `Paymock-Signature` | `t=<unix seconds>,v1=<hex HMAC-SHA256(secret, "<t>." + сырое тело)>`; метка — момент попытки, новая на каждой |
| `X-Correlation-Id` | id потока в логах; у доставки — id доставки, общий для всех её попыток |
| `User-Agent` | `payrecon/paymock` |

Проверка подписи у получателя — `kit.webhooks.verify(secret, body, header, now=…, tolerance_s=300)`: одна реализация
для отправителя (`paymock`) и получателя (`shop`, § «Пополнение и приём вебхука»). Отказы: `malformed` (нет `t`/`v1`, не число, не hex), `expired`
(`|now − t| > 300`, ровно 300 проходит), `mismatch` (несколько `v1` — достаточно одного совпавшего).

**Исход попытки.** 2xx — `delivered`. Иной код — `http_status` с кодом. Таймаут — `timeout`. Отказ или обрыв
соединения — `connection_error`. Редиректы не следуют. После неудачи доставка ждёт следующей попытки по расписанию;
после последней — `failed`. Статусы доставки: `scheduled` → `scheduled | delivered | failed`; `dropped` ставится
правилом сразу, без попыток; финальные не меняются.

**Правила сбоя** (`fault_rules`): `mode` — `deliver` (как обычно), `drop` (доставка `dropped`, попыток нет), `delay`
(первая попытка через `delay_s`, 1–3600 с); выбор события — `event_type` и/или `payment_id` (пустое поле совпадает с
любым); `remaining` — сколько раз применить (1–1000, `null` — бессрочно, 0 — исчерпано, остаётся в истории).
Применяется самое специфичное правило (платёж выше типа), при равенстве — старшее, затем меньший id; расходуется
только оно. Правило действует на события, записанные после него. Снятие — soft delete. Ручная доставка правила не
читает и не расходует.

**Панель** — под `/api/paymock/v1`, ключ магазина (как у остальных ручек магазина: 401 `api_key_missing` /
`api_key_invalid`):

| Ручка | Ответ |
|---|---|
| `POST /fault-rules` `{mode, delay_s?, remaining?, event_type?, payment_id?}` | 201 `{id, mode, delay_s, remaining, event_type, payment_id, created_at}`; `delay` без `delay_s` или `delay_s` у другого режима — 422 `fault_rule_invalid` (`extra.field = "delay_s"`); границы, неизвестный `mode`/`event_type`, лишнее поле — 422 `validation_failed`; чужой или неизвестный платёж — 404 `payment_not_found` |
| `GET /fault-rules?limit=&offset=` | `{items, total, limit, offset}`, новые сначала; удалённых нет, исчерпанные есть |
| `DELETE /fault-rules/{rule_id}` | 204; нет или уже удалено — 404 `fault_rule_not_found` (`extra.rule_id`) |
| `GET /webhook-deliveries?limit=&offset=&payment_id=` | `{items: [{id, event_id, event_type, payment_id, trigger, status, attempt, max_attempts, response_code, last_failure, fault, next_attempt_at, delivered_at, created_at, updated_at}], total, limit, offset}`, новые сначала; `payment_id` — доставки событий одного платежа |
| `POST /events/{event_id}/redeliver` | 202 доставка `trigger = manual`, `status = scheduled`, `attempt = 0`, `fault = null`; каждый вызов — ещё одна доставка; нет события — 404 `event_not_found` (`extra.event_id`) |

**Данные.** `fault_rules` (CHECK: `delay_s` задан ровно у `delay`, границы `delay_s` и `remaining`; FK на платёж;
soft delete) и `webhook_deliveries` (FK на событие и правило; CHECK: `next_attempt_at` задан ровно у `scheduled`,
`delivered_at` — ровно у `delivered`, у `dropped` нет попыток; частичный индекс `next_attempt_at WHERE status =
'scheduled'` — очередь диспетчера). Строки не удаляются.

**Настройки** (роль `worker`; расписание повторов читает и `api` — для `max_attempts` журнала):

| Переменная | По умолчанию | Смысл |
|---|---|---|
| `PAYMOCK_MERCHANT_WEBHOOK_URL` | — (dev: `http://shop-api:8000/api/shop/v1/webhooks/operator`) | куда слать |
| `PAYMOCK_MERCHANT_WEBHOOK_SECRET` | — (dev-значение в compose), не короче 16 символов | секрет подписи |
| `PAYMOCK_WEBHOOK_TIMEOUT_S` | 5 | таймаут ответа |
| `PAYMOCK_WEBHOOK_CONNECT_TIMEOUT_S` | 2 | таймаут соединения |
| `PAYMOCK_WEBHOOK_RETRY_DELAYS_S` | `[10,60,300,1800]` | паузы после попыток 1..n (JSON); попыток на одну больше |

Приёмник вебхука в `shop` — `POST /api/shop/v1/webhooks/operator` (§ «Пополнение и приём вебхука»); в dev compose `paymock-worker` шлёт туда по умолчанию. Если `shop-api` недоступен или отвечает не 2xx, доставка проходит все попытки и заканчивается `failed`; потерянное зачисление восстановит сверка.

### Допущения вебхуков

Числа и форма подписи не сверены с первоисточником (страниц Stripe и Standard Webhooks нет в белом списке источников):
- **5 попыток**: сразу, затем через 10 с, 1 мин, 5 мин, 30 мин (≈36 мин); без jitter — ради детерминизма мока;
- **таймаут 5 с, соединение 2 с**; успех — только 2xx, любой иной код — неудача без разбора 4xx;
- **подпись** по форме `Stripe-Signature`, окно допуска 300 с проверяет получатель;
- **доставка не позже ~1–2 с** после события (опрос раз в секунду, D-0024);
- **порядок доставок одного платежа не гарантирован, дубль возможен** (аренда истекла при живой отправке, повтор
  задачи после сбоя БД): получатель дедуплицирует по `Paymock-Event-Id`;
- **правило выбирается под блокировкой ленты**: она удерживается на выбор правила и вставку доставки, то есть дольше, чем на
  одну вставку события; нагрузочная проба ([acceptance.md](acceptance.md)) бьёт только по `shop`, этот участок ею не измеряется.

## Health

| Путь | Ответ |
|---|---|
| `GET /api/<svc>/health` | 200 `{"status":"ok"}`: процесс жив |
| `GET /api/<svc>/ready` | 200 `{"status":"ready","failed":[]}`, если доступен PostgreSQL; иначе 503 `{"status":"unavailable","failed":["postgres"]}` |

OpenAPI — `/api/<svc>/openapi.json`, Swagger UI — `/api/<svc>/docs`.

## Воркеры API и соединения PostgreSQL

Решение — D-0043. Роль `api` обоих сервисов запускает `HTTP_WORKERS` воркеров uvicorn (по умолчанию 1): родитель
проверяет окружение и связывает сокет, воркеры — отдельные процессы (`spawn`), каждый сам собирает приложение
фабрикой `<svc>.bootstrap.http:create_app_from_env`. Входящие соединения распределяет ядро; упавший воркер
супервизор uvicorn поднимает заново, SIGTERM передаёт воркерам.

Число воркеров подобрано замером (2026-12-22, хост 8 ядер, на нём же PostgreSQL, генератор и соседний стенд под
нагрузкой): `GET /account` с токеном, 60 соединений keep-alive — 1 / 2 / 4 / 6 воркеров дают 142 / 226 / 292 / 245
rps. Один воркер упирается в ядро, на шести хосту уже не хватает ядер. Отсюда `shop` — 4. `paymock` — 2: отдельно не
замерялся, ядра хоста он делит с `shop`.

У каждого воркера свои `HTTP_MAX_IN_FLIGHT` (100) и пул БД. Роль `api` с N воркерами принимает до N × 100 запросов
сразу; сверх этого — по-прежнему мгновенный 503 `overloaded` с `Retry-After`. Ключ demo-входа общий
(`DEMO_AUTH_SIGNING_SEED`), поэтому запросы одного покупателя могут попадать в разные воркеры.

**Бюджет соединений.** Каждый процесс с БД держит до `POSTGRES_POOL_SIZE + POSTGRES_MAX_OVERFLOW` = 10 + 10 = 20
соединений. Сумма по процессам должна уложиться в `max_connections` PostgreSQL:

```
Σ процессов × (pool_size + max_overflow) + разовые клиенты + superuser_reserved_connections ≤ max_connections
```

| Процесс compose | Процессов с БД | Соединений, не больше |
|---|---|---|
| `shop-api` | 4 воркера | 80 |
| `paymock-api` | 2 воркера | 40 |
| `paymock-api-short-ttl` (профиль `acceptance`) | 1 воркер | 20 |
| `shop-worker` | 1 | 20 |
| `paymock-worker` | 1 | 20 |
| `shop-scheduler`, `paymock-scheduler` | — (только NATS) | 0 |
| `acceptance` / `load` (профили) | по одному соединению | 1–2 |
| служебные PostgreSQL (`superuser_reserved_connections`) | — | 3 |
| **Итого** | | **≤ 185** |

PostgreSQL в compose запущен с `max_connections=200` (`POSTGRES_MAX_CONNECTIONS`; по умолчанию у PostgreSQL 100, его
бы не хватило). Пул на процесс не уменьшен: при всплеске запрос, которому не досталось соединения, ждёт его в пуле, и
меньший пул удлинил бы это ожидание. Больше воркеров или реплик worker — пересчитать сумму и поднять
`POSTGRES_MAX_CONNECTIONS` либо уменьшить `POSTGRES_POOL_SIZE` / `POSTGRES_MAX_OVERFLOW`.

**Очередь в пуле.** Воркер пропускает до `HTTP_MAX_IN_FLIGHT` = 100 запросов, а соединений у него до 20: остальные ждут
соединение в пуле. Ожидание ограничено `POSTGRES_POOL_TIMEOUT_S` = 5 с. Дальше запрос получает тот же 503
`overloaded` с `Retry-After: 1`, что и отказ на входе, — не 500 и не 504. Строка лога `database pool exhausted`
отличает эту ситуацию от отказа на входе. 5 с больше `lock_timeout` (2 с): соединение, занятое ожиданием блокировки,
ещё не повод отказать. И меньше `HTTP_READ_TIMEOUT_S` (10 с): чтение получает 503, а не 504. Шаг запроса,
закоммиченный до отказа, остаётся; запись повторяется под своим ключом идемпотентности. `HTTP_MAX_IN_FLIGHT` в
compose задаётся на каждый API (`SHOP_API_MAX_IN_FLIGHT`, `PAYMOCK_API_MAX_IN_FLIGHT`). Если опустить его до размера
пула (20), лишний запрос получит 503 сразу, без ожидания соединения. Но тогда меньше и запросов, которые ждут
оператора без соединения с БД.

## Порты dev-окружения

| Сервис compose | Порт на хосте | Переменная |
|---|---|---|
| `postgres` | 5432 | `PUBLISH_POSTGRES_PORT` |
| `nats` | 4222 (клиенты), 8222 (мониторинг) | `PUBLISH_NATS_PORT`, `PUBLISH_NATS_MONITOR_PORT` |
| `shop-api` | 8000 | `PUBLISH_SHOP_PORT` |
| `paymock-api` | 8001 | `PUBLISH_PAYMOCK_PORT` |
| `frontend` | 8080 | `PUBLISH_FRONTEND_PORT` |

Фоновые роли и `migrate-*` портов на хост не публикуют. Внутри сети compose каждый API слушает :8000, `frontend` — :8080.

## Запуск

```bash
docker compose up -d --build --wait   # postgres 18, nats, migrate-shop и migrate-paymock, shop-{api,worker,scheduler}, paymock-{api,worker,scheduler}, frontend
curl localhost:8000/api/shop/ready
curl localhost:8001/api/paymock/ready
curl -I localhost:8080/               # SPA; тот же API — localhost:8080/api/shop/ready и /api/paymock/ready
docker compose --profile acceptance down   # с профилем, иначе останется paymock-api-short-ttl приёмки; тома pgdata и natsdata остаются, -v удаляет данные
```

`.env` не нужен: у переменных есть значения по умолчанию прямо в `docker-compose.yml`, а `.env.example` перечисляет
настройки сервисов. На стенд compose влияют только переменные, которые `docker-compose.yml` пробрасывает в контейнеры;
остальные (например, интервалы сверки) берутся из умолчаний кода. Второй стенд рядом с первым — свой `COMPOSE_PROJECT_NAME`, `IMAGE_TAG` и свои
`PUBLISH_*_PORT`, включая `PUBLISH_FRONTEND_PORT` ([operations.md](operations.md) § «Остановка и сброс»).

## Проверки кода

Локально и в GitHub Actions (`.github/workflows/gates.yml`) выполняются одни и те же команды:

```bash
uv sync --frozen --all-packages
uv run ruff check --no-fix .
uv run ruff format --check .
uv run pyright -p pyproject.toml
uv run lint-imports
```

Acceptance против запущенного compose и порядок всех проверок — [testing.md](testing.md).
