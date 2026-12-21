# Acceptance и нагрузка — чёрный ящик в Docker

`tests/acceptance` проверяет систему снаружи: HTTP к запущенному compose, тесты — в своём контейнере. На хосте нужен
только Docker.

## Запуск

```bash
docker compose up -d --build --wait                               # postgres, nats, миграции, оба API
docker compose --profile acceptance run --rm --build acceptance   # сценарии; код возврата — итог
docker compose --profile load run --rm --build load               # пробная нагрузка shop; код возврата — вердикт
docker compose down                                               # -v — заодно стереть данные стенда
```

- `--build` нужен после правки `tests/acceptance/requirements.txt` или `Dockerfile`. Тесты монтируются томом, их
  свежесть от сборки не зависит.
- В профиле `acceptance` вместе с набором поднимается `paymock-api-short-ttl`: второй API оператора с той же БД и
  сроком оплаты 2 с, без порта наружу. Через него идёт только сценарий истечения.
- Отчёт — `pytest -v`: имя теста — сценарий, провалы в сводке в конце.

## Параллельный стенд

Порты и теги образов в `docker-compose.yml` заданы через переменные со значениями по умолчанию. Без переменных стенд
прежний: проект `payrecon`, порты 5432 / 4222 / 8222 / 8000 / 8001, образы `payrecon-*:dev`. Второй стенд рядом —
свой проект, свой тег и свои порты, например в `.env` рядом с `docker-compose.yml`:

```dotenv
COMPOSE_PROJECT_NAME=payrecon-lane-c
IMAGE_TAG=lane-c
PUBLISH_POSTGRES_PORT=25432
PUBLISH_NATS_PORT=24222
PUBLISH_NATS_MONITOR_PORT=28222
PUBLISH_SHOP_PORT=28000
PUBLISH_PAYMOCK_PORT=28001
```

Тома (`pgdata`, `natsdata`) получают префикс проекта, так что данные стендов не пересекаются. Без своего `IMAGE_TAG`
второй стенд при `--build` перетегирует образы первого.

## Данные прогона

- Каждый тест заводит своих покупателей: SQL `tests/acceptance/sql/customers.sql` через psycopg, затем
  `POST /demo/login`. Покупатель — пара `customers` + `accounts` с балансом `0.00` и без проводок (I1 держится).
  Имена — `acc-<run>-NNN #1`, у нагрузки — `load-<run> #N`.
- Ключи `Idempotency-Key` и `merchant_reference` у платежей — `uuid4` в каждом тесте.
- Данные прогонов не удаляются. `total` списка `GET /demo/customers` растёт с каждым прогоном; сидовые
  demo-покупатели остаются первыми (сортировка по `id`, у прогонов `uuidv7` новее). Тесты на `total` общих списков
  не опираются.
- Реквизиты БД контейнер набора получает из compose — те же `POSTGRES_*`, что у сервисов. БД нужна только для
  arrange; проверки — только HTTP.

## Сценарии

| Сценарий | Тест | Что доказывает | R / I |
|---|---|---|---|
| S1 без токена — 401 | `test_shop_auth.py` | `GET /orders`, `POST /orders`, `GET /account` без заголовка — 401 `token_missing` и `WWW-Authenticate: Bearer`; мусорный Bearer — `token_invalid`; `POST /payments` оператора без ключа магазина — 401 `api_key_missing`. Запросы в остальном валидны: 422 приходит раньше 401 | граница доступа к R5, R6 |
| S2 чужой заказ — 404 | `test_foreign_order_is_404_like_a_missing_one` | GET и pay чужого заказа — 404 `order_not_found`, как и несуществующего; заказ владельца остаётся `unpaid` | R5 |
| S3 сумма с сервера | `test_order_amount_comes_from_the_catalog` | `amount` заказа равен `price` товара из каталога (`HEADPHONES-80` = `"80.00"`); `amount` в теле — 422 `validation_failed` | R5 |
| S4 оплата при нулевом балансе | `test_pay_with_zero_balance_is_insufficient_funds_and_writes_nothing` | 422 `insufficient_funds`; заказ `unpaid`, баланс `0.00`, лента проводок пуста | R5, I3 |
| S5 платёж оператора и тестовая карта | `test_payment_confirmed_with_test_card_succeeds`, `test_payment_with_declined_card_fails`, `test_payment_create_is_idempotent` | create — 201 `requires_payment` с `client_secret`; `4242…` — `succeeded`, `card_last4 "4242"`; `4000…0002` — `failed`/`card_declined`; повтор create с тем же ключом — тот же `id` и `Idempotent-Replayed: true` | R1 (сторона оператора) |
| S6 финальный или истёкший — 409 | `test_confirm_of_final_payment_is_409`, `test_confirm_of_expired_payment_is_409` | повторный confirm — 409 `payment_status_conflict`, `extra.status "succeeded"`; confirm после срока — 409 `payment_expired`, а после фоновой сверки истечения у оператора (подфаза 3.2) — `payment_status_conflict` с `extra.status "expired"` | R1 (сторона оператора) |

