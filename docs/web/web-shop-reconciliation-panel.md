# API: панель сверки магазина с лентой событий платёжного оператора

**Ручки:** `POST /api/shop/v1/reconciliation/runs` — «сверить сейчас» · `GET /api/shop/v1/reconciliation/runs` — список запусков · `GET /api/shop/v1/reconciliation/runs/{run_id}` — один запуск · `GET /api/shop/v1/reconciliation/runs/{run_id}/items` — операции запуска · **Кто:** оператор магазина, SPA панели (`web`, подфаза 5.3) · **Auth:** отличается от прочих ручек shop — ключ панели, см. ниже
**Swagger:** `/api/shop/docs` (shop), тег `reconciliation` · **Связано:** `docs/reconciliation.md`, `docs/web/web-shop-top-ups.md` (`credited_via = reconciliation`), `docs/web/web-shop-lists-offset-pagination.md`

## Auth
`Authorization: Bearer <SHOP_PANEL_KEY>` — один общий ключ панели, а не JWT покупателя. Токен покупателя здесь — просто неверный ключ.
- Без заголовка — 401 `api_key_missing`; неверный ключ, схема не `Bearer`, пустой ключ, токен покупателя — 401 `api_key_invalid`. Оба ответа с `WWW-Authenticate: Bearer`.
- **Ограничение:** ключ — серверный секрет. Его подставляет прокси или серверная часть панели; в браузерный бандл SPA, `localStorage`, URL и исходники ключ не попадает. Браузер ходит на прокси без ключа или с собственной сессией панели — это решение стороны панели, shop его не определяет.

## Флоу
1. Экран «Сверка»: `GET /reconciliation/runs?limit=20` — история запусков, новые первыми.
2. Кнопка «Сверить сейчас»: `POST /reconciliation/runs` без тела. Запрос **синхронный** и может идти секунды (оператор читается до 10 страниц ленты по 100 событий): показать ожидание, заблокировать повторное нажатие, таймаут клиента — с запасом на десятки секунд. Ответ — итог запуска: `succeeded` или `failed`.
3. `409 reconciliation_in_progress` — сверка уже идёт (чужой ручной запуск или по расписанию): показать «идёт сверка» и обновлять `GET /reconciliation/runs/{extra.run_id}`, пока `status` не станет конечным.
4. Детали запуска: `GET /reconciliation/runs/{run_id}/items`; «что восстановлено» — `?action=recovered`.
5. Восстановленное пополнение у покупателя виден как `credited_via: "reconciliation"` (`docs/web/web-shop-top-ups.md`).

## Контракт

### POST /reconciliation/runs
Тела и query нет. Запускает ручной запуск (`trigger: "manual"`): лента читается до конца, события моложе окна свежести тоже берутся.

**Response `201` (`ReconciliationRunOut`, запуск успешен):**
```json
{
  "id": "0192f4a0-7c3e-7a10-8b2d-5e6f7a8b9c0d",
  "trigger": "manual",
  "status": "succeeded",
  "failure": null,
  "cursor_from": 140,
  "cursor_to": 163,
  "fetched": 123,
  "recovered": 2,
  "started_at": "2026-12-01T10:15:00Z",
  "finished_at": "2026-12-01T10:15:03Z"
}
```
`failed` — тоже `201`: запуск записан, ошибки HTTP нет. Различать по `status`:
```json
{
  "id": "0192f4a1-0000-7a10-8b2d-5e6f7a8b9c0d",
  "trigger": "manual",
  "status": "failed",
  "failure": "operator_unavailable",
  "cursor_from": 163,
  "cursor_to": null,
  "fetched": 0,
  "recovered": 0,
  "started_at": "2026-12-01T10:20:00Z",
  "finished_at": "2026-12-01T10:20:05Z"
}
```

