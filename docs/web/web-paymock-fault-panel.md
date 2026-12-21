# API: панель сбоев оператора paymock — правила сбоя вебхуков и журнал доставок

**Ручки:** `POST /api/paymock/v1/fault-rules` — создать правило сбоя · `GET /api/paymock/v1/fault-rules` — список правил · `DELETE /api/paymock/v1/fault-rules/{rule_id}` — снять правило · `GET /api/paymock/v1/webhook-deliveries` — журнал доставок · `POST /api/paymock/v1/events/{event_id}/redeliver` — ручная повторная доставка · **Кто:** SPA, панель сбоев (`web`) · **Auth:** `Authorization: Bearer <PAYMOCK_MERCHANT_API_KEY>`, ключ магазина; из SPA заголовок подставляет прокси, в бандл ключ не попадает
**Swagger:** `/api/paymock/docs` (`/api/paymock/openapi.json`) · **Связано:** `docs/architecture.md` § «Вебхуки оператора»

## Флоу
1. Фронт заводит правило `POST /fault-rules`: какой сбой, на какие события (`event_type` и/или `payment_id`), на сколько раз (`remaining`). `payment_id` берётся из ленты событий или платежей магазина.
2. Правило действует только на события, записанные **после** его создания; уже созданные доставки оно не меняет.
3. Панель показывает правила `GET /fault-rules` и снимает ненужные `DELETE /fault-rules/{rule_id}`.
4. Исход видно в журнале `GET /webhook-deliveries` (все доставки или одного платежа через `payment_id`). Пока доставка `scheduled`, журнал перечитывают опросом: сервер сам ничего не присылает.
5. Событие, доставка которого не удалась или была `dropped`, отправляют заново `POST /events/{event_id}/redeliver`; `event_id` берётся из `event_id` строки журнала.

## Контракт

Формат дат — ISO 8601, время UTC. Ключи в ответах — как в примерах; ни одно поле не пропускается, отсутствие значения — `null`.

### POST /fault-rules

Body (лишнее поле — отказ):

| Поле | Тип | Обязательное | Описание |
|---|---|---|---|
| `mode` | enum `deliver` \| `drop` \| `delay` | да | `deliver` — как обычно; `drop` — доставка сразу `dropped`, попыток нет; `delay` — первая попытка через `delay_s` |
| `delay_s` | integer 1..3600 \| null | у `delay` — да; у `deliver`, `drop` — только `null` или не передавать | Задержка первой попытки, секунды |
| `remaining` | integer 1..1000 \| null | нет | Сколько раз применить; `null` или не передано — бессрочно |
| `event_type` | enum `payment.succeeded` \| `payment.failed` \| `payment.expired` \| null | нет | Тип события; пусто — любой |
| `payment_id` | uuid \| null | нет | Платёж магазина; пусто — любой. Чужой или неизвестный — 404 |

Правило с `payment_id` приоритетнее правила только с `event_type`; при равной специфичности — более старое. Применяется одно правило на событие, расходуется только оно.

**Request:**
```json
{
  "mode": "delay",
  "delay_s": 30,
  "remaining": 3,
  "event_type": "payment.succeeded",
  "payment_id": null
}
```
**Response `201`:**
```json
{
  "id": "0c1f6c2e-8d51-4b0e-9a57-3f2f6f1b7a10",
  "mode": "delay",
  "delay_s": 30,
  "remaining": 3,
  "event_type": "payment.succeeded",
  "payment_id": null,
  "created_at": "2026-12-21T10:15:00.123456Z"
}
```

### GET /fault-rules

Query: `limit` integer 1..100 (по умолчанию 20), `offset` integer 0..2147483647 (по умолчанию 0). Живые правила, новые сначала; снятых нет, исчерпанные есть: `remaining: 0` (больше не применяется, остаётся в истории). `remaining: null` — бессрочное.

**Response `200`:**
```json
{
  "items": [
    {
      "id": "0c1f6c2e-8d51-4b0e-9a57-3f2f6f1b7a10",
      "mode": "drop",
      "delay_s": null,
      "remaining": 0,
      "event_type": null,
      "payment_id": "5b9d3a64-7e0c-4c1b-8f6d-2a4e9c0b1d33",
      "created_at": "2026-12-21T10:15:00.123456Z"
    }
  ],
  "total": 1,
  "limit": 20,
  "offset": 0
}
```
`offset >= total` — не ошибка: `200`, `items: []`. Последняя страница — `offset + limit >= total`, считает клиент.

### DELETE /fault-rules/{rule_id}

Path: `rule_id` — uuid. Правило перестаёт применяться сразу и пропадает из списка. **Response `204`**, тела нет. Повторное снятие — 404.

### GET /webhook-deliveries

| Query | Тип | Обязательное | Описание |
|---|---|---|---|
| `limit` | integer 1..100 | нет, 20 | Размер страницы |
| `offset` | integer 0..2147483647 | нет, 0 | Смещение |
| `payment_id` | uuid | нет | Только доставки событий этого платежа; неизвестный платёж — не ошибка, `total: 0` |

Новые сначала. Поля элемента:

