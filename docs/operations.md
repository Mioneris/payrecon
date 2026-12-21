# Если сценарий сломался

Для инженера, у которого сценарий пошёл не так: вход → пополнение тестовой картой → баланс → оплата заказа → история;
либо потеря вебхука → сверка. Устройство — [architecture.md](architecture.md), сверка — [reconciliation.md](reconciliation.md).

Команды — из корня репозитория (там `docker-compose.yml`), значения — dev-умолчания compose; порты хоста — `8000` shop,
`8001` paymock, `8080` SPA, `8222` мониторинг NATS. Если стенд поднят со своими `PUBLISH_*_PORT` или другим `POSTGRES_USER` /
`POSTGRES_DB`, подставьте свои. Сценарий в интерфейсе — [frontend.md](frontend.md#демо-сценарии); те же шаги по HTTP API — ручки
[web/web-shop-top-ups.md](web/web-shop-top-ups.md) и § «Панели» ниже.

## Первые 5 минут

```bash
docker compose ps -a                         # migrate-* — Exited (0); остальные — Up / healthy
curl -s localhost:8000/api/shop/ready        # {"status":"ready","failed":[]}
curl -s localhost:8001/api/paymock/ready
curl -s localhost:8080/api/shop/ready        # то же через nginx frontend
curl -s localhost:8222/healthz               # NATS
```

- `GET /api/<svc>/health` — процесс жив (200 `{"status":"ok"}`); `GET /api/<svc>/ready` — ещё и PostgreSQL доступен, иначе 503
  `{"status":"unavailable","failed":["postgres"]}`. Оба пути не считаются в лимите одновременных запросов.
- `migrate-*` не `Exited (0)` — сервисы за ним не стартуют: `docker compose logs migrate-shop migrate-paymock`.
- `frontend` отвечает, а `/api/shop/ready` через него нет (502) — nginx не достаёт `shop-api`: `docker compose ps shop-api`.

**Фоновые роли** (`*-worker`, `*-scheduler`) не слушают HTTP. Проба compose — свежесть файла `/tmp/heartbeat`, который
обновляет event loop процесса каждые 10 с; старше 60 с — проба падает. Руками:

```bash
docker compose exec shop-worker python -m kit.heartbeat; echo "exit=$?"     # 0 — свежий, 1 — устарел или файла нет
docker compose exec paymock-scheduler stat -c '%y' /tmp/heartbeat
```

Проба проверяет только event loop: при недоступных NATS или PostgreSQL роль остаётся `healthy`. Что роль работает, видно по
логам: `docker compose logs --since 3m shop-scheduler` — раз в минуту `Sending task shop-reconcile-payments`,
`docker compose logs --since 3m shop-worker` — `reconciliation run ended`. Очереди задач — потоки `SHOP_TASKS` и `PAYMOCK_TASKS`:

```bash
curl -s "localhost:8222/jsz?streams=true" | grep -o '"name": *"[A-Z_]*"'
```

## Логи и корреляция

```bash
docker compose logs -f shop-api paymock-api            # поток; сервисов — сколько нужно
docker compose logs --since 10m paymock-worker shop-worker
```

Каждая строка — JSON в stdout: `ts`, `level`, `service`, `logger`, `message`, `request_id`, `correlation_id` и поля события
(`event_id`, `top_up_id`, `response_code`, …). HTTP-запрос — одна строка `http request` с `method`, `path`, `status`,
`duration_ms`.

- Каждый ответ API несёт `x-request-id` и `x-correlation-id`. Пришёл `x-correlation-id` в запросе — он продолжается;
  нет — берётся `request_id`. Вызов оператора из `shop` уходит с тем же `x-correlation-id`.
- У доставки вебхука `X-Correlation-Id` — id доставки (`paymock.webhook_deliveries.id`, он же `delivery_id` в логах
  `paymock-worker`): все её попытки и строка `http request` на `POST /webhooks/operator` у `shop-api` ищутся одним id.

```bash
curl -si -H "x-correlation-id: trace-1" localhost:8000/api/shop/v1/products | grep -i '^x-correlation-id'
docker compose logs shop-api paymock-api paymock-worker | grep trace-1
```

## Что говорит лог

| Сообщение (`message`) | Кто | Что значит | Куда смотреть |
|---|---|---|---|
| `operator webhook without a signature` | shop-api | на приёмник пришёл запрос без `Paymock-Signature`; ответ 400 `webhook_signature_invalid` | кто шлёт мимо `paymock-worker`; в `webhook_events` — `signature_ok = false` |
| `operator webhook signature refused` + `reason` | shop-api | `mismatch` — секреты не совпали (`OPERATOR_WEBHOOK_SECRET` у `shop-api`, `PAYMOCK_MERCHANT_WEBHOOK_SECRET` у `paymock-worker`); `expired` — часы расходятся больше чем на 300 с; `malformed` — заголовок испорчен | env обоих сервисов; `docker compose exec shop-api date` и то же у `paymock-worker` |
| `operator did not answer in time`, `operator is not reachable`, `operator cannot serve now` | shop-api, shop-worker | вызов оператора не удался: таймаут 5 с, нет соединения, 5xx/429. Клиент получает 503 `operator_unavailable`, сверка — `failed` | `docker compose ps paymock-api`; поле `url`; `OPERATOR_API_URL` |
| `operator refused the feed` + `response_code` | shop-worker, shop-api | оператор ответил 4xx на ленту, чаще 401 — `OPERATOR_API_KEY` не равен `PAYMOCK_MERCHANT_API_KEY`; сверка `failed` / `operator_rejected` | env обоих сервисов |
| `operator refused the payment of a top-up` | shop-api | 4xx на создание платежа; пополнение стало `failed` | поле `response_code`; ключ и URL оператора |
| `operator answered a payment the shop cannot read`, `operator answered a feed page the shop cannot read` | shop-api, shop-worker | ответ оператора не разбирается: образы сервисов разных версий | теги образов `shop` и `paymock` стенда |
| `operator report fits no top-up` (`found`) | shop-api, shop-worker | в отчёте оператора нет такого пополнения (`found: false`) или не совпали сумма, валюта; вебхук отвечает `rejected`, сверка — `unknown_payment` | `shop.top_ups` по `top_up_id` |
| `operator event names no top-up of the shop`, `operator event of an unknown type` | shop-api, shop-worker | `merchant_reference` платежа не id пополнения (платёж создан мимо магазина) или тип события неизвестен. Сверка перечитывает хвост ленты, поэтому строка повторяется каждый запуск — штатно | `merchant_reference` в полях строки |
| `operator report about a finished top-up` | shop-api, shop-worker | пополнение уже финальное: вебхук отвечает `late`, баланс не меняется | `shop.top_ups.status` |
| `repeated event skipped` | shop-api | тот же `event_id` вебхука пришёл повторно — `duplicate` | `shop.inbox` |
| `reconciliation run ended` (`status`, `fetched`, `recovered`) | shop-worker, shop-api | запуск сверки закончен | `shop.reconciliation_runs` |
| `reconciliation run broke off` | shop-worker, shop-api | исключение посреди запуска (traceback в строке); запуск закрыт `failed` / `event_failed` | traceback |
| `operator event not settled, the next run tries again` | shop-worker, shop-api | событие не рассчиталось (счёт занят, нет счёта); запуск `failed` / `event_failed`, курсор на месте | `exception` в строке |
| `operator feed is behind the cursor` (`total`, `cursor`) | shop-worker, shop-api | лента короче сохранённой позиции; запуск `failed` / `feed_behind_cursor` | «Сверка `failed`» ниже |
| `reconciliation run outlived its lease, abandoned` | shop-worker, shop-api | прошлый запуск завис дольше 300 с и объявлен `abandoned` | `shop.reconciliation_runs.status` |
| `webhook attempt timed out` | paymock-worker | `shop-api` не ответил за 5 с (`PAYMOCK_WEBHOOK_TIMEOUT_S`); у доставки `last_failure = timeout` | логи и `ready` у `shop-api` |
| `webhook attempt failed to connect` (`error`) | paymock-worker | нет соединения с приёмником; `last_failure = connection_error` | `PAYMOCK_MERCHANT_WEBHOOK_URL`; `docker compose ps shop-api` |
| `webhook attempt refused by the receiver` (`response_code`) | paymock-worker | приёмник ответил не 2xx; `last_failure = http_status`: 400 — подпись, 503 — приёмник не готов | логи `shop-api` по id доставки |
| `webhook attempt recorded` (`status`, `attempt`, `response_code`) | paymock-worker | итог попытки; `delivery_id` равен `correlation_id` | `paymock.webhook_deliveries` |
| `unhandled error` | любой API | 500; `request_id` — и в теле ответа, и в строке | traceback в строке |
| `read deadline passed, handler abandoned` | любой API | GET не начал отвечать вовремя — 504 `timeout` | нагрузка на хосте, `docker stats` |
| `database pool exhausted` | любой API | запрос ждал свободное соединение пула дольше `POSTGRES_POOL_TIMEOUT_S` (5 с) — 503 `overloaded` с `Retry-After: 1` | активность в `pg_stat_activity` (запрос в «Оплата заказа: 503 `busy`»); бюджет соединений — [architecture.md](architecture.md#воркеры-api-и-соединения-postgresql) |

## Симптомы

Запросы к БД только читают: `default_transaction_read_only=on` в `PGOPTIONS` не даст psql ничего записать. Пользователь и
база — `payrecon`; таблицы с именем схемы (`shop.`, `paymock.`).

### Пополнение висит в `created` или `pending`

1. Что с пополнением в магазине.

```bash
docker compose exec -e PGOPTIONS='-c default_transaction_read_only=on' postgres psql -U payrecon -d payrecon -c "
SELECT id, status, amount, operator_payment_id, credited_via, created_at
FROM shop.top_ups WHERE status IN ('created', 'pending') ORDER BY created_at DESC LIMIT 10;"
```

   `created` — оператор не успел создать платёж (клиент видел 503 `operator_unavailable`, в логе `shop-api` — строки
   `operator …`); тот же `POST /top-ups` с прежним `Idempotency-Key` безопасно повторяется, уборки `created` нет.
   `pending` — платёж у оператора есть, ждём его исхода.

2. Платёж и доставки вебхука у оператора — по последнему пополнению; для другого замените подзапрос на `'<id пополнения>'`.

```bash
docker compose exec -e PGOPTIONS='-c default_transaction_read_only=on' postgres psql -U payrecon -d payrecon -c "
SELECT p.id AS payment_id, p.status AS payment_status, p.expires_at, e.seq, e.type, d.id AS delivery_id,
       d.status, d.trigger, d.attempt, d.response_code, d.last_failure, d.fault, d.next_attempt_at
FROM paymock.payments p
LEFT JOIN paymock.events e ON e.payment_id = p.id
LEFT JOIN paymock.webhook_deliveries d ON d.event_id = e.id
WHERE p.merchant_reference = (SELECT id::text FROM shop.top_ups ORDER BY created_at DESC LIMIT 1)
ORDER BY e.seq, d.created_at;"
```

   - Событий (`seq`) нет, платёж `requires_payment` — карту не подтвердили; через 30 минут платёж станет `expired`.
   - Доставка `scheduled`, `next_attempt_at` впереди — ждёт повтора (паузы 10 с, 1, 5, 30 мин) или задержки правила `delay`.
   - `dropped`, `fault = drop` — вебхук съело правило сбоя; восстановит сверка или ручная повторная доставка.
   - `failed` — исчерпаны все 5 попыток, причина в `last_failure` и `response_code`.
   - `delivered` с `response_code = 200` — магазин ответил; дальше шаг 3.

3. Что магазин сделал с вебхуком.

```bash
docker compose exec -e PGOPTIONS='-c default_transaction_read_only=on' postgres psql -U payrecon -d payrecon -c "
SELECT received_at, event_id, payment_id, type, signature_ok, outcome
FROM shop.webhook_events ORDER BY received_at DESC LIMIT 20;"
```

   `applied` — зачислено; `duplicate` — повтор; `late` — пополнение уже было финальным; `rejected` — подпись неверна
   (`signature_ok = false`, остальные поля пусты) либо событие не про пополнение магазина.

4. Вебхука нет — сверка закроет пополнение не дольше чем за ~70 с (интервал 60 с и окно свежести 10 с). Последние запуски:

```bash
docker compose exec -e PGOPTIONS='-c default_transaction_read_only=on' postgres psql -U payrecon -d payrecon -c "
SELECT started_at, finished_at, trigger, status, failure, cursor_from, cursor_to, fetched, recovered
FROM shop.reconciliation_runs ORDER BY started_at DESC, id DESC LIMIT 10;"
```

   Запусков нет — `shop-scheduler` или `shop-worker` не работают (см. «Первые 5 минут»). Сверить сразу — «Панели».
   Вебхук пропадает у каждого нового платежа — проверьте забытые правила сбоя: `drop` съедает вебхуки, пока не исчерпан `remaining`.

```bash
docker compose exec -e PGOPTIONS='-c default_transaction_read_only=on' postgres psql -U payrecon -d payrecon -c "
SELECT id, mode, delay_s, remaining, event_type, payment_id, created_at
FROM paymock.fault_rules WHERE NOT is_deleted ORDER BY created_at DESC LIMIT 10;"
```

### Баланс не сходится

I1: баланс счёта равен сумме его проводок. Пустой результат — сходится; строки — расхождение: это дефект, а не штатное
состояние, сохраните вывод и логи.

```bash
docker compose exec -e PGOPTIONS='-c default_transaction_read_only=on' postgres psql -U payrecon -d payrecon -c "
SELECT a.id, a.balance, COALESCE(SUM(l.amount), 0) AS ledger_sum
FROM shop.accounts a LEFT JOIN shop.ledger_entries l ON l.account_id = a.id
GROUP BY a.id, a.balance HAVING a.balance <> COALESCE(SUM(l.amount), 0);"
```

Проводки конкретного покупателя (имя — из сида, например `Анна`), старые первыми:

```bash
docker compose exec -e PGOPTIONS='-c default_transaction_read_only=on' postgres psql -U payrecon -d payrecon -c "
SELECT l.id, l.kind, l.amount, l.balance_after, l.order_id, l.top_up_id, l.created_at
FROM shop.ledger_entries l JOIN shop.accounts a ON a.id = l.account_id JOIN shop.customers c ON c.id = a.customer_id
WHERE c.name = 'Анна' ORDER BY l.id;"
```

I2: одно пополнение — не больше одной проводки. Дубль невозможен: на `ledger_entries.top_up_id` стоит уникальное
ограничение `uq_ledger_entries_top_up_id` (на `order_id` — `uq_ledger_entries_order_id`). Оба на месте, дублей нет (второй результат пуст):

```bash
docker compose exec -e PGOPTIONS='-c default_transaction_read_only=on' postgres psql -U payrecon -d payrecon -c "
SELECT conname FROM pg_constraint WHERE conrelid = 'shop.ledger_entries'::regclass AND contype = 'u';" -c "
SELECT top_up_id, count(*) FROM shop.ledger_entries WHERE top_up_id IS NOT NULL GROUP BY top_up_id HAVING count(*) > 1;"
```

Баланс «не такой, как ждали», а расхождения с проводками нет, — обычно пополнение не зачислено (статус и `credited_via`
у `shop.top_ups`) или заказ не оплачен.

### Оплата заказа: 503 `busy`

Ответ `{code: "busy"}` с `Retry-After: 1`: оплата или зачисление ждали строку счёта (или заказа) дольше `lock_timeout` —
2 с, `POSTGRES_LOCK_TIMEOUT_MS` — либо PostgreSQL прервал взаимную блокировку. Ничего не записано; тот же запрос можно
повторить, оплата идемпотентна по заказу. Не путать с 503 `overloaded` (воркер на пределе одновременных запросов или
запрос не дождался соединения пула — тогда в логе `database pool exhausted`): различает поле `code`. Кто держит блокировку сейчас:

```bash
docker compose exec -e PGOPTIONS='-c default_transaction_read_only=on' postgres psql -U payrecon -d payrecon -c "
SELECT pid, state, wait_event_type, wait_event, now() - xact_start AS xact_age, left(query, 80) AS query
FROM pg_stat_activity WHERE datname = 'payrecon' AND state <> 'idle' AND pid <> pg_backend_pid() ORDER BY xact_start;"
```

Долгая транзакция `idle in transaction` или запрос с `wait_event_type = Lock` — виновник; пустой список — `busy` был коротким пиком.

### Сверка `failed`

Причина — поле `failure` запуска (запрос с запусками — шаг 4 выше); подробности — в логе `shop-worker` по времени запуска.

| `failure` | Причина | Что делать |
|---|---|---|
| `operator_unavailable` | `paymock-api` не ответил, 5xx/429 или нечитаемая страница ленты | `docker compose ps paymock-api`; следующий запуск перечитает тот же отрезок |
| `operator_rejected` | оператор ответил 4xx на ленту, чаще 401 | сверить `OPERATOR_API_KEY` у `shop-*` и `PAYMOCK_MERCHANT_API_KEY` у `paymock-api` |
| `feed_behind_cursor` | лента оператора короче позиции курсора | сравнить позицию и длину ленты (запрос ниже); обе схемы лежат в одном томе `pgdata`, расходятся они, только если одну пересоздали отдельно |
| `event_failed` | событие не рассчиталось (счёт занят, нет счёта) или исключение (`broke off`) | лог `shop-worker`; курсор не сдвинут, повтор безопасен (I2) |

Живой запуск (`running`) моложе 5 минут блокирует следующий: по расписанию тик пропускается, ручной получает 409
`reconciliation_in_progress`. Старше 5 минут — следующий запуск объявляет его `abandoned` и стартует сам. Позиция
курсора против ленты:

```bash
docker compose exec -e PGOPTIONS='-c default_transaction_read_only=on' postgres psql -U payrecon -d payrecon -c "
SELECT c.position, c.updated_at, (SELECT count(*) FROM paymock.events) AS feed_total FROM shop.reconciliation_cursor c;"
```

Что последний запуск сделал с каждым событием (`action`: `recovered`, `marked_failed`, `marked_expired`, `already_applied`, `unknown_payment`):

```bash
docker compose exec -e PGOPTIONS='-c default_transaction_read_only=on' postgres psql -U payrecon -d payrecon -c "
SELECT event_id, event_type, action, top_up_id, created_at FROM shop.reconciliation_items
WHERE run_id = (SELECT id FROM shop.reconciliation_runs ORDER BY started_at DESC, id DESC LIMIT 1) ORDER BY id;"
```

## Панели

В интерфейсе панели — `http://localhost:8080/panel/reconciliation` и `/panel/faults`: ключ ставит прокси nginx
`frontend` (D-0040), ответ `401 api_key_*` панели значит, что ключ у `frontend` не совпал с ключом API. Ниже — те же ручки
с хоста напрямую, ключ — в `Authorization: Bearer`. Значения ниже —
dev-умолчания compose, не секреты. Контракты — [web/web-shop-reconciliation-panel.md](web/web-shop-reconciliation-panel.md) и
[web/web-paymock-fault-panel.md](web/web-paymock-fault-panel.md).

| Панель | Ключ (env) | Dev-значение |
|---|---|---|
| Сверка `shop` | `SHOP_PANEL_KEY` у `shop-api` | `pk_payrecon_dev_panel_key` |
| Сбои `paymock` | `PAYMOCK_MERCHANT_API_KEY` — ключ магазина | `sk_test_payrecon_dev` |

Сверка (`shop-api`): запуск синхронный, ответ 201 с итогом `succeeded` или `failed`; идёт другой запуск — 409.
`<run_id>` берётся из ответа или списка.

```bash
curl -s -X POST -H "Authorization: Bearer pk_payrecon_dev_panel_key" localhost:8000/api/shop/v1/reconciliation/runs
curl -s -H "Authorization: Bearer pk_payrecon_dev_panel_key" "localhost:8000/api/shop/v1/reconciliation/runs?limit=5"
curl -s -H "Authorization: Bearer pk_payrecon_dev_panel_key" "localhost:8000/api/shop/v1/reconciliation/runs/<run_id>/items"
```

Сбои доставки (`paymock-api`): правило действует только на события, записанные после него; ручная доставка правил не читает.
`<rule_id>` и `<event_id>` — из ответов создания правила и журнала доставок.

```bash
curl -s -X POST -H "Authorization: Bearer sk_test_payrecon_dev" -H "Content-Type: application/json" \
  -d '{"mode":"drop","event_type":"payment.succeeded","remaining":1}' localhost:8001/api/paymock/v1/fault-rules
curl -s -H "Authorization: Bearer sk_test_payrecon_dev" "localhost:8001/api/paymock/v1/fault-rules"
curl -s -X DELETE -H "Authorization: Bearer sk_test_payrecon_dev" localhost:8001/api/paymock/v1/fault-rules/<rule_id>
curl -s -H "Authorization: Bearer sk_test_payrecon_dev" "localhost:8001/api/paymock/v1/webhook-deliveries?limit=5"
curl -s -X POST -H "Authorization: Bearer sk_test_payrecon_dev" localhost:8001/api/paymock/v1/events/<event_id>/redeliver
```

401 `api_key_missing` / `api_key_invalid` — нет заголовка или ключ не тот. Устройство — [reconciliation.md](reconciliation.md) и
[architecture.md](architecture.md) § «Вебхуки оператора».

## Остановка и сброс

```bash
docker compose --profile acceptance down      # контейнеры и сеть; тома pgdata и natsdata остаются
docker compose --profile acceptance down -v   # то же и тома: данные обеих схем и очереди задач удаляются
docker compose up -d --build --wait
docker compose restart shop-api
```

- `--profile acceptance` нужен и при остановке: без него `docker compose down` не трогает `paymock-api-short-ttl`, который
  поднимает приёмка, и сеть стенда остаётся занятой. Если приёмку не запускали, флаг ничего не меняет.
- `restart shop-api` токены покупателей не обесценивает: ключ подписи общий для всех воркеров и задан окружением
  (`DEMO_AUTH_SIGNING_SEED`, D-0043). Прежние токены отвечают 401 `token_invalid` только после смены этого ключа —
  клиент входит заново.
- После `down -v` следующий `up` заново создаёт схемы и сид миграциями.
- Второй стенд рядом: свой проект, тег образов и порты. Положите в `.env` рядом с `docker-compose.yml` (compose читает его сам;
  дальше все команды этого документа — на ваши порты):

```dotenv
COMPOSE_PROJECT_NAME=payrecon-b
IMAGE_TAG=b
PUBLISH_POSTGRES_PORT=25432
PUBLISH_NATS_PORT=24222
PUBLISH_NATS_MONITOR_PORT=28222
PUBLISH_SHOP_PORT=28000
PUBLISH_PAYMOCK_PORT=28001
PUBLISH_FRONTEND_PORT=28080
```

Тома получают префикс проекта, данные стендов не пересекаются; без своего `IMAGE_TAG` сборка второго стенда перетегирует
образы первого. Без `PUBLISH_FRONTEND_PORT` второй `frontend` пытается занять порт 8080 первого стенда и не стартует. Подробнее —
[acceptance.md](acceptance.md) § «Параллельный стенд».
