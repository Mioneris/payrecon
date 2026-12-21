# Как запустить проверки

## Acceptance — нужен только Docker

`tests/acceptance` проверяет систему снаружи, как чёрный ящик: шлёт HTTP-запросы к запущенному dev-compose. Python и `uv`
на хосте не нужны, тесты идут в своём контейнере.

```bash
docker compose up -d --build --wait                       # postgres, nats, миграции, оба API; ждёт healthcheck
docker compose --profile acceptance run --rm acceptance   # прогон: pytest -q, код возврата — итог
docker compose down
```

- Сервис `acceptance` стоит в профиле `acceptance`, поэтому обычный `docker compose up` его не запускает.
- Тесты не входят в образ, они монтируются томом. Чтобы получить свежие тесты, пересобирать ничего не надо. Пересборка
  (`run --build`) нужна только после правки `tests/acceptance/requirements.txt` или `Dockerfile`.
- Адреса сервисов задаются переменными `SHOP_URL` и `PAYMOCK_URL` в `docker-compose.yml`. Если адреса нет или сервис
  недоступен, тест падает, а не пропускается.

Сейчас это smoke-проверка: `GET /api/<svc>/health` и `/ready` у `shop` и `paymock`. Сценарии появятся вместе с поведением.

## Гейты кода

Нужны Python 3.14 и `uv`. Те же команды выполняет CI (`.github/workflows/gates.yml`), список —
[architecture.md § Проверки кода](architecture.md#проверки-кода).

## `qa/` — локальный слой разработки

Каталог `qa/` и `GNUmakefile` в git не входят. Это слой разработки: изолированный стенд с настоящими миграциями и тесты
по контракту центра тестирования автора. У проверяющего этих файлов нет, и для проверки они не нужны. Для проверки
хватает acceptance и гейтов выше.
