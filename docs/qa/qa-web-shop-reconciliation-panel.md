# QA: панель сверки магазина с лентой событий платёжного оператора

**Сервис:** shop (`/api/shop/v1`) · **Потребитель:** web (панель сверки SPA) · **Доступ:** только запрос с ключом панели `Authorization: Bearer <SHOP_PANEL_KEY>`; токен покупателя не подходит, других ролей нет
**Что изменилось:** новая фича. Магазин сам читает ленту событий `paymock` и доводит до конца пополнения, чей вебхук не дошёл; панель запускает сверку вручную и показывает запуски и что запуск сделал с каждым событием. Сверка идёт и по расписанию (раз в минуту).

| Метод | Путь | Назначение |
|---|---|---|
| POST | `/api/shop/v1/reconciliation/runs` | Сверить сейчас: запуск идёт внутри запроса, ответ — его итог (`succeeded` или `failed`) |
| GET | `/api/shop/v1/reconciliation/runs` | Запуски, новые первыми |
| GET | `/api/shop/v1/reconciliation/runs/{run_id}` | Один запуск |
| GET | `/api/shop/v1/reconciliation/runs/{run_id}/items` | Что запуск сделал с каждым прочитанным событием; фильтр `action` |

## Правила поведения
- Запуск: `trigger` — `manual` (кнопка) или `schedule` (раз в минуту, сам); `status` — `running`, `succeeded`, `failed`, `abandoned`. `failure` задан только у `failed`: `operator_unavailable`, `operator_rejected`, `feed_behind_cursor`, `event_failed`; `cursor_to` задан только у `succeeded`; `finished_at` — у всех, кроме `running`.
- Запуск читает ленту оператора с позиции `cursor_from` (с перечитыванием до 100 событий позади неё) и разбирает каждое событие тем же шагом, что вебхук. `cursor_to` успешного запуска — позиция после последнего разобранного события, не ниже `cursor_from`; `cursor_from` следующего запуска равен `cursor_to` предыдущего успешного. `failed` позицию не двигает: следующий запуск читает тот же отрезок заново. За запуск читается до 1000 событий, остаток берёт следующий.
- Исход события (`action`): `recovered` — платёж оплачен, пополнение было не завершено: пополнение `succeeded`, `credited_via: "reconciliation"`, проводка `topup_credit`, баланс растёт на сумму один раз; `marked_failed` / `marked_expired` — пополнение стало `failed` / `expired`, денег нет; `already_applied` — пополнение уже завершено (вебхук успел), ничего не изменилось; `unknown_payment` — не пополнение магазина, либо сумма, валюта или платёж не совпадают, либо тип события не `payment.succeeded` / `payment.failed` / `payment.expired`; в таком item `top_up_id: null`.
- Событие, перечитанное позади позиции, попадает в items только если запуск что-то по нему изменил. Поэтому в items может быть меньше записей, чем `fetched`, а повторный ручной запуск не добавляет item по событию, которое уже разобрано. После `failed` то же событие в новом запуске получает `already_applied` или `unknown_payment`: оно может встретиться в items разных запусков.
- `recovered` запуска — число событий с исходом `recovered` в этом запуске. Запуск по расписанию не трогает события моложе 10 с (их вебхук может быть в пути); ручной читает ленту до конца.
- Одновременно идёт один запуск. Живой запуск старше 5 минут при следующем старте получает `abandoned`, новый запуск идёт; итог такого запуска, если он всё же закончится, не записывается.
- Списки: `limit` 1..100 (по умолчанию 20), `offset` 0..2147483647 (по умолчанию 0), ответ `{items, total, limit, offset}`. Запуски — новые первыми; items — в порядке разбора. Проверка формы (`limit`, `offset`, `run_id`, `action`) идёт раньше проверки ключа: негодный ввод без ключа даёт `422`, а не `401`.

