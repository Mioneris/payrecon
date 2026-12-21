---
paths:
  - "packages/kit/src/kit/pagination.py"
  - "packages/kit/src/kit/http/paging.py"
  - "services/*/src/*/presentation/http/**"
  - "services/*/src/*/application/ports.py"
  - "services/*/src/*/application/use_cases/queries.py"
  - "services/*/src/*/infrastructure/queries.py"
---

# Пагинация — единый limit/offset

Перекрывает канон центра `~/.claude/architecture/canon/stacks/fastapi-async/http-api.md` § «Пагинация» («только
курсорная») до `/arch-update` с донором payrecon ([D-0018](../../decisions/D-0018-offset-pagination-sync-feed.md)).

- **Один формат во всех сервисах:**
  - запрос: `limit` от 1 до 100, по умолчанию 20; `offset` не меньше 0, по умолчанию 0; иное — `validation_failed`;
  - ответ: `{items, total, limit, offset}`; `total` считает отдельный метод query-порта с теми же условиями без
    `LIMIT/OFFSET`;
  - порядок стабильный: ключ сортировки, при равенстве — `id`; выборка со смещением без порядка не делается;
  - примитивы берутся из кита (`kit.pagination`, `kit.http.paging`), своих в сервисе нет.
- **Лента, которую потребитель читает при параллельной записи и не вправе потерять строку** (лента событий оператора
  для сверки, [D-0017](../../decisions/D-0017-paymock-event-feed-offset.md)), использует тот же формат, если у неё есть два свойства:
  - строки только добавляются, не удаляются и не меняются;
  - порядок совпадает с порядком commit (`seq` под транзакционной advisory-блокировкой ленты).

  Потребитель хранит смещение, перекрытие — `offset − K`. Без этих свойств такая лента на offset не заводится —
  сначала решение.
- Курсорных списков (`CursorPage`, `cursor`, `next_cursor`, `invalid_cursor`) в новом коде нет. Старые переводятся
  на offset (3.1).