Пополнение, гонка R7, сверка и вебхуки (R2–R4, I2, I4) — в 6.2.

## Как убедиться, что тест ловит

Поменяйте в тесте ожидание на заведомо неверное и прогоните только его, затем верните файл:

```bash
sed -i 's/assert product\["price"\] == "80.00"/assert product["price"] == "79.99"/' tests/acceptance/test_shop_orders.py
docker compose --profile acceptance run --rm acceptance pytest --tb=line -k test_order_amount
# /acceptance/test_shop_orders.py:51: AssertionError: assert '80.00' == '79.99'   — 1 failed
git checkout -- tests/acceptance/test_shop_orders.py
```

Так проверен каждый сценарий S1–S6: 401→403, 404→200, `"80.00"`→`"79.99"`, `insufficient_funds`→`busy`,
`succeeded`→`failed`, 409→200 — все шесть красные.

## Нагрузка

`python -m load` в том же образе: заводит покупателей нагрузки тем же SQL, логинит их и запускает виртуальных
пользователей (asyncio + `httpx.AsyncClient`, лимит соединений = `--concurrency`). Каждый в цикле до конца окна:
`GET /products` → `POST /orders` → `GET /orders/{id}` → `GET /orders`.

| Параметр | По умолчанию | Смысл |
|---|---|---|
| `--customers` | 50 | покупателей прогона; пользователь `i` берёт покупателя `i % customers` |
| `--concurrency` | 50 | одновременных пользователей; ниже `max_in_flight` = 100 процесса API |
| `--duration` | 30 | секунд измерения |
| `--warmup` | 0 | секунд прогрева до измерения, их запросы в отчёт не входят |
| `--p95-ms` | 500 | бюджет: общий p95 ответов с ожидаемым статусом |
| `--max-503-share` | 0.01 | бюджет: доля 503 среди всех запросов |

```bash
docker compose --profile load run --rm load --concurrency 10 --duration 20
```

Отчёт: по каждой ручке — число запросов, rps, p50/p95/p99 в мс, `unexpected`, 503 по коду (`busy` — истекло ожидание
блокировки, `overloaded` — процесс на пределе `max_in_flight`). Перцентили — по ответам с ожидаемым статусом: быстрый
отказ 503 занижал бы их, поэтому 503 считаются отдельно.

Вердикт и код выхода (1 — FAIL):
- всегда: неожиданный статус, транспортная ошибка или 5xx, кроме 503, — провал;
- бюджет флагами: доля 503 больше `--max-503-share` или p95 больше `--p95-ms` — провал.

Пробный прогон 2026-12-21 — хост 8 ядер, load average 8–10 от соседних стендов, один процесс uvicorn у `shop-api`:

```
customers 50, concurrency 50, duration 30 s, warmup 0 s
endpoint             count      rps   p50 ms   p95 ms   p99 ms  unexpected   busy  overloaded
GET /orders            529     17.1    453.1   2039.1   2694.1           0      0           0
GET /orders/{id}       529     17.1    607.1   1996.6   2656.6           0      0           0
GET /products          529     17.1    486.9   2178.8   3354.3           0      0           0
POST /orders           529     17.1    397.0   2149.6   2964.1           0      0           0
TOTAL                 2116     68.5    489.7   2055.5   3021.1           0      0           0
verdict: FAIL
  - p95 2055.5 ms > 500 ms
```

| concurrency | rps | p95, мс | вердикт |
|---|---|---|---|
| 10 | 88.6 | 205.6 | PASS |
| 25 | 76.5 | 566.5 | FAIL (бюджет p95) |
| 50 | 68.5 | 2055.5 | FAIL (бюджет p95) |

Ни одного неожиданного ответа, 5xx или 503: сервис не теряет запросы и не отказывает, а ставит их в очередь. Потолок
этого хоста — около 70–90 rps на процесс; дальше растёт только ожидание. Бюджет p95 при 50 пользователях упирается в
железо и соседние нагрузки, а не в код: на свободной машине числа будут другими — перезапустите прогон и сравните.
