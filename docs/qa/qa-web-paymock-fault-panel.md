# QA: панель сбоев платёжного оператора — правила сбоя, журнал доставок вебхуков, ручная доставка

**Сервис:** paymock (`/api/paymock/v1`) · **Потребитель:** web (панель сбоев SPA) · **Доступ:** магазин — заголовок `Authorization: Bearer <api_key>` (ключ магазина); других ролей нет
**Что изменилось:** новая фича. Оператор отправляет магазину вебхук о каждом событии платежа (`payment.succeeded`, `payment.failed`, `payment.expired`); через панель можно заказать сбой доставки, смотреть журнал доставок и отправить событие ещё раз вручную. Неоплаченный платёж по истечении срока переходит в `expired`.

| Метод | Путь | Назначение |
|---|---|---|
| POST | `/api/paymock/v1/fault-rules` | Создать правило сбоя доставки (`deliver` / `drop` / `delay`) |
| GET | `/api/paymock/v1/fault-rules` | Список правил, новые первыми |
| DELETE | `/api/paymock/v1/fault-rules/{rule_id}` | Снять правило |
| GET | `/api/paymock/v1/webhook-deliveries` | Журнал доставок, новые первыми; фильтр `payment_id` |
| POST | `/api/paymock/v1/events/{event_id}/redeliver` | Отправить событие ещё раз вручную, мимо правил |

## Правила поведения
- Каждое событие платежа порождает ровно одну автоматическую доставку (`trigger: "auto"`). Без правила она уходит получателю в течение ~1–2 с: `scheduled` → `delivered` (ответ получателя `2xx`), `attempt: 1`. Любой иной ответ, таймаут или обрыв соединения — неудачная попытка: `last_failure` — `http_status` (тогда `response_code` — код ответа), `timeout` или `connection_error` (`response_code: null`).
- Попыток пять (`max_attempts: 5`): первая сразу, затем с паузами 10 с, 1 мин, 5 мин, 30 мин (на стенде — 1 с). Между попытками доставка `scheduled` с `next_attempt_at`; после пятой неудачи — `failed`, `next_attempt_at: null`. Статусы `delivered`, `failed`, `dropped` финальные.
- Правило сбоя: `mode` — `deliver` (как обычно), `drop` (доставка сразу `dropped`, попыток нет, `attempt: 0`, `next_attempt_at: null`), `delay` (первая попытка не раньше момента события + `delay_s`, доставка `scheduled`). `delay_s` — целое 1..3600 и задаётся ровно у `delay`. `remaining` — целое 1..1000 (сколько раз применить) или `null` (без ограничения). `event_type` и `payment_id` — необязательные отборы; пустой отбор подходит любому.
- Правило действует только на события, записанные после его создания. Каждое применение, в том числе `deliver`, уменьшает `remaining` на 1; при `remaining: null` значение не меняется. Исчерпанное правило (`remaining: 0`) остаётся в списке и больше не применяется.
- На событие применяется одно правило: сначала подходящее по `payment_id` (платёж выше типа события), затем по `event_type`, затем без отборов; при равной специфичности — созданное раньше. Расходуется только применённое. Применённый режим виден в доставке полем `fault` (`null`, если правила не было).
- Снятие правила — мягкое: оно пропадает из списка и перестаёт применяться; повторное снятие — `404`.
- Ручная доставка (`trigger: "manual"`) правил не читает и не расходует их: `fault: null`, к отправке готова сразу, дальше — обычные повторы. Каждый вызов добавляет ещё одну доставку; получатель может принять одно событие несколько раз.
- Списки (`/fault-rules`, `/webhook-deliveries`): `limit` 1..100 (по умолчанию 20), `offset` 0..2147483647 (по умолчанию 0); ответ `{items, total, limit, offset}`, новые первыми. Проверка формата тела, пути и параметров идёт раньше проверки ключа: запрос с негодным вводом и без ключа даёт `422`, а не `401`.

