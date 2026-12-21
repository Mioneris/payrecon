> Снимок для `workflow/`. Пути `.claude/…` — локальная база знаний проекта (опубликованные копии: `workflow/decisions/`, `workflow/roadmap.md`, `workflow/evidence.md`, `workflow/agent-instructions/`); `~/.claude/…` — локальный центр владельца, не публикуется. `[[D-NNNN]]` заменены ссылками.

# Реестр решений

Генерируется `python3 ~/.claude/knowledge/kb.py index`, руками не правится. Формат — `~/.claude/knowledge/canon/core/records.md` § «Решение».
Следующий номер: **D-0046**. действует: 43 · заменено: 2 · отменено: 0.

| ID | Дата | Суть | Статус | Области | Правила |
|---|---|---|---|---|---|
| [D-0001](D-0001-main-only-branch-model.md) | 2026-12-21 | Только main: ветки задач вливаются прямо в main | действует | git |  |
| [D-0002](D-0002-task-frame-time-and-prior-tooling.md) | 2026-12-21 | Рамки задания: 8–16 часов от получения, свои заготовки допустимы | действует | delivery |  |
| [D-0003](D-0003-payment-operator-mock-service.md) | 2026-12-21 | Платёжный оператор — мок отдельным сервисом | заменено D-0009 | operator, payments |  |
| [D-0004](D-0004-canon-infra-nats-taskiq.md) | 2026-12-21 | Инфраструктура по канону: Postgres + NATS/Taskiq | действует | infrastructure, reconciliation |  |
| [D-0005](D-0005-demo-login-kit-jwt.md) | 2026-12-21 | Покупатель входит demo-входом с JWT кита | действует | auth |  |
| [D-0006](D-0006-react-vite-spa.md) | 2026-12-21 | Интерфейс — React/Vite SPA | действует | frontend |  |
| [D-0007](D-0007-acceptance-suite-in-repo.md) | 2026-12-21 | Проверки для проверяющего — tests/acceptance в репо, qa/ локально | действует | testing, delivery |  |
| [D-0008](D-0008-catalog-seed-orders.md) | 2026-12-21 | Заказ создаётся покупателем из каталога-сида, цену назначает сервер | действует | orders |  |
| [D-0009](D-0009-embedded-payment-form-mock.md) | 2026-12-21 | Платёжная форма встроена в страницу магазина, оператор — мок | действует | operator, payments, frontend |  |
| [D-0010](D-0010-payment-page-status-expiry.md) | 2026-12-21 | Платёжная страница: два уровня статуса, истечение брошенного платежа, карта через форму SPA | действует | payments, operator, frontend |  |
| [D-0011](D-0011-migrate-check-deferred.md) | 2026-12-21 | migrate-check в 1.2 не обязателен — первая таблица в 2.1 | действует | testing, delivery |  |
| [D-0012](D-0012-verify-deferred-1-2.md) | 2026-12-21 | Слияние 1.2 без make verify — verify с первого сьюта 2.1 | действует | testing, delivery |  |
| [D-0013](D-0013-demo-login-ephemeral-key.md) | 2026-12-21 | Ключ подписи demo-входа генерируется в памяти api | действует | auth |  |
| [D-0014](D-0014-empty-cursor-first-page.md) | 2026-12-21 | Пустой курсор — первая страница | заменено D-0018 | api |  |
| [D-0015](D-0015-ledger-signed-amount.md) | 2026-12-21 | Сумма проводки в ленте — со знаком | действует | ledger, api |  |
| [D-0016](D-0016-sessions-export-masked-in-repo.md) | 2026-12-21 | Экспорт сессий — в публичном репо, третьи лица маскируются метками | действует | delivery |  |
| [D-0017](D-0017-paymock-event-feed-offset.md) | 2026-12-21 | Лента событий оператора — limit/offset вместо курсора кита | действует | operator, api, reconciliation |  |
| [D-0018](D-0018-offset-pagination-sync-feed.md) | 2026-12-21 | Пагинация — единый limit/offset, включая ленту сверки | действует | api, architecture |  |
| [D-0019](D-0019-curated-workflow-publication.md) | 2026-12-21 | Сдача — корень для ревьюера, workflow/ — отобранный процесс работы с агентами | действует | delivery |  |
| [D-0020](D-0020-parallel-lanes-and-cuts.md) | 2026-12-21 | Параллельные дорожки реализации и сокращения объёма | действует | delivery, testing |  |
| [D-0021](D-0021-sessions-via-new-session.md) | 2026-12-21 | Переходы между сессиями — только через /new-session | действует | delivery |  |
| [D-0022](D-0022-lane-c-compose-isolation.md) | 2026-12-21 | Стенд дорожки C: теги образов и paymock с коротким сроком | действует | testing, delivery |  |
| [D-0023](D-0023-acceptance-customers-via-sql.md) | 2026-12-21 | Покупатели acceptance и нагрузки — SQL через psycopg в контейнере набора | действует | testing |  |
| [D-0024](D-0024-paymock-delivery-polling.md) | 2026-12-21 | Доставка вебхуков и истечение платежа в paymock — опрос таблиц, без outbox и schedule_once | действует | operator, infrastructure, payments |  |
| [D-0025](D-0025-paymock-panel-merchant-key.md) | 2026-12-21 | Панель сбоев paymock — по ключу магазина Bearer | действует | operator, api, frontend |  |
| [D-0026](D-0026-manual-redelivery-bypasses-faults.md) | 2026-12-21 | Ручная повторная доставка вебхука — мимо правил сбоев | действует | operator |  |
| [D-0027](D-0027-spa-pay-success-deferred.md) | 2026-12-21 | Успешная оплата в SPA проверяется вживую в 5.3, а не в 5.1 | действует | frontend, delivery |  |
| [D-0028](D-0028-lane-b-own-stand.md) | 2026-12-21 | Стенд дорожки B — свой compose-проект payrecon-lane-b | действует | delivery, frontend |  |
| [D-0029](D-0029-spa-ledger-rows-deferred.md) | 2026-12-21 | Строки ленты в истории SPA проверяются вживую с 4.1, а не в 5.2 | действует | frontend, delivery |  |
| [D-0030](D-0030-webhook-inbox-journal.md) | 2026-12-21 | Приём вебхука оператора: дедупликация inbox кита, журнал — строка на приём | действует | payments, operator, infrastructure |  |
| [D-0031](D-0031-client-secret-not-stored.md) | 2026-12-21 | client_secret платежа не хранится в shop: на повторе — запрос к оператору | действует | payments, operator, security |  |
| [D-0032](D-0032-top-up-amount-limits.md) | 2026-12-21 | Пределы суммы пополнения: 1.00–10 000.00 USD | действует | payments, product |  |
| [D-0033](D-0033-shop-reconciliation-panel-key.md) | 2026-12-21 | Ручки сверки shop — по ключу панели Bearer | действует | reconciliation, api, frontend |  |
| [D-0034](D-0034-manual-reconciliation-sync-no-grace.md) | 2026-12-21 | Ручная сверка — синхронно в api, без окна свежести | действует | reconciliation, api, payments |  |
| [D-0035](D-0035-shop-outage-via-webhook-sink.md) | 2026-12-21 | Рестарт магазина во время доставки в 4.2 — недоступностью заглушки стенда | действует | testing, reconciliation |  |
| [D-0036](D-0036-agents-role-sessions-vs-subagents.md) | 2026-12-21 | Роль агентов: реализация в сессиях, субагенты — разведка | действует | delivery |  |
| [D-0037](D-0037-finish-acceleration-lane-d-docs-parallel.md) | 2026-12-21 | Ускорение финала: дорожка D сейчас, 7.1 параллельно 5.3 и 6.2 | действует | delivery |  |
| [D-0038](D-0038-hq-auto-acceptance-plan-without-investigate.md) | 2026-12-21 | Автоприёмка штабом и /plan без /investigate в финале | действует | delivery |  |
| [D-0039](D-0039-sessions-export-scope.md) | 2026-12-21 | Экспорт сессий: только каталоги проекта, адресат задания не маскируется | действует | delivery |  |
| [D-0040](D-0040-spa-panel-keys-on-proxy.md) | 2026-12-21 | Ключи панелей SPA подставляет прокси Vite и nginx | действует | frontend, api, delivery |  |
| [D-0041](D-0041-acceptance-real-shop-restart.md) | 2026-12-22 | Рестарт магазина во время доставки — настоящий, скриптом хоста в одной команде | действует | testing, delivery |  |
| [D-0042](D-0042-load-burst-ladder-nothing-lost.md) | 2026-12-22 | R8 «держит всплески» — лесенка 10/50/150, ничего не потеряно, p95 — гейт только в пределах ёмкости | действует | testing, load |  |
| [D-0043](D-0043-api-workers-shared-signing-key.md) | 2026-12-22 | Несколько воркеров API и общий ключ подписи demo-входа | действует | shop, paymock, delivery |  |
| [D-0044](D-0044-load-generator-go-hybrid.md) | 2026-12-22 | Генератор нагрузки — гибрид: цикл на Go, подготовка и проверки на Python | действует | testing, load |  |
| [D-0045](D-0045-statement-timeout-busy-and-mock-feed-ceiling.md) | 2026-12-22 | 57014 → 503 busy; потолок ленты paymock — в документацию | действует | shop, paymock, delivery |  |