## Подготовка
- Ключ панели `<SHOP_PANEL_KEY>` — выдаёт разработчик стенда. Ключ оператора для `paymock` (`<api_key>`) — тоже.
- Покупатель и токен — как в `qa-web-shop-top-ups.md` (`POST /api/shop/v1/demo/login`, Вера `0193f000-0000-7000-8000-000000000004`). Пополнение — `POST /api/shop/v1/top-ups` (ответ несёт `id`, `payment_id`, `client_secret`). Оплата — `POST /api/paymock/v1/payments/<payment_id>/confirm`: карта `4242424242424242` — оплата проходит, `4000000000000002` — отклонена.
- Потерянный вебхук: сразу после создания пополнения `curl -X POST '<host>/api/paymock/v1/fault-rules' -H 'Authorization: Bearer <api_key>' -H 'Content-Type: application/json' -d '{"mode":"drop","payment_id":"<payment_id>","remaining":1}'`, затем оплата. Пополнение остаётся `pending`.
- Расписание работает на стенде всегда: событие старше 10 с подберёт запуск `schedule` в ближайший тик (до минуты). Чтобы получить `recovered` в ручном запуске, запускать сверку сразу после оплаты; если расписание успело первым, пополнение уже `succeeded` с `credited_via: "reconciliation"`, а `recovered` и item лежат в запуске `schedule` — они видны в `GET /runs`.
- Проверка по пополнению: `GET /api/shop/v1/top-ups/<id>`, `GET /api/shop/v1/account`, `GET /api/shop/v1/account/ledger` с токеном покупателя. Лента общая для стенда: в запуске могут быть чужие события, свой item искать по `operator_payment_id` (постранично, `?action=…` сужает выборку).
- Номер события для ручной повторной доставки: `GET /api/paymock/v1/webhook-deliveries?payment_id=<payment_id>` → `event_id`; доставка — `POST /api/paymock/v1/events/<event_id>/redeliver`.
- Недоступный оператор, живой запуск, запуск старше аренды — состояния, которые готовит разработчик.

## Сценарии
### TC-1 · Доступ без ключа и с негодным ключом · P1
**Условие:** любое.
**Действие:** по очереди без `Authorization`; с `Authorization: Bearer wrong`; с `Authorization: Basic abc`; с токеном покупателя: `POST /reconciliation/runs`, `GET /reconciliation/runs`, `GET /reconciliation/runs/<любой uuid>`, `GET /reconciliation/runs/<любой uuid>/items`
**Ожидаемо:** `401`; без заголовка — `code: "api_key_missing"`; с неверным ключом, схемой `Basic` и токеном покупателя — `api_key_invalid`; заголовок `WWW-Authenticate: Bearer`.
**Затем видно:** `GET /reconciliation/runs` с верным ключом — `total` прежний: после отказа на `POST` запуск не появился.

### TC-2 · Потерянный вебхук: сверка зачисляет деньги · P1
**Условие:** пополнение Веры на `25.50` в `pending`, вебхук по нему отброшен правилом `drop`, платёж оплачен картой `4242424242424242`; баланс `B`.
**Действие:** `curl -X POST '<host>/api/shop/v1/reconciliation/runs' -H 'Authorization: Bearer <SHOP_PANEL_KEY>'`
**Ожидаемо:** `201`, тело `{"id":"<uuid>","trigger":"manual","status":"succeeded","failure":null,"cursor_from":<n>,"cursor_to":<m>,"fetched":<k>,"recovered":<r>,"started_at":"…","finished_at":"…"}`, `cursor_to` ≥ `cursor_from`, `recovered` ≥ 1.
**Затем видно:** `GET /top-ups/<id>` — `status: "succeeded"`, `credited_via: "reconciliation"`, `credited_at` заполнен; `GET /account` — баланс `B + 25.50`; `GET /account/ledger` — одна запись `topup_credit`, `amount: "25.50"`, `top_up_id` равен `id`. `GET /reconciliation/runs/<id запуска>/items?action=recovered` содержит item с `operator_payment_id` платежа, `top_up_id` пополнения, `event_type: "payment.succeeded"`, `amount: "25.50"`, `action: "recovered"`, `run_id` запуска.