## Подготовка
- Платёж: `curl -X POST '<host>/api/paymock/v1/payments' -H 'Authorization: Bearer <api_key>' -H 'Idempotency-Key: <уникальный ключ>' -H 'Content-Type: application/json' -d '{"amount":"10.00","currency":"USD","merchant_reference":"qa-1"}'` → `id`, `client_secret`, `expires_at`.
- Подтверждение (публичная ручка, ключ не нужен): `curl -X POST '<host>/api/paymock/v1/payments/<payment_id>/confirm' -H 'Content-Type: application/json' -d '{"client_secret":"<client_secret>","card":{"number":"4242424242424242","exp_month":12,"exp_year":2030,"cvc":"123"}}'` → `200`, `succeeded`, событие `payment.succeeded`. Карта `4000000000000002` даёт `failed` и событие `payment.failed`.
- `event_id` — из `GET /api/paymock/v1/events` (`items[].id`) или из `event_id` доставки в журнале.
- Правила `deliver` и `delay` и любые доставки со статусом `delivered` требуют получателя, отвечающего `2xx`: на стенде это приёмник вебхуков; в dev-окружении получатель — shop, и пока он вебхук не принимает, доставки заканчиваются `failed` — готовит разработчик.
- Получатель, отвечающий `503`: на стенде — платёж с `merchant_reference`, содержащим `sink503`.
- Неоплаченный платёж доходит до `expired` по `expires_at` (по умолчанию через 30 минут после создания, на стенде — 5 с): ждать этот срок.
- Правило без `payment_id` действует на события всех платежей магазина, в том числе на `payment.expired` от фонового истечения: после проверки снять его через `DELETE`.

## Сценарии
### TC-1 · Доступ к ручкам панели · P1
**Условие:** любое.
**Действие:** по очереди без заголовка `Authorization` и с `Authorization: Bearer wrong`, затем с `Authorization: Basic abc`: `POST /fault-rules` (`{"mode":"drop"}`), `GET /fault-rules`, `DELETE /fault-rules/<любой uuid>`, `GET /webhook-deliveries`, `POST /events/<любой uuid>/redeliver`
**Ожидаемо:** `401`; без заголовка — `code: "api_key_missing"`, с неверным ключом или другой схемой — `api_key_invalid`; заголовок `WWW-Authenticate: Bearer`.
**Затем видно:** `GET /fault-rules` с верным ключом — `total` прежний, правило не появилось; журнал не изменился.

### TC-2 · Создать правило `drop` на платёж · P1
**Условие:** есть неподтверждённый платёж `P`.
**Действие:** `curl -X POST '<host>/api/paymock/v1/fault-rules' -H 'Authorization: Bearer <api_key>' -H 'Content-Type: application/json' -d '{"mode":"drop","payment_id":"<P>","remaining":1}'`
**Ожидаемо:** `201`, тело `{"id":"<uuid>","mode":"drop","delay_s":null,"remaining":1,"event_type":null,"payment_id":"<P>","created_at":"…"}`.
**Затем видно:** `GET /fault-rules` — правило первым в `items`, `total` на 1 больше.

### TC-3 · `drop`: доставка отброшена без попыток · P1
**Условие:** правило из TC-2 (`remaining: 1`), платёж `P` не подтверждён.
**Действие:** подтвердить `P` картой `4242424242424242` (Подготовка); через 3 с `curl '<host>/api/paymock/v1/webhook-deliveries?payment_id=<P>' -H 'Authorization: Bearer <api_key>'`
**Ожидаемо:** `200`, в `items` одна доставка: `event_type: "payment.succeeded"`, `trigger: "auto"`, `status: "dropped"`, `fault: "drop"`, `attempt: 0`, `max_attempts: 5`, `response_code: null`, `last_failure: null`, `next_attempt_at: null`, `delivered_at: null`.
**Затем видно:** получатель вебхук по этому событию не получил; `GET /fault-rules` — то же правило с `remaining: 0`; спустя минуту доставка не изменилась.

### TC-4 · Доставка по умолчанию · P1
**Условие:** для платежа `P` правил нет, получатель отвечает `2xx`.
**Действие:** подтвердить `P`; через 3 с `GET /webhook-deliveries?payment_id=<P>`
**Ожидаемо:** `200`, одна доставка: `trigger: "auto"`, `status: "delivered"`, `fault: null`, `attempt: 1`, `response_code` — `2xx`, `last_failure: null`, `next_attempt_at: null`, `delivered_at` задан.
**Затем видно:** получатель принял ровно один вебхук с этим `event_id`. То же для карты `4000000000000002`: событие `payment.failed`, доставка `delivered`.