| Поле | Тип | Описание |
|---|---|---|
| `id` | uuid | запуск |
| `trigger` | `schedule` \| `manual` | кто запустил |
| `status` | enum | `running` — идёт; `succeeded` — прочитан и обработан; `failed` — сорвался; `abandoned` — запуск пережил аренду (5 мин) без завершения, его закрыл следующий старт. `running` и `abandoned` приходят из `GET`, не из `POST` |
| `failure` | enum \| null | причина, **только у `failed`**, иначе `null`: `operator_unavailable` — оператор не ответил; `operator_rejected` — оператор отказал; `feed_behind_cursor` — лента короче сохранённой позиции; `event_failed` — событие не рассчиталось (например, счёт занят) |
| `cursor_from` | integer | позиция в ленте оператора, с которой начат запуск |
| `cursor_to` | integer \| null | позиция после последнего обработанного события; **только у `succeeded`**, иначе `null`. Только растёт между успешными запусками |
| `fetched` | integer | сколько событий прочитано (с перекрытием позади `cursor_from`, поэтому может превышать `cursor_to − cursor_from`) |
| `recovered` | integer | у скольких событий запуск сам зачислил деньги |
| `started_at` | string (дата-время) | момент старта |
| `finished_at` | string (дата-время) \| null | момент конца; `null` у `running` |

После `failed` позиция не двигается: следующий запуск прочитает тот же отрезок, повтор безопасен. За один запуск читается не более 10 страниц; при `succeeded` в большой ленте хвост остаётся следующему запуску — нажать ещё раз.

### GET /reconciliation/runs
Query: `limit` — integer 1..100, по умолчанию 20; `offset` — integer 0..2147483647, по умолчанию 0. Порядок фиксирован: `started_at` по убыванию, при равенстве `id` по убыванию.

**Response `200` (`ReconciliationRunPageOut`):**
```json
{
  "items": [
    {
      "id": "0192f4a1-0000-7a10-8b2d-5e6f7a8b9c0d",
      "trigger": "manual",
      "status": "failed",
      "failure": "operator_unavailable",
      "cursor_from": 163,
      "cursor_to": null,
      "fetched": 0,
      "recovered": 0,
      "started_at": "2026-12-01T10:20:00Z",
      "finished_at": "2026-12-01T10:20:05Z"
    }
  ],
  "total": 12,
  "limit": 20,
  "offset": 0
}
```
`offset >= total` — `200` и `items: []`. В списке встречаются все четыре статуса, включая `running` и `abandoned`.

### GET /reconciliation/runs/{run_id}
Path: `run_id` — UUID. **Response `200`:** `ReconciliationRunOut`, поля те же, что у `POST`. Нет такого запуска — 404 `reconciliation_run_not_found`.

### GET /reconciliation/runs/{run_id}/items
Path: `run_id` — UUID. Query: `limit`, `offset` — как выше; `action` — необязательный фильтр, одно значение enum (без фильтра — все). Порядок — по `id` по возрастанию, то есть в порядке записи.

| Поле | Тип | Описание |
|---|---|---|
| `id` | uuid | операция |
| `run_id` | uuid | запуск |
| `event_id` | uuid | событие ленты оператора |
| `event_type` | string | тип события оператора, например `payment.succeeded` |
| `operator_payment_id` | uuid | платёж у оператора |
| `top_up_id` | uuid \| null | пополнение магазина; `null` только при `unknown_payment` |
| `amount` | string | сумма события оператора, `"25.50"` |
| `action` | enum | что запуск сделал: `recovered` — зачислил пропущенное (пополнение `succeeded`, баланс вырос); `marked_failed` — пополнение стало `failed`; `marked_expired` — стало `expired`; `already_applied` — уже было применено вебхуком, ничего не изменено; `unknown_payment` — событие не относится к пополнениям магазина (чужой платёж, неверная сумма или валюта, неизвестный тип), ничего не изменено |
| `created_at` | string (дата-время) | момент записи операции |