| Поле | Тип | Описание |
|---|---|---|
| `id` | uuid | Доставка |
| `event_id` | uuid | Событие; его же передают в `redeliver` |
| `event_type` | enum | `payment.succeeded` \| `payment.failed` \| `payment.expired` |
| `payment_id` | uuid | Платёж события |
| `trigger` | enum `auto` \| `manual` | `auto` — штатная доставка события, `manual` — из `redeliver` |
| `status` | enum `scheduled` \| `delivered` \| `failed` \| `dropped` | `scheduled` — ждёт попытки; `delivered` — получатель ответил 2xx; `failed` — попытки кончились; `dropped` — снята правилом `drop`, попыток не было. `delivered`, `failed`, `dropped` — финальные |
| `attempt` | integer | Сделано попыток |
| `max_attempts` | integer | Всего попыток по расписанию повторов (по умолчанию 5), одинаково у всех строк |
| `response_code` | integer \| null | HTTP-код последней попытки; `null`, если попыток не было или она кончилась без ответа (`timeout`, `connection_error`) |
| `last_failure` | enum `timeout` \| `connection_error` \| `http_status` \| null | Чем кончилась последняя попытка, если неудачей; у `delivered` — `null` |
| `fault` | enum `deliver` \| `drop` \| `delay` \| null | Режим правила, применённого к доставке; `null` — правила не было (всегда `null` у `manual`) |
| `next_attempt_at` | datetime \| null | Время следующей попытки; задано только у `scheduled` |
| `delivered_at` | datetime \| null | Задано только у `delivered` |
| `created_at`, `updated_at` | datetime | |

**Response `200`:**
```json
{
  "items": [
    {
      "id": "7a3e1d52-93c4-4f0a-b1d8-6c5a2e9f4b01",
      "event_id": "e4a9b7c0-1d2f-4a63-8b5e-0f7c3d9a2e11",
      "event_type": "payment.succeeded",
      "payment_id": "5b9d3a64-7e0c-4c1b-8f6d-2a4e9c0b1d33",
      "trigger": "auto",
      "status": "scheduled",
      "attempt": 2,
      "max_attempts": 5,
      "response_code": 503,
      "last_failure": "http_status",
      "fault": null,
      "next_attempt_at": "2026-12-21T10:17:10.500000Z",
      "delivered_at": null,
      "created_at": "2026-12-21T10:15:00.123456Z",
      "updated_at": "2026-12-21T10:16:10.500000Z"
    }
  ],
  "total": 1,
  "limit": 20,
  "offset": 0
}
```

### POST /events/{event_id}/redeliver

Path: `event_id` — uuid события; тела запроса нет. Создаёт ещё одну доставку события мимо правил сбоя (не читает и не расходует их): к отправке сразу, с обычными повторами. Каждый вызов добавляет одну доставку, дубль возможен намеренно. Ответ — созданная доставка (форма как элемент журнала), сама отправка идёт позже.

**Response `202`:**
```json
{
  "id": "b2d4f6a8-0c1e-4e3a-9b7d-5f8a1c3e6d90",
  "event_id": "e4a9b7c0-1d2f-4a63-8b5e-0f7c3d9a2e11",
  "event_type": "payment.succeeded",
  "payment_id": "5b9d3a64-7e0c-4c1b-8f6d-2a4e9c0b1d33",
  "trigger": "manual",
  "status": "scheduled",
  "attempt": 0,
  "max_attempts": 5,
  "response_code": null,
  "last_failure": null,
  "fault": null,
  "next_attempt_at": "2026-12-21T10:20:00.000000Z",
  "delivered_at": null,
  "created_at": "2026-12-21T10:20:00.000000Z",
  "updated_at": "2026-12-21T10:20:00.000000Z"
}
```

## Ошибки

Тело любой ошибки — `{"code": "...", "message": "...", "extra": {...}}`; ветвиться по `code`, `message` — текст для человека.

| Условие | HTTP | `code` |
|---|---|---|
| Нет заголовка `Authorization` (все ручки) | 401 | `api_key_missing` |
| Ключ неверный или схема не `Bearer` (все ручки); ответ с `WWW-Authenticate: Bearer` | 401 | `api_key_invalid` |
| `delay` без `delay_s`, либо `delay_s` у `deliver`/`drop`; `extra.field = "delay_s"` (POST /fault-rules) | 422 | `fault_rule_invalid` |
| `delay_s` вне 1..3600, `remaining` вне 1..1000, неизвестный `mode`/`event_type`, нет `mode`, лишнее поле, не uuid в теле, пути или query, `limit`/`offset` вне границ, невалидный JSON; `extra.errors` — список `{loc, msg, type}` | 422 | `validation_failed` |
| `payment_id` не существует или чужой; `extra.payment_id` (POST /fault-rules) | 404 | `payment_not_found` |
| Правила нет или оно уже снято; `extra.rule_id` (DELETE) | 404 | `fault_rule_not_found` |
| События нет; `extra.event_id` (redeliver) | 404 | `event_not_found` |

Если запрос одновременно нарушает правило режима и ссылается на несуществующий платёж, вернётся 422 `fault_rule_invalid`, не 404.

## Ограничения
- Пагинация только `limit`/`offset`, ответ `{items, total, limit, offset}`; `limit` и `offset` в ответе — эхо запроса. Курсоров нет. Порядок: новые сначала, при равенстве — по `id` по убыванию.
- Правила не редактируются: изменить правило — снять и создать заново. Метода `GET` одного правила нет.
- Правило не влияет на уже записанные события и на ручную доставку.
- Журнал не фильтруется по статусу, типу и датам, только по `payment_id`; фильтр по `event_id` отсутствует.
- `next_attempt_at` у `scheduled` — ближайшая попытка. Пока попытка в работе, значение временно сдвинуто вперёд (аренда: таймауты + 30 с), и после исхода обновляется; точным временем повтора его считать нельзя.
- Отправка вебхука идёт фоном: после `redeliver` или события доставка отражается в журнале с задержкой порядка секунд. Порядок доставок одного платежа не гарантирован.
- Ручки не создают и не меняют платежи, события и ключ магазина; существующие ручки paymock не менялись.