### TC-5 · `delay`: первая попытка не раньше срока · P1
**Условие:** создано правило `{"mode":"delay","delay_s":5,"payment_id":"<P>"}` (`201`, `delay_s: 5`), получатель отвечает `2xx`.
**Действие:** подтвердить `P`; сразу `GET /webhook-deliveries?payment_id=<P>`; через 8 с — снова
**Ожидаемо:** первый ответ — `status: "scheduled"`, `fault: "delay"`, `attempt: 0`, `next_attempt_at` = `created_at` + 5 с, `delivered_at: null`; второй — `status: "delivered"`, `attempt: 1`, `delivered_at` не раньше `created_at` + 5 с.
**Затем видно:** получатель до `created_at` + 5 с вебхука по событию не получал; `remaining` правила — `null`, правило осталось в списке.

### TC-6 · Недоступный получатель: пять попыток и `failed` · P1
**Условие:** получатель отвечает `503` (платёж с `sink503`, стенд, паузы 1 с).
**Действие:** подтвердить платёж; через 3 с `GET /webhook-deliveries?payment_id=<P>`; через 10 с — снова
**Ожидаемо:** первый ответ — `status: "scheduled"`, `attempt` 1..4, `response_code: 503`, `last_failure: "http_status"`, `next_attempt_at` задан; второй — `status: "failed"`, `attempt: 5`, `max_attempts: 5`, `response_code: 503`, `last_failure: "http_status"`, `next_attempt_at: null`, `delivered_at: null`.
**Затем видно:** получатель принял ровно 5 вебхуков с этим `event_id`; шестого нет (повторный `GET` через минуту — без изменений). При таймауте получателя — `last_failure: "timeout"`, `response_code: null`.

### TC-7 · Ручная доставка · P1
**Условие:** событие `E` платежа `P` отброшено правилом `drop` (TC-3), правило не снято, получатель отвечает `2xx`.
**Действие:** `curl -X POST '<host>/api/paymock/v1/events/<E>/redeliver' -H 'Authorization: Bearer <api_key>'`
**Ожидаемо:** `202`, тело — доставка: `event_id: "<E>"`, `event_type`, `payment_id: "<P>"`, `trigger: "manual"`, `status: "scheduled"`, `attempt: 0`, `fault: null`, `max_attempts: 5`, `next_attempt_at` задан.
**Затем видно:** через 3 с `GET /webhook-deliveries?payment_id=<P>` — две записи: новая `manual` / `delivered` / `attempt: 1`, прежняя `dropped` без изменений; `remaining` правила не изменился. Повторный `redeliver` — снова `202` и ещё одна запись; получатель принял событие дважды.

### TC-8 · Снять правило · P1
**Условие:** есть правило `R` (TC-2) и неподтверждённый платёж `P`, на который оно указывает (`remaining: 1`).
**Действие:** `curl -X DELETE '<host>/api/paymock/v1/fault-rules/<R>' -H 'Authorization: Bearer <api_key>'`; затем повторить тот же вызов
**Ожидаемо:** первый — `204`, тела нет; второй — `404`, `code: "fault_rule_not_found"`, `extra.rule_id: "<R>"`.
**Затем видно:** `GET /fault-rules` без `R`, `total` на 1 меньше. Подтвердить `P`: доставка `fault: null`, `status: "delivered"` — снятое правило не применилось.

### TC-9 · Истечение неоплаченного платежа · P1
**Условие:** платёж `P` создан и не оплачен, срок `expires_at` вышел (Подготовка).
**Действие:** через 4 с после `expires_at`: `GET /payments/<P>` и `GET /webhook-deliveries?payment_id=<P>`
**Ожидаемо:** платёж — `status: "expired"`; в журнале одна доставка с `event_type: "payment.expired"`, `trigger: "auto"`, затем `delivered` (получатель отвечает `2xx`).
**Затем видно:** `GET /events` — по платежу ровно одно событие `payment.expired`. Подтверждение `P` (Подготовка) после срока — `409`, `code: "payment_expired"`, `extra.expires_at`; новых событий и доставок не появилось. Платёж, оплаченный до срока, остаётся `succeeded`, второго события нет.