**Response `200` (`ReconciliationItemPageOut`), `?action=recovered&limit=20`:**
```json
{
  "items": [
    {
      "id": "0192f4a0-9a10-7c33-9d4e-1a2b3c4d5e6f",
      "run_id": "0192f4a0-7c3e-7a10-8b2d-5e6f7a8b9c0d",
      "event_id": "0192f49f-1111-7a10-8b2d-5e6f7a8b9c0d",
      "event_type": "payment.succeeded",
      "operator_payment_id": "0192f49e-2222-7b20-9c3e-6f7a8b9c0d1e",
      "top_up_id": "0192f49e-3333-7a10-8b2d-5e6f7a8b9c0d",
      "amount": "25.50",
      "action": "recovered",
      "created_at": "2026-12-01T10:15:01Z"
    }
  ],
  "total": 1,
  "limit": 20,
  "offset": 0
}
```
`total` считается с учётом `action`. Событие позади позиции запуска (перекрытие) попадает в операции, только если запуск что-то изменил (`recovered`, `marked_*`): число операций может быть меньше `fetched`. Запуск без операций — `items: []`.

## Ошибки
Тело: `{"code": "...", "message": "...", "extra": {}}`; ветвиться по `code`.

| Условие | HTTP | `code` |
|---|---|---|
| Нет заголовка `Authorization` | 401 | `api_key_missing` |
| Неверный ключ, схема не `Bearer`, токен покупателя | 401 | `api_key_invalid` |
| `limit` < 1 или > 100, `offset` < 0 или > 2147483647, не integer; `run_id` не UUID; неизвестное значение `action` | 422 | `validation_failed` (`extra.errors[]` с `loc`, `msg`, `type`) |
| `POST`: другая сверка уже идёт | 409 | `reconciliation_in_progress` (`extra.run_id` — идущий запуск) |
| `GET /{run_id}`, `GET /{run_id}/items`: запуска нет (у `items` — и на несуществующий) | 404 | `reconciliation_run_not_found` (`extra.run_id`) |
| `POST`: хранилище занято, запуск не начат (+ `Retry-After`, секунды) | 503 | `busy` |
| Сервер перегружен (+ `Retry-After`) | 503 | `overloaded` |
| `GET` не начал отвечать в срок | 504 | `timeout` |
| `POST`: непредвиденный сбой внутри запуска; запуск при этом записывается как `failed` / `event_failed` | 500 | `internal_error` (`extra.request_id`) |

`reconciliation_in_progress`: запуск, который не завершился и старше 5 минут, следующий старт закрывает как `abandoned` и начинает новый — отказа не будет. `busy`: повторить тот же запрос; если в ответ пришёл `409`, запуск уже идёт — читать его по `extra.run_id`.

## Ограничения
- Ключ панели — один на всех, ролей и пользователей панели у shop нет; смена ключа — на стороне сервера (`SHOP_PANEL_KEY`), клиент узнаёт по `401 api_key_invalid`.
- Сверка идёт одна: параллельных запусков нет. Расписание (раз в минуту) тоже создаёт запуски со `trigger: "schedule"`, они видны в списке; запуск по расписанию не берёт события моложе 10 секунд, ручной — берёт.
- `POST` не принимает параметров (диапазон, пачка, сухой прогон): читается лента от сохранённой позиции, не больше 10 страниц за запуск.
- Push нет: статус идущего запуска узнаётся опросом `GET /reconciliation/runs/{run_id}`; интервал выбирает клиент.
- Списки — `limit`/`offset`, `total` приходит в ответе; фильтр есть только `action` у операций, сортировка фиксирована. Новые запуски появляются в начале списка и сдвигают остальные: между страницами возможен повтор строки.
- Деньги — строка с двумя знаками (`"25.50"`), валюта одна — USD (в операциях её нет). Даты — ISO-8601 в UTC с суффиксом `Z`; у моментов возможна дробная часть секунд, парсить любым ISO-8601.
- `cursor_from`, `cursor_to` — служебные позиции в ленте оператора: для отображения и диагностики, не для арифметики на клиенте.
- Старые ручки и поля shop не менялись: изменение без breaking.
