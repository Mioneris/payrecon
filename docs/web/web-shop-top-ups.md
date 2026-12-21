# API: пополнение баланса покупателя через платёжного оператора paymock

**Ручки:** `POST /api/shop/v1/top-ups` — создать пополнение · `GET /api/shop/v1/top-ups` — список своих · `GET /api/shop/v1/top-ups/{top_up_id}` — статус своего · `POST /api/shop/v1/webhooks/operator` — служебная, фронт её не вызывает · **Кто:** покупатель, SPA магазина (`web`) · **Auth:** `Authorization: Bearer <access_token>` покупателя, как у прочих ручек shop; у вебхука Bearer нет
**Swagger:** `/api/shop/docs` (shop), `/api/paymock/docs` (подтверждение платежа) · **Связано:** `docs/frontend.md` § «Пополнение до 5.3», `docs/web/web-shop-lists-offset-pagination.md`

## Флоу
1. `POST /top-ups` с новым `Idempotency-Key` (например UUID, один на попытку пользователя) и суммой. Из ответа взять `id`, `payment_id`, `client_secret`.
2. Подтвердить платёж картой в paymock: `POST /api/paymock/v1/payments/{payment_id}/confirm` — публичная ручка, без Bearer, тело `{client_secret, card}` (форма — в Swagger paymock).
3. Опрашивать `GET /top-ups/{id}` до финального статуса (`succeeded`, `failed`, `expired`): сервер ничего не присылает.
4. После `succeeded` прочитать баланс `GET /api/shop/v1/account`; зачисление видно и в `GET /account/ledger` как `topup_credit` с этим `top_up_id`.
5. Обрыв связи или 503 на шаге 1 — повторить запрос с тем же `Idempotency-Key` и той же суммой; новое пополнение при этом не создаётся.

Статус пополнения меняет не подтверждение карты, а вебхук оператора (раздел ниже): между шагами 2 и 3 есть задержка, пополнение какое-то время остаётся `pending`.

## Контракт

### POST /top-ups
Заголовки: `Authorization: Bearer <access_token>`, `Idempotency-Key`.

| Поле | Тип | Обязательное | Описание |
|---|---|---|---|
| `Idempotency-Key` (заголовок) | string, печатный ASCII без пробелов, 1–255 (`^[\x21-\x7e]{1,255}$`) | да | ключ попытки; свой у каждого покупателя |
| `amount` | string | да | сумма с точностью до цента: `"25.50"`, `"25.5"`, `"25"`; JSON-число и лишние поля — отказ |

Допустимо 1.00–10000.00 USD включительно. Шаблон строки: целая часть без ведущих нулей, до двух знаков после точки, без знака.

**Request:**
```json
{"amount": "25.50"}
```
**Response `201` (`TopUpCreatedOut`):**
```json
{
  "id": "0192f4a0-7c3e-7a10-8b2d-5e6f7a8b9c0d",
  "amount": "25.50",
  "currency": "USD",
  "status": "pending",
  "credited_via": null,
  "credited_at": null,
  "created_at": "2026-12-01T10:15:00Z",
  "payment_id": "0192f4a0-7c40-7b20-9c3e-6f7a8b9c0d1e",
  "client_secret": "<client_secret>"
}
```
Повтор с тем же ключом и той же суммой — тоже `201`, то же пополнение, заголовок `Idempotent-Replayed: true`; статус в ответе — текущий. Пока пополнение `pending`, `client_secret` приходит снова.

Если оператор отказал создать платёж (его 4xx), это ответ `201`, а не ошибка: `status: "failed"`, `payment_id: null`, `client_secret: null`, зачисления нет. Пользователю — «не удалось, попробуйте ещё раз» с новым `Idempotency-Key`: тот же ключ вернёт то же `failed`.

### GET /top-ups/{top_up_id}
Path: `top_up_id` — UUID. Ответ тот же `TopUpOut`, что в `201`, но без `payment_id` и `client_secret`.

**Response `200` (`TopUpOut`, зачислено):**
```json
{
  "id": "0192f4a0-7c3e-7a10-8b2d-5e6f7a8b9c0d",
  "amount": "25.50",
  "currency": "USD",
  "status": "succeeded",
  "credited_via": "webhook",
  "credited_at": "2026-12-01T10:15:08Z",
  "created_at": "2026-12-01T10:15:00Z"
}
```

| Поле | Тип | Описание |
|---|---|---|
| `status` | enum | `created` — записано, платёж у оператора не заведён (после `503 operator_unavailable`); `pending` — платёж ждёт оплаты; `succeeded` — баланс пополнен; `failed` — платёж отклонён или оператор отказал; `expired` — платёж не оплачен в срок. Три последних — финальные, статус больше не меняется |
| `credited_via` | `webhook` \| `reconciliation` \| null | чем зачислено; `null`, пока не `succeeded`. `reconciliation` — пополнение восстановила сверка, вебхук оператора не дошёл ([reconciliation.md](../reconciliation.md)) |
| `credited_at` | string (дата-время) \| null | момент зачисления; `null`, пока не `succeeded` |
| `payment_id`, `client_secret` | uuid \| null, string \| null | **только в ответе `POST`**; в `GET` полей нет. `client_secret` не хранится: его не получить позже, кроме повтора `POST` с тем же ключом, пока статус `pending`. `client_secret: null` — подтверждать нечего (финальное пополнение). `payment_id: null` — оператор отказал, платежа нет |