### TC-10 · Специфичнее — выше · P2
**Условие:** для платежа `P` два правила, первым созданное: `{"mode":"drop","payment_id":"<P>"}` (`R1`), затем `{"mode":"deliver","payment_id":"<P>","event_type":"payment.succeeded"}` (`R2`).
**Действие:** подтвердить `P` картой `4242424242424242`; `GET /webhook-deliveries?payment_id=<P>`
**Ожидаемо:** `fault: "deliver"`, `status: "delivered"`.
**Затем видно:** `GET /fault-rules`: `R1.remaining` — `null`, `R2.remaining` — `null`. С `remaining: 5` у обоих — у `R2` стало `4`, у `R1` осталось `5`. Для двух правил одной специфичности применяется созданное раньше.

### TC-11 · Правило не действует на прошлые события · P2
**Условие:** платёж `P` подтверждён, доставка `delivered`.
**Действие:** `POST /fault-rules` `{"mode":"drop","payment_id":"<P>","remaining":1}`
**Ожидаемо:** `201`.
**Затем видно:** журнал по `P` не изменился (доставка `delivered`), у правила `remaining: 1`.

### TC-12 · Правило по типу события, `remaining` исчерпывается · P2
**Условие:** созданы правило `{"mode":"drop","event_type":"payment.succeeded","remaining":1}` и два неоплаченных платежа `P1`, `P2`; других оплат в этот момент нет.
**Действие:** подтвердить `P1`, затем `P2`; `GET /webhook-deliveries` (без фильтра)
**Ожидаемо:** доставка события `P1` — `dropped`, `fault: "drop"`; доставка события `P2` — `fault: null`, `delivered`.
**Затем видно:** у правила `remaining: 0`, оно в списке. Правило снять через `DELETE`.

### TC-13 · Неверное правило · P2
**Условие:** любое.
**Действие:** `POST /fault-rules` по очереди с телами: `{"mode":"delay"}`; `{"mode":"drop","delay_s":5}`; `{"mode":"deliver","delay_s":5}`
**Ожидаемо:** `422`, `code: "fault_rule_invalid"`, `extra.field: "delay_s"`.
**Затем видно:** `GET /fault-rules` — `total` прежний.

### TC-14 · Ввод вне схемы · P2
**Условие:** любое.
**Действие:** `POST /fault-rules` по очереди с телами: `{}`; `{"mode":"explode"}`; `{"mode":"delay","delay_s":0}`; `{"mode":"delay","delay_s":3601}`; `{"mode":"drop","remaining":0}`; `{"mode":"drop","remaining":1001}`; `{"mode":"drop","event_type":"payment.refunded"}`; `{"mode":"drop","payment_id":"abc"}`; `{"mode":"drop","extra":1}`; `{"mode":"delay","delay_s":true}`
**Ожидаемо:** `422`, `code: "validation_failed"`, в `extra.errors` — список `{loc, msg, type}`.
**Затем видно:** `GET /fault-rules` — `total` прежний.

### TC-15 · Правило на неизвестный платёж · P2
**Условие:** платежа с таким `id` нет.
**Действие:** `POST /fault-rules` `{"mode":"drop","payment_id":"00000000-0000-4000-8000-000000000000"}`
**Ожидаемо:** `404`, `code: "payment_not_found"`, `extra.payment_id`.
**Затем видно:** `GET /fault-rules` — `total` прежний.

### TC-16 · Список правил: страницы · P2
**Условие:** есть 3 правила.
**Действие:** `GET /fault-rules?limit=2&offset=0`, затем `?limit=2&offset=2`, затем `?offset=3`
**Ожидаемо:** `200`; `items` по 2, 1 и 0 записей, `total: 3` во всех; порядок — новые первыми, повторов нет; в записях `id, mode, delay_s, remaining, event_type, payment_id, created_at`.
**Затем видно:** `limit=0`, `limit=101`, `limit=abc`, `offset=-1` — `422` `validation_failed`; запрос без параметров — `200`, `limit: 20`, `offset: 0`. Снятых правил в списке нет, исчерпанных (`remaining: 0`) — есть.

### TC-17 · Журнал: фильтр по платежу и страницы · P2
**Условие:** у платежей `P1` и `P2` по доставке, у `P1` ещё одна ручная.
**Действие:** `GET /webhook-deliveries?payment_id=<P1>`; `GET /webhook-deliveries?limit=1&offset=1`; `GET /webhook-deliveries?payment_id=00000000-0000-4000-8000-000000000000`
**Ожидаемо:** первый — `200`, только доставки событий `P1` (в каждой `payment_id: "<P1>"`), `total` — их число, новые первыми; второй — одна запись, `total` — число всех доставок, `limit: 1`, `offset: 1`; третий — `200`, `items: []`, `total: 0`.
**Затем видно:** `payment_id=abc`, `limit=0`, `offset=-1` — `422` `validation_failed`; журнал не изменился.