### TC-3 · Список запусков и один запуск · P1
**Условие:** есть запуск из TC-2 и хотя бы один запуск до него.
**Действие:** `GET /reconciliation/runs`; `GET /reconciliation/runs/<id запуска из TC-2>`
**Ожидаемо:** первый — `200`, `{"items":[…],"total":<N>,"limit":20,"offset":0}`, первым — последний по `started_at`, запись — как в теле из TC-2; второй — `200`, то же тело, что вернул `POST`.
**Затем видно:** повторный `GET` по `id` даёт те же поля: `status`, `cursor_to`, `recovered` не меняются.

### TC-4 · Повторный ручной запуск не дублирует событие · P1
**Условие:** запуск из TC-2 завершён, новых событий в оплате не было.
**Действие:** `POST /reconciliation/runs` ещё раз
**Ожидаемо:** `201`, `status: "succeeded"`, `cursor_from` равен `cursor_to` запуска из TC-2, `recovered: 0`.
**Затем видно:** в `GET /reconciliation/runs/<новый id>/items` нет item с `operator_payment_id` платежа из TC-2; баланс прежний (`B + 25.50`), в `GET /account/ledger` одна `topup_credit` по этому пополнению; в items запуска из TC-2 item остался.

### TC-5 · Поздний вебхук после восстановления · P1
**Условие:** пополнение восстановлено сверкой (TC-2), баланс `B + 25.50`.
**Действие:** `POST /api/paymock/v1/events/<event_id>/redeliver` по событию `payment.succeeded` этого платежа (Подготовка); через 3 с `GET /api/paymock/v1/webhook-deliveries?payment_id=<payment_id>`
**Ожидаемо:** `202`; новая доставка `trigger: "manual"` становится `delivered`.
**Затем видно:** `GET /top-ups/<id>` — по-прежнему `credited_via: "reconciliation"`, `credited_at` прежний; баланс `B + 25.50`, `GET /account/ledger` — одна `topup_credit`.

### TC-6 · Вебхук успел раньше сверки · P1
**Условие:** пополнение Веры на `10.00` создано, правил сбоя нет; карта `4242424242424242`, через 5 с статус `succeeded`, `credited_via: "webhook"`; предыдущий запуск закончился до оплаты.
**Действие:** `POST /reconciliation/runs`
**Ожидаемо:** `201`, `status: "succeeded"`, `recovered: 0` (по этому платежу).
**Затем видно:** в `GET /reconciliation/runs/<id>/items` item по платежу — `action: "already_applied"`, `top_up_id` пополнения; `GET /top-ups/<id>` — `credited_via: "webhook"` без изменений; баланс вырос один раз. Если item нет — событие прочитано запуском раньше, смотреть items запуска `schedule` в `GET /reconciliation/runs`.

### TC-7 · Отказ карты и истечение без вебхука · P1
**Условие:** два пополнения Веры в `pending`; по каждому правило `drop` на `payment.failed` и `payment.expired` (`{"mode":"drop","payment_id":"<payment_id>","remaining":1}`); первое оплачено картой `4000000000000002`, второе не оплачивается до истечения срока платежа (на стенде 5 с).
**Действие:** `POST /reconciliation/runs`
**Ожидаемо:** `201`, `status: "succeeded"`.
**Затем видно:** `GET /top-ups/<id>` — первое `failed`, второе `expired`, у обоих `credited_via: null`, `credited_at: null`; баланс и `GET /account/ledger` без изменений; в items запуска два item: `action: "marked_failed"` (`event_type: "payment.failed"`) и `action: "marked_expired"` (`event_type: "payment.expired"`), `recovered` запуска их не считает.

