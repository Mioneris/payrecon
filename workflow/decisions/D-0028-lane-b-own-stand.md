---
id: D-0028
title: Стенд дорожки B — свой compose-проект payrecon-lane-b
date: 2026-12-21
status: active
replaced_by: null
decided_by: owner
areas: [delivery, frontend]
rules: []
affects: []
resolve: null
immutable: false
---
# D-0028 Стенд дорожки B — свой compose-проект payrecon-lane-b

## Контекст

По [D-0020](D-0020-parallel-lanes-and-cuts.md) дорожка B для разработки SPA ходит в dev-compose основного каталога. На старте 5.1 (2026-12-21) этот
стенд не поднят. В `docker-compose.yml` жёстко заданы теги образов `payrecon-shop:dev` и `payrecon-paymock:dev`
(`docker-compose.yml:16-27`) и порты 5432, 8000, 8001 (`:50-51,83-84,103-104`). Владелец этого стенда — дорожка A.
Когда она пересоберёт его под 3.2, фронт окажется на незавершённом коде с новыми миграциями. Если же стенд поднимет
дорожка B, она запустит чужой стенд. Брифинг — `.claude/briefing-spa-core.md` § «Доступы».

## Решение

- Дорожка B поднимает свой проект compose из worktree:
  `docker compose -p payrecon-lane-b -f docker-compose.yml -f docker-compose.local.yml up -d --build --wait`.
- `docker-compose.local.yml` лежит в корне worktree. Корневой `.gitignore` уже его исключает, в git файл не идёт. В нём
  только переопределения:
  - теги образов `payrecon-shop:lane-b` и `payrecon-paymock:lane-b`;
  - порты: `postgres` — `15491`, `shop-api` — `18491`, `paymock-api` — `18492` (`!override`); у `nats` портов
    наружу нет (`!reset []`).
- Слияние файлов проверено командой `docker compose … config` (Compose v5.8.1).
- Прокси Vite берёт цели из `frontend/.env.local` (`SHOP_API_URL`, `PAYMOCK_API_URL`). По умолчанию —
  `localhost:8000` и `localhost:8001`, то есть обычный dev-compose проверяющего.

## Отвергнуто

- Dev-compose основного каталога, как в [D-0020](D-0020-parallel-lanes-and-cuts.md): стенд общий с дорожкой A. Её пересборка под 3.2 переводит фронт
  на незавершённый код, а запуск стенда из дорожки B — вмешательство в стенд A.
- Правка `docker-compose.yml` (параметры портов и тегов): общий файл, дорожке B по [D-0020](D-0020-parallel-lanes-and-cuts.md) его трогать нельзя до
  последнего шага 5.2. Теги образов параметризует дорожка C ([D-0022](D-0022-lane-c-compose-isolation.md)).

## Последствия

- Строка [D-0020](D-0020-parallel-lanes-and-cuts.md) «Дорожка B ходит в dev-compose основного каталога через прокси Vite» уточняется: стенд дорожки B
  свой, код на нём — `origin/main` на момент сборки. Чтобы взять свежий бэкенд, пересобрать стенд после `git fetch`
  и переключения на `origin/main`.
- На машине работает ещё один Postgres. Порты 15491, 18491, 18492 не должны пересекаться со стендом `qa` (15481,
  18481, 18482) и с дорожкой C.
- Пока корневой `.dockerignore` не исключает `frontend/`, стенд лучше собирать до `npm install`: иначе
  `node_modules` уходит в контекст сборки. Исключение добавляет 5.2.

## История

- 2026-12-21 — выбрано владельцем окном в `/plan` 5.1 (рекомендация).