### GET /top-ups
Query: `limit` — integer 1..100, по умолчанию 20; `offset` — integer 0..2147483647, по умолчанию 0. Только свои пополнения, новые первыми.

**Response `200` (`TopUpPageOut`):**
```json
{
  "items": [
    {
      "id": "0192f4a0-7c3e-7a10-8b2d-5e6f7a8b9c0d",
      "amount": "25.50",
      "currency": "USD",
      "status": "pending",
      "credited_via": null,
      "credited_at": null,
      "created_at": "2026-12-01T10:15:00Z"
    }
  ],
  "total": 1,
  "limit": 20,
  "offset": 0
}
```
`offset >= total` — `200` и `items: []`. Элементы без `payment_id` и `client_secret`.

### POST /webhooks/operator (служебная)
Её вызывает оператор paymock, не браузер: тело — событие оператора (`payment.succeeded`, `payment.failed`, `payment.expired`), заголовок `Paymock-Signature` — подпись над сырым телом (устаревшая или неверная — отказ). Bearer не нужен.

Фронту важно одно: именно эта ручка переводит пополнение в `succeeded` / `failed` / `expired` и при `succeeded` зачисляет сумму на баланс. Подтверждение карты в paymock само баланс не меняет — до прихода события пополнение остаётся `pending`.

**Response `200`:**
```json
{"outcome": "applied"}
```
`outcome`: `applied` — событие применено; `duplicate` — такое событие уже принято; `late` — пополнение уже финальное, ничего не изменено; `rejected` — подпись верна, но событие не относится к пополнению shop (чужая ссылка, другая сумма или валюта, неизвестный тип). Любой из четырёх — `200`, оператор повторять не должен. Неверная подпись — `400 webhook_signature_invalid`; `503 busy` оператор повторит сам.

## Ошибки
Тело: `{"code": "...", "message": "...", "extra": {}}`; ветвиться по `code`.

| Условие | HTTP | `code` |
|---|---|---|
| Нет заголовка `Authorization` | 401 | `token_missing` |
| Негодный / истёкший токен | 401 | `token_invalid` / `token_expired` |
| Учётная запись заблокирована или удалена | 401 | `user_revoked` |
| Недоступен список отзывов токенов (+ `Retry-After`) | 503 | `unavailable` |
| `POST`: нет `Idempotency-Key` или он вне шаблона; `amount` — не строка, не по шаблону (`"25.555"`, `"-5"`, `"025"`), лишнее поле; `GET`: `top_up_id` не UUID, `limit`/`offset` вне границ | 422 | `validation_failed` (`extra.errors[]` с `loc`, `msg`, `type`) |
| Сумма вне 1.00–10000.00 | 422 | `top_up_amount_out_of_range` (`extra`: `{"amount": "0.99", "min": "1.00", "max": "10000.00"}`) |
| Тот же ключ, другая сумма | 409 | `idempotency_key_reused` (`extra.idempotency_key`) |
| Оператор не ответил или не может принять запрос (+ `Retry-After`, секунды) | 503 | `operator_unavailable` |
| Объект занят параллельным запросом (+ `Retry-After`) | 503 | `busy` |
| Пополнение чужое или не существует (`GET /{id}`) | 404 | `top_up_not_found` (`extra.top_up_id`) |
| Вебхук: подпись отсутствует, неверна или устарела | 400 | `webhook_signature_invalid` |

`operator_unavailable`: платёж не создан, пополнение остаётся `created`, ничего не потеряно; повтор с тем же `Idempotency-Key` безопасен. `busy`: повтор того же запроса. Ошибки подтверждения карты (`payment_not_found`, `payment_status_conflict`, `payment_expired` — `409`/`404`, `card_not_supported` — `422`) принадлежат paymock; отказ карты — ответ `200` со статусом платежа `failed`, не ошибка.

## Ограничения
- Push нет: статус узнаётся только опросом `GET /top-ups/{id}`; интервал выбирает клиент. Срок оплаты платежа у оператора ограничен, неоплаченный платёж приходит как `expired`.
- Пополнение `created` без платежа само не уходит: уборки нет, оно остаётся `created`. Платёж для него создаст повтор `POST` с тем же ключом и суммой.
- `client_secret` отдаётся только в `POST` и пока пополнение `pending`; в `GET`, в списке и у финального пополнения его нет.
- Деньги — строки с двумя знаками (`"25.50"`), валюта одна — `USD`; в списке нет фильтров и сортировки, порядок фиксирован (новые первыми).
- Ключ идемпотентности действует в пределах покупателя; другой покупатель с тем же ключом получит своё пополнение.
- Код `409 idempotency_key_reused` на повтор ключа с другим телом — конвенция проекта (так же у paymock и уже во фронте, `frontend/src/api/errors.ts`). IETF draft-ietf-httpapi-idempotency-key-header-09 § 2.7 советует `422`; расхождение известно и принято.
- OpenAPI shop растёт без breaking: старые ручки и поля не менялись.
- До подфазы 5.3 фронт эти ручки использовать не обязан: страница `/top-up` работает по dev-пути платежа (D-0029, `docs/frontend.md`).