### TC-8 · Платёж не магазина и платёж с чужой суммой · P2
**Условие:** в `paymock` ключом `<api_key>` созданы и оплачены картой `4242424242424242` платежи: `A` — `merchant_reference: "qa-1"`; `B` — `merchant_reference` равен `id` пополнения Веры на `25.50` в `pending`, но `amount: "7.00"`. Вебхуки по ним шлёт `paymock` сам.
**Действие:** `POST /reconciliation/runs`; затем `GET /reconciliation/runs/<id>/items?action=unknown_payment`
**Ожидаемо:** `201`; в items два item с `operator_payment_id` платежей `A` и `B`, `top_up_id: null`, `action: "unknown_payment"`, `amount` — сумма платежа (`"7.00"` у `B`). Item может оказаться в запуске `schedule`, если расписание прошло раньше.
**Затем видно:** пополнение Веры остаётся `pending`, баланс прежний.

### TC-9 · Фильтр items по `action` · P2
**Условие:** запуск с items разных исходов (TC-6, TC-7 или TC-8).
**Действие:** `GET /reconciliation/runs/<id>/items?action=recovered`; то же с `already_applied`, `marked_failed`, `marked_expired`, `unknown_payment`; `?action=refunded`; `?action=` (пусто)
**Ожидаемо:** для пяти допустимых значений — `200`, в `items` только записи с этим `action`, `total` — их число, порядок разбора сохранён; для `refunded` и пустого значения — `422` `validation_failed`.
**Затем видно:** без `action` — `200`, `total` равен сумме по всем исходам; `items` в порядке разбора, `created_at` не убывает.

### TC-10 · Страницы items и списка запусков · P2
**Условие:** в запуске минимум 3 item; запусков минимум 3.
**Действие:** `GET /reconciliation/runs/<id>/items?limit=2&offset=0`, затем `?limit=2&offset=2`, `?offset=1000`; `GET /reconciliation/runs?limit=2&offset=0`; `?limit=0`; `?limit=101`; `?offset=-1`; `?limit=abc`; `?offset=2147483648`
**Ожидаемо:** первые два — `200`, по 2 и оставшиеся записи, `total` одинаков, повторов нет; `offset=1000` — `200`, `items: []`, `total` прежний; запуски — по 2, новые первыми; остальные — `422` `validation_failed`, в `extra.errors` — `{loc, msg, type}`.
**Затем видно:** без параметров — `limit: 20`, `offset: 0`.

### TC-11 · Позиция ленты связывает запуски · P2
**Условие:** два последних успешных запуска подряд.
**Действие:** `GET /reconciliation/runs`; сравнить два соседних запуска со `status: "succeeded"`
**Ожидаемо:** `cursor_from` более нового равен `cursor_to` более старого; запуски `failed`, `abandoned` в этом ряду пропускаются (у них `cursor_to: null`).
**Затем видно:** `fetched` может превышать число items запуска — часть событий позади позиции перечитана без изменений.

### TC-12 · Запуск при живом другом · P2
**Условие:** идёт другой запуск (`status: "running"`, `finished_at: null`) — готовит разработчик (запуск удерживается).
**Действие:** `POST /reconciliation/runs`
**Ожидаемо:** `409`, `code: "reconciliation_in_progress"`, `extra.run_id` — id живого запуска.
**Затем видно:** `GET /reconciliation/runs/<extra.run_id>` — `status: "running"`, `cursor_to: null`; нового запуска в списке нет.

### TC-13 · Запуск старше 5 минут · P2
**Условие:** живой запуск идёт дольше 5 минут (процесс умер) — готовит разработчик.
**Действие:** `POST /reconciliation/runs`
**Ожидаемо:** `201`, новый запуск `succeeded`.
**Затем видно:** `GET /reconciliation/runs/<старый id>` — `status: "abandoned"`, `failure: null`, `cursor_to: null`, `finished_at` заполнен; `cursor_from` нового равен позиции до старого.