### TC-18 · Ручная доставка неизвестного события · P2
**Условие:** события с таким `id` нет.
**Действие:** `POST /events/00000000-0000-4000-8000-000000000000/redeliver`; затем `POST /events/abc/redeliver`
**Ожидаемо:** первый — `404`, `code: "event_not_found"`, `extra.event_id`; второй — `422`, `code: "validation_failed"`.
**Затем видно:** журнал не изменился. Так же `DELETE /fault-rules/<неизвестный uuid>` — `404` `fault_rule_not_found`, `DELETE /fault-rules/abc` — `422` `validation_failed`.

### TC-19 · Ручная доставка при недоступном получателе · P3
**Условие:** событие платежа с `sink503`, его автоматическая доставка `failed`.
**Действие:** `POST /events/<E>/redeliver`; через 10 с `GET /webhook-deliveries?payment_id=<P>`
**Ожидаемо:** `202`; ручная доставка прошла те же пять попыток: `trigger: "manual"`, `status: "failed"`, `attempt: 5`.
**Затем видно:** автоматическая доставка того же события осталась `failed`, `attempt: 5`.

### TC-20 · Границы значений правила · P3
**Условие:** любое.
**Действие:** `POST /fault-rules` с `{"mode":"delay","delay_s":1}`, `{"mode":"delay","delay_s":3600,"remaining":1000}`, `{"mode":"deliver","remaining":1}`
**Ожидаемо:** `201` на каждый; значения в теле — как в запросе.
**Затем видно:** все три в `GET /fault-rules`. Правила без `payment_id` снять.

### TC-21 · Снять исчерпанное правило · P3
**Условие:** правило с `remaining: 0` (TC-3).
**Действие:** `DELETE /fault-rules/<R>`
**Ожидаемо:** `204`.
**Затем видно:** правило пропало из `GET /fault-rules`; доставка из TC-3 в журнале осталась `dropped`.

## Ошибки
| Условие | HTTP | `code` в теле |
|---|---|---|
| Нет заголовка `Authorization` | 401 | `api_key_missing` |
| Неверный ключ или схема не `Bearer` | 401 | `api_key_invalid` |
| `delay` без `delay_s`; `delay_s` у `deliver` или `drop` | 422 | `fault_rule_invalid` (`extra.field: "delay_s"`) |
| Тело вне схемы (режим, тип события, границы `delay_s` 1..3600 и `remaining` 1..1000, лишнее поле, не uuid в `payment_id`, пути или фильтре); `limit` / `offset` вне границ | 422 | `validation_failed` |
| Правило на неизвестный платёж | 404 | `payment_not_found` |
| Снять неизвестное или уже снятое правило | 404 | `fault_rule_not_found` |
| Ручная доставка неизвестного события | 404 | `event_not_found` |
| Подтверждение платежа после срока (смежная ручка) | 409 | `payment_expired` |

Тело ошибки: `{"code","message","extra"}`; у `422` `validation_failed` в `extra.errors` — список `{loc, msg, type}`. `401` отвечает с `WWW-Authenticate: Bearer`.

## Вне объёма
- Создание и подтверждение платежей, `GET /events`, список платежей — смежные ручки, здесь только для подготовки.
- Содержимое и подпись вебхука на стороне получателя (заголовки `Paymock-Event-Id`, `Paymock-Signature`), приём вебхука в shop — отдельная задача; в dev-окружении доставки пока заканчиваются `failed`.
- Паузы 5 и 30 минут между попытками на стенде с настоящими значениями не ждутся: проверяются паузами 1 с стенда.
- Истечение платежа ровно в `expires_at`: срок проверяется фоновой сверкой раз в 2 с, платёж становится `expired` в пределах нескольких секунд после срока, ориентир — до 4 с.
- Порядок доставок разных событий одного платежа и повторный приём одного события получателем: порядок не гарантируется, дубль возможен, получатель различает события по `event_id`.
- Какое именно правило применилось к доставке, API не показывает: видно только режим в `fault`.
- Параллельные подтверждения платежей (нагрузка) и сбои базы данных — не проверяются.
