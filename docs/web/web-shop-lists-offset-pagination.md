# API: списки shop переведены с курсора на limit/offset (breaking)

**Ручки:** `GET /api/shop/v1/demo/customers` · `GET /api/shop/v1/products` · `GET /api/shop/v1/orders` · `GET /api/shop/v1/account/ledger` · **Кто:** SPA магазина (`web`); первые две — без токена, остальные — покупатель с `Authorization: Bearer <access_token>` · **Исходный документ:** `docs/architecture.md` § «shop», § «Списки»
**Swagger:** `/api/shop/docs`

## Что изменилось

| | Было | Стало |
|---|---|---|
| Query | `limit` 1..100 (20), `cursor` (строка) | `limit` 1..100 (20), `offset` 0..2147483647 (0) |
| Ответ | `{items, next_cursor}` | `{items, total, limit, offset}` |
| Последняя страница | `next_cursor: null` | `offset + limit >= total` (вычисляет клиент) |
| Вне диапазона / не целое | `limit` — 422 `validation_failed` | `limit` и `offset` — 422 `validation_failed` |
| Негодный курсор | 422 `invalid_cursor` | кода нет; `cursor` не объявлен и игнорируется |

Пути, форма элементов (`CustomerOut`, `ProductOut`, `OrderOut`, `LedgerEntryOut`) и доступ не менялись.

## Семантика

- `total` — число строк в области видимости запроса: у `/demo/customers` и `/products` — вся таблица, у `/orders` и `/account/ledger` — только строки самого покупателя (чужие в счёт не идут).
- `limit` и `offset` в ответе — эхо запроса (после подстановки умолчаний), не пересчитанные значения.
- `offset >= total` — не ошибка: 200 и `items: []`. Нет счёта или проводок у покупателя — `total: 0`, `items: []`.
- Порядок: `/demo/customers`, `/products` — по `id` по возрастанию; `/orders`, `/account/ledger` — по `id` по убыванию (новые первыми).
- `cursor` в запросе не даёт ничего: параметр отбрасывается, возвращается первая страница (`offset` по умолчанию 0).

## Контракт

Query всех четырёх ручек:

| Поле | Тип | Обязательное | Описание |
|---|---|---|---|
| `limit` | integer, 1..100 | нет, по умолчанию 20 | размер страницы |
| `offset` | integer, 0..2147483647 | нет, по умолчанию 0 | сколько строк пропустить |

**Request:** `GET /api/shop/v1/orders?limit=2&offset=2` + `Authorization: Bearer <access_token>`

**Response `200` (`OrderPageOut`):**
```json
{
  "items": [
    {
      "id": "0192f4a0-7c3e-7a10-8b2d-5e6f7a8b9c0d",
      "product_id": "0192f4a0-1111-7000-8000-000000000001",
      "amount": "80.00",
      "status": "paid",
      "created_at": "2026-12-01T10:15:00Z",
      "paid_at": "2026-12-01T10:16:30Z"
    },
    {
      "id": "0192f4a0-6b2d-7a10-8b2d-5e6f7a8b9c0c",
      "product_id": "0192f4a0-1111-7000-8000-000000000002",
      "amount": "15.00",
      "status": "unpaid",
      "created_at": "2026-12-01T10:10:00Z",
      "paid_at": null
    }
  ],
  "total": 5,
  "limit": 2,
  "offset": 2
}
```

**Response `200` (`LedgerEntryPageOut`)**, `GET /api/shop/v1/account/ledger?limit=1`:
```json
{
  "items": [
    {
      "id": "0192f4a0-8d4f-7a10-8b2d-5e6f7a8b9c0e",
      "kind": "order_debit",
      "amount": "-80.00",
      "balance_after": "20.00",
      "order_id": "0192f4a0-7c3e-7a10-8b2d-5e6f7a8b9c0d",
      "top_up_id": null,
      "created_at": "2026-12-01T10:16:30Z"
    }
  ],
  "total": 2,
  "limit": 1,
  "offset": 0
}
```
`kind` — `order_debit` | `topup_credit`; `amount` со знаком; ровно одна из ссылок `order_id` / `top_up_id` заполнена по `kind`.

Тело страницы `/demo/customers` — `{items: [{id, name}], total, limit, offset}` (`CustomerPageOut`), `/products` — `{items: [{id, sku, title, price}], total, limit, offset}` (`ProductPageOut`); деньги — строка с двумя знаками (`"120.50"`).

## Ошибки

Тело ошибки: `{"code": "...", "message": "...", "extra": {}}`; ветвиться по `code`.

| Условие | HTTP | `code` | Новое / изменилось |
|---|---|---|---|
| `limit` не 1..100 или `offset` не 0..2147483647, либо не целое (`limit=abc`, `offset=-1`) | 422 | `validation_failed` (`extra.errors[]` с `loc`, `msg`, `type`) | `offset` добавлен |
| Негодный `cursor` | — | `invalid_cursor` больше не возвращается | удалён |
| `/orders`, `/account/ledger`: нет заголовка | 401 | `token_missing` | без изменений |
| то же: негодный токен / истёкший | 401 | `token_invalid` / `token_expired` | без изменений |
| то же: учётная запись заблокирована или удалена | 401 | `user_revoked` | без изменений |
| то же: недоступен список отзывов токенов | 503 | `unavailable` (+ `Retry-After`) | без изменений |

## Что фронту исправить

- Убрать `cursor` и `next_cursor` из клиента и типов; хранить `offset` (шаг — `limit`).
- Есть ли следующая страница: `offset + items.length < total`. Число страниц: `ceil(total / limit)`.- Удалить обработку `invalid_cursor`; добавить `offset` в ветку `validation_failed`.
- Окна обратной совместимости нет: `next_cursor` из ответа пропал. Внешних потребителей до SPA (подфаза 5.1) не было, порядок выкатки не требуется.

## Ограничения

- Страница и `total` читаются двумя запросами без общей транзакции: при параллельной записи `total` может отличаться от фактического числа строк на одну; в списках «новые первыми» (`/orders`, `/account/ledger`) вставка новой строки сдвигает следующие страницы — на стыке страниц строка может прийти дважды. Для экрана это допустимо: перезапросите страницу при смене `total` либо дедуплицируйте по `id`.
- Список «новые первыми» с `offset` читать с первой страницы заново после собственного действия покупателя (создание заказа, оплата) — а не продолжать по старому `offset`.
- Фильтров и сортировки по выбору клиента нет; порядок фиксирован.