### TC-14 · Оператор недоступен · P2
**Условие:** `paymock` выключен или отвечает отказом — готовит разработчик.
**Действие:** `POST /reconciliation/runs`
**Ожидаемо:** `201`, `status: "failed"`, `failure: "operator_unavailable"` (отказ оператора — `operator_rejected`), `cursor_to: null`, `finished_at` заполнен.
**Затем видно:** после возврата оператора следующий `POST` — `succeeded` с тем же `cursor_from`, что у `failed`; пополнения, ждавшие сверки, закрыты.

### TC-15 · Запуск по расписанию · P2
**Условие:** пополнение `pending`, вебхук отброшен (правило `drop`), платёж оплачен; ручной запуск не делается.
**Действие:** ждать до 70 с; `GET /top-ups/<id>`, `GET /reconciliation/runs`
**Ожидаемо:** пополнение `succeeded`, `credited_via: "reconciliation"`; в списке запуск `trigger: "schedule"`, `status: "succeeded"`, `recovered` ≥ 1.
**Затем видно:** новые запуски `schedule` появляются в списке примерно раз в минуту и без новых событий дают `recovered: 0`; баланс вырос один раз.

### TC-16 · Неизвестный запуск и негодный id · P2
**Условие:** запуска с таким `id` нет.
**Действие:** с верным ключом `GET /reconciliation/runs/00000000-0000-4000-8000-000000000000` и `…/items`; `GET /reconciliation/runs/abc`; `GET /reconciliation/runs/abc/items`
**Ожидаемо:** первые два — `404`, `code: "reconciliation_run_not_found"`, `extra.run_id`; два других — `422` `validation_failed`.
**Затем видно:** без ключа тот же `abc` — `422`, а не `401`; неизвестный uuid без ключа — `401`.

## Ошибки
| Условие | HTTP | `code` в теле |
|---|---|---|
| Нет заголовка `Authorization` | 401 | `api_key_missing` |
| Неверный ключ, схема не `Bearer`, токен покупателя | 401 | `api_key_invalid` |
| Идёт другой запуск (`extra.run_id`) | 409 | `reconciliation_in_progress` |
| Запуска с таким `id` нет (`extra.run_id`) | 404 | `reconciliation_run_not_found` |
| `limit`/`offset` вне границ или не целые; `run_id` не uuid; `action` вне пяти значений | 422 | `validation_failed` (`extra.errors` — `{loc, msg, type}`) |
| Объект занят другим запросом: ничего не сохранено, повтор безопасен (`POST`) | 503 | `busy` (заголовок `Retry-After`) |
| Непредвиденный сбой при `POST`: запуск записан как `failed`, `failure: "event_failed"` | 500 | `internal_error` |

Сбой оператора, ленты и разбора события — не ошибка ответа: `POST` отвечает `201`, `status: "failed"`, `failure` называет причину. Тело ошибки: `{"code","message","extra"}`; `401` отвечает с `WWW-Authenticate: Bearer`.

## Вне объёма
- Создание пополнения, оплата, правила сбоя и журнал доставок `paymock` — смежные ручки, здесь только для подготовки.
- Исход, который магазин возвращает оператору на вебхук (`late`, `applied`), API панели и `paymock` не показывает: поздний вебхук проверяется по неизменным пополнению, балансу и проводкам (TC-5).
- Одновременные вебхук и сверка по одному платежу, гонка двух стартов — не проверяются вручную.
- Событие моложе 10 с у запуска по расписанию: границу руками не поймать, проверяется по тому, что событие подбирается в одном из ближайших тиков (TC-15).
- Состояния `abandoned`, `operator_rejected`, `feed_behind_cursor`, `event_failed`, `busy`: только со стендом, которым управляет разработчик.
- Сроки и числа (`10 с`, `5 минут`, `100`, `1000`) — настройки сервиса, значения по умолчанию; на стенде могут быть иными.
- Экран панели в SPA, очистка отметок вебхуков — отдельные документы.
