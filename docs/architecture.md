# Архитектура payrecon

Каркас: какие сервисы есть, из каких процессов они состоят, как их запустить. Доменная модель и потоки
появляются в следующих разделах по мере реализации.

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
| `api` | `python -m <svc> api` | HTTP API сервиса на порту 8000 внутри контейнера |
| миграции | `alembic -c /app/alembic.ini upgrade head` | одноразовый процесс: схема сервиса и её ревизии, затем выход с кодом 0 |

Пока у сервисов есть только роль `api`. Фоновые роли (`worker`, `scheduler`) появятся вместе с первой задачей,
которой они нужны.

```
                 ┌─────────────┐
                 │ postgres 18 │◀──────────────┬───────────────┬──────────────┐
                 └─────────────┘               │               │              │
                        ▲                      │               │              │
         migrate-shop ──┘ (схема shop)   shop-api :8000   paymock-api :8001   │
         migrate-paymock ─────────────────────────────────────────────────────┘ (схема paymock)

                 ┌────────────────┐
                 │ nats JetStream │  брокер для фоновых ролей; API его не использует
                 └────────────────┘
```

Обе миграции идут параллельно в одну БД: у каждой своя схема и свой advisory-лок `alembic:<schema>`. Таблица
`alembic_version` лежит в схеме сервиса.

## Health

| Путь | Ответ |
|---|---|
| `GET /api/<svc>/health` | 200 `{"status":"ok"}`: процесс жив |
| `GET /api/<svc>/ready` | 200 `{"status":"ready","failed":[]}`, если доступен PostgreSQL; иначе 503 `{"status":"unavailable","failed":["postgres"]}` |

OpenAPI — `/api/<svc>/openapi.json`, Swagger UI — `/api/<svc>/docs`.

## Порты dev-окружения

| Сервис compose | Порт на хосте |
|---|---|
| `postgres` | 5432 |
| `nats` | 4222 (клиенты), 8222 (мониторинг) |
| `shop-api` | 8000 |
| `paymock-api` | 8001 |

## Запуск

```bash
docker compose up -d --build --wait   # postgres, nats, миграции обеих схем, оба API (ждёт healthcheck)
curl localhost:8000/api/shop/ready
curl localhost:8001/api/paymock/ready
docker compose down                   # тома pgdata и natsdata остаются; -v удаляет данные
```

`.env` не нужен: у переменных есть значения по умолчанию прямо в `docker-compose.yml`, а `.env.example`
перечисляет их на случай переопределения.

## Проверки кода

Локально и в GitHub Actions (`.github/workflows/gates.yml`) выполняются одни и те же команды:

```bash
uv sync --all-packages
uv run ruff check --no-fix .
uv run ruff format --check .
uv run pyright -p pyproject.toml
uv run lint-imports
```

Acceptance против запущенного compose и порядок всех проверок — [testing.md](testing.md).
