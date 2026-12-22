> Снимок для `workflow/`. Пути `.claude/…` — локальная база знаний проекта (опубликованные копии: `workflow/decisions/`, `workflow/roadmap.md`, `workflow/evidence.md`, `workflow/agent-instructions/`); `~/.claude/…` — локальный центр владельца, не публикуется. `[[D-NNNN]]` заменены ссылками.

# Глобальный план payrecon

Единый план реализации тестового задания «Сверка платежей в реальном времени» (ТЗ — PDF
`Тестовое задание №1_agentic.pdf`, получено 2026-12-21 ~11:40; бюджет — [D-0002](decisions/D-0002-task-frame-time-and-prior-tooling.md)). Восемь фаз, четырнадцать
подфаз, строго по порядку. Подфаза — одна сессия-исследование и план (`/investigate` → `/plan`), затем реализация и
закрытие по шагам её scratchpad'а (`/continue`, при `red-first` — `/test red` перед ним, `/test` после).

## Как пользоваться

Роли: **штаб** — сессия глобального планирования (запускает подфазы, принимает их, ведёт этот файл); **реализатор** —
сессии подфазы (`/investigate` → `/plan` → реализация → закрытие). Статусы подфазы: `todo` → `done` (ставит
реализатор при закрытии) → `accepted` (штаб принял) или `returned` (штаб вернул с дефектами → снова `done` после
исправления).

1. Штаб берёт первую подфазу `todo`, у которой все зависимости `accepted`, иначе стоп.
2. Штаб по слову владельца открывает сессию подфазы сам: `/new-session` с промтом дословно. Цепочку сессий внутри
   подфазы (`/test red`, `/continue`, `/qa-transfer` → `/test`, исправление) реализаторы **сами открывают через
   `/new-session`**, промт владельцу для вставки не выдаётся ([D-0021](decisions/D-0021-sessions-via-new-session.md), `rules/sessions.md`).
3. Реализатор закрывает подфазу: ветка влита в `main` по `rules/git.md`, статус `done`, строка «Журнала фаз», база
   знаний закоммичена (`kb check` → `kb commit`).
4. Штаб принимает подфазу по § «Штаб: приёмка подфазы» и ставит `accepted` или `returned`.
5. Новый блокер — строка в `knowledge/open-issues.md` и в «Блокеры и вопросы» ниже; вилка владельца — окно и запись
   решения. План меняется только здесь: правка подфазы — строкой в «Журнале фаз» с причиной.

## Штаб: приёмка подфазы

Приёмка — проверка корректности закрытия **без повторных прогонов** тестов и гейтов, которые уже прогнал
реализатор: только чтение доказательств, git, файлов и состояния. Сомнение, которое снимается лишь прогоном, —
не прогон в штабе, а дефект «нет доказательства» и возврат.

| # | Проверка | Как (только чтение) |
|---|---|---|
| A1 | Статус и журнал | в «Порядок и статус» — `done`; строка «Журнала фаз» от реализатора |
| A2 | План подфазы закрыт | `python3 ~/.claude/pipeline/state.py get .claude/scratchpad-` + слаг подфазы: все шаги чеклиста `done`; «Issues» пуст или перенесён в `knowledge/open-issues.md` |
| A3 | Git | `git fetch`; в `origin/main` merge-коммит ветки подфазы (`--no-ff`); `git diff --stat` первого родителя и merge-коммита — только файлы Scope плана и docs; нет `.env`, ключей, дампов, `qa/`; сообщения — императив по-английски без трейлеров; ветка задачи на remote не запушена |
| A4 | CI | статус GitHub Actions merge-коммита: `curl -s "https://api.github.com/repos/Mioneris/payrecon/actions/runs?head_sha="` + sha (публичный репо, без токена) — `conclusion: success` |
| A5 | Доказательства тестов | `red-first`: `make qa-state` (только чтение `qa/.state`) — красный записан до кода, `red-check` и `verify` proven на отпечатке влитого дерева; раздел «Результат /test» scratchpad'а. `none`: вывод гейтов и проверок, записанный реализатором |
| A6 | Критерий «Готово» промта | каждый пункт — с якорем: `file:line`, тест, вывод команды из scratchpad'а или журнала; пункт без якоря — дефект |
| A7 | Документация | `knowledge/system.md`, `knowledge/glossary.md` дополнены; решения уровня `high` записаны; допущения — в § «Допущения»; фрагмент `docs/` в репо; `kb check` зелёный и закоммичен |
| A8 | Блокеры | закрытые подфазой B — отмечены в «Блокеры и вопросы» с итогом; новые — в `knowledge/open-issues.md` |

Вердикт штаба — строка «Журнала фаз»: `accepted` с одной строкой итога и строкой `knowledge/evidence.md` ([D-0019](decisions/D-0019-curated-workflow-publication.md)), либо `returned` со списком дефектов (номер
проверки, факт, якорь) и промтом исправительной сессии: та же подфаза, ветка `fix/` + слаг подфазы от `origin/main`,
только перечисленные дефекты, закрытие тем же порядком. Замечание, не блокирующее приёмку, — строкой в
`knowledge/open-issues.md` и подфазой-владельцем.

## Порядок и статус

| # | Подфаза | Зависит от | tdd | Статус |
|---|---|---|---|---|
| 1.1 | Каркас двух сервисов, dev-compose, CI | — | none | accepted |
| 1.2 | `/qa-install` и каркас acceptance | 1.1 | none | accepted |
| 2.1 | Покупатель, demo-вход, каталог, заказы | 1.2 | red-first | accepted |
| 2.2 | Счёт, леджер, оплата заказа из баланса | 2.1 | red-first | accepted |
| 3.1 | Оператор-мок: платежи, форма оплаты, список операций | 1.2 | red-first | accepted |
| 3.2 | Оператор-мок: вебхуки, доставка с повторами, панель сбоев | 3.1 | red-first | accepted |
| 4.1 | Пополнение end-to-end: инициация, статус, приём вебхука | 2.2, 3.2 | red-first | accepted |
| 4.2 | Сверка: периодическая и ручная, восстановленные, поздний вебхук | 4.1 | red-first | accepted |
| 5.1 | SPA: каркас, вход, каталог, заказы, форма карты — дорожка B | 3.1 | none |  accepted |
| 5.2 | SPA: история, контейнер, CI фронта — дорожка B | 5.1 | none | accepted |
| 5.3 | SPA: пополнение end-to-end, панели сверки и сбоев — дорожка B | 4.2, 5.2 | none | accepted |
| 6.1 | Acceptance: каркас, сценарии без пополнения, инструмент нагрузки — дорожка C | 3.1 | none | accepted |
| 6.2 | Acceptance: пополнение, R7, сверка, вебхуки, нагрузка — дорожка C | 4.2, 6.1 | none | accepted |
| 6.3 | Исправление: несколько воркеров API, общий ключ подписи ([D-0043](decisions/D-0043-api-workers-shared-signing-key.md)) | 4.2 | none | accepted |
| 6.4 | Исправление: 57014 → 503 busy ([D-0045](decisions/D-0045-statement-timeout-busy-and-mock-feed-ceiling.md)); промт — `scratchpad` штаба, суть — в решении | 6.3 | none | accepted |
| 7.1 | Документация сдачи — после 4.2, параллельно 5.3 и 6.2 ([D-0037](decisions/D-0037-finish-acceleration-lane-d-docs-parallel.md)) | 4.2; слияние — после 5.3, 6.2 | none | accepted |
| 8.1 | Workflow и экспорт сессий — подготовка дорожкой D сейчас, финал после 7.1 ([D-0037](decisions/D-0037-finish-acceleration-lane-d-docs-parallel.md)) | финал — 7.1 | none | accepted |
| 8.2 | Приёмка глазами рекрутера и передача | 8.1 | none | accepted |

Порядок строгий, даже где граф позволяет параллель (3.x не зависит от 2.x): одна ветка за раз, история `main`
читается по фазам ([D-0001](decisions/D-0001-main-only-branch-model.md)). Срок — [D-0002](decisions/D-0002-task-frame-time-and-prior-tooling.md), работа идёт агентами: оценок в человеко-часах нет; если окно
поджимает — резать внутри 5.x и 6.1 (вид, объём нагрузки), не обязательное поведение ТЗ.

```
1.1 → 1.2 → 2.1 → 2.2 → 3.1 ─┬→ A: 3.2 → 4.1 → 4.2 ─┬→ B: 5.3 ─┐
                             ├→ B: 5.1 → 5.2 ───────┼→ C: 6.2 ─┼→ слияние 7.1 → финал 8.1 → 8.2
                             ├→ C: 6.1 ─────────────┴→ A: 7.1 ─┘
                             └→ D: подготовка 8.1 (скрипты вне репо, пробный прогон) ──→ финал 8.1
```

Параллельные дорожки A, B, C, D после приёмки 3.1 — [D-0020](decisions/D-0020-parallel-lanes-and-cuts.md): где работает каждая, что не трогает, как вливается
в `main`; правило «одна ветка за раз» ([D-0001](decisions/D-0001-main-only-branch-model.md)) для них не действует до закрытия 5.3 и 6.2.

## Сквозные правила (каждая подфаза)

- **Источник фактов** — этот файл, решения `knowledge/decisions/`, канон центра архитектуры
  (`~/.claude/architecture/canon/INDEX.md` → файлы ситуации; новый сервис — `core/architecture.md` § «Чеклист нового
  сервиса» и `core/lessons.md`), образцы `~/.claude/architecture/reference/{orders,stock}`.
- **Git** — `rules/git.md`: ветка `feat/<слаг подфазы>` от `origin/main`, фазовые коммиты только файлов Scope,
  слияние в `main` `--no-ff` и пуш; без трейлеров атрибуции. После пуша — статус Actions merge-коммита без `gh`:
  `curl -s "https://api.github.com/repos/Mioneris/payrecon/actions/runs?head_sha=<sha>"` → `conclusion: success`.
- **Гейты** до слияния: `ruff check --no-fix`, `ruff format --check`, `pyright -p pyproject.toml`, `lint-imports`;
  с 1.2 — `make verify` для подфаз `red-first`; фронт — сборка и линт (5.x).
- **Тесты** — `red-first` для подфаз, меняющих поведение бэкенда: S1 `/test red` в отдельной сессии, затем
  `/continue`, `/qa-transfer`, `/test`. Падающий тест не удаляется и не скипается.
- **Переходы между сессиями — только `/new-session`** ([D-0021](decisions/D-0021-sessions-via-new-session.md), `rules/sessions.md`): каждую следующую сессию
  цепочки открывает сама сессия командой `/new-session` с готовым промтом; промт владельцу не выдаётся, даже если
  команда велит «один промт и стоп»; конвейер не используется; развилка «здесь или в новой сессии» — окном.
- **Документация подфазы**: `knowledge/system.md` (части и механизмы, которые подфаза ввела), `knowledge/glossary.md`
  (новые термины), `D-NNNN` на каждое решение уровня `high`, строка «Журнала фаз»; в репо — фрагмент `docs/`
  (архитектура, допущения, эксплуатация) той части, что подфаза ввела. 7.1 собирает, а не пишет с нуля.
- **Допущения ТЗ** («где поведение не определено — выберите разумный вариант и зафиксируйте») — по мере принятия в
  «Допущения» ниже и в docs; 7.1 переносит их в сдаточный документ.
- **Пагинация** — `rules/pagination.md` ([D-0018](decisions/D-0018-offset-pagination-sync-feed.md)): единый limit/offset `{items, total, limit, offset}`, включая ленту
  сверки ([D-0017](decisions/D-0017-paymock-event-feed-offset.md): только добавление, `seq` в порядке commit); курсорных списков в новом коде нет.
- **Сокращения** ([D-0020](decisions/D-0020-parallel-lanes-and-cuts.md)): закрывающий `/test` в 3.2–4.2 — мутационное тестирование только домена и денежных
  use case'ов, fuzz и NOP — в полном объёме; 5.x — вид с полировкой, без графиков и фильтров, без тестов фронта.
- **Код** — английский, проза и docs — русский. Деньги — `numeric(18,2)`, валюта USD, одна на систему.
- **Объём** — только то, что в подфазе; всё сверх — строка в «Журнале фаз» или новая подфаза, не тихое расширение.

## Модель системы

### Сервисы и процессы ([D-0009](decisions/D-0009-embedded-payment-form-mock.md), [D-0004](decisions/D-0004-canon-infra-nats-taskiq.md))

| Сервис (пакет) | Роли процессов | Назначение |
|---|---|---|
| shop (`shop`) | `api`, `worker`, `scheduler` | магазин: покупатели, каталог, заказы, баланс, пополнения, приём вебхуков, сверка |
| paymock (`paymock`) | `api`, `worker`, `scheduler` | мок платёжного оператора: платежи, подтверждение картой из браузера, список операций, доставка вебхуков, панель сбоев |
| frontend | nginx со статикой SPA | интерфейс покупателя и демо-панели ([D-0006](decisions/D-0006-react-vite-spa.md)) |
| инфраструктура | PostgreSQL 18, NATS JetStream | одна БД, схема на сервис; брокер задач Taskiq |

Пакет оператора — `paymock`, не `operator`: имя занято модулем стандартной библиотеки. Связь shop ↔ paymock — только
HTTP: shop вызывает API оператора, оператор шлёт вебхуки в shop, браузер подтверждает платёж картой прямо в публичной
ручке оператора ([D-0009](decisions/D-0009-embedded-payment-form-mock.md)). NATS между сервисами не используется: оператор — внешняя система, связь с ним честно
моделируется HTTP. Межсхемных FK и общих таблиц нет.

### Сущности shop (схема `shop`)

| Сущность | Ключевые поля | Связи и инварианты |
|---|---|---|
| customer | id, name | сид demo-покупателей (2.1) |
| account | id, customer_id, currency, balance | 1:1 с customer; `CHECK balance >= 0`; горячая строка — `FOR NO KEY UPDATE` |
| product | id, sku, title, price | сид каталога, среди позиций товар за $80 ([D-0008](decisions/D-0008-catalog-seed-orders.md)) |
| order | id, customer_id, product_id, amount, status, paid_at | amount — снимок цены; `unpaid → paid` под блокировкой счёта |
| top_up | id, customer_id, idempotency_key, amount, status, operator_payment_id, credited_via, credited_at, created_at, updated_at; recovered_by_run_id (4.2) | `created → pending → succeeded / failed / expired`, `created` → финальный тоже ([D-0010](decisions/D-0010-payment-page-status-expiry.md)); `operator_payment_id` уникален; `(customer_id, idempotency_key)` уникален; `succeeded` ⇔ `credited_via` и `credited_at`; `credited_via = reconciliation` ⇔ `recovered_by_run_id` (4.2); `pending` держит платёж; пределы 1.00–10 000.00 ([D-0032](decisions/D-0032-top-up-amount-limits.md)) |
| ledger_entry | id, account_id, kind, amount, balance_after, top_up_id, order_id | неизменяемая лента; ровно одна ссылка; уникальность `top_up_id` и `order_id` — защита от двойного зачисления и списания |
| webhook_event | id, event_id, payment_id, type, signature_ok, outcome, received_at | журнал приёма — строка на каждый запрос; `event_id` — индекс, не уникален: однократность приёма держит inbox кита ([D-0030](decisions/D-0030-webhook-inbox-journal.md)); outcome — `applied`, `duplicate`, `late`, `rejected`; без подписи — только `rejected` |
| reconciliation_run | id, trigger, status, cursor_from, cursor_to, fetched, recovered, failure, started_at, finished_at | trigger — `schedule` или `manual`; status `running → succeeded / failed / abandoned`; живой — не больше одного (частичный уникальный индекс); `cursor_to` ⇔ `succeeded`, `failure` ⇔ `failed` |
| reconciliation_item | id, run_id, event_id, event_type, operator_payment_id, top_up_id, amount, action, created_at | action — `recovered`, `marked_failed`, `marked_expired`, `already_applied`, `unknown_payment`; `top_up_id` пуст ровно у `unknown_payment`; `(run_id, event_id)` уникален |
| reconciliation_cursor | singleton: позиция курсора оператора | двигается только успешным запуском |

Инварианты shop:
- **I1** баланс счёта = сумма его проводок ≥ 0 в любой момент;
- **I2** пополнение зачисляется не больше одного раза, каким бы путём ни пришло (вебхук, сверка, повтор, гонка);
- **I3** заказ списывается не больше одного раза; отказ по нехватке средств ничего не пишет;
- **I4** зачисление вебхуком и сверкой — одна и та же команда, отличается только `credited_via`.

### Сущности paymock (схема `paymock`)

| Сущность | Ключевые поля | Связи и инварианты |
|---|---|---|
| merchant | id, ключ API; с 3.2 — URL и секрет вебхука (`PAYMOCK_MERCHANT_WEBHOOK_URL`, `PAYMOCK_MERCHANT_WEBHOOK_SECRET`) | не таблица: один магазин в конфигурации `PAYMOCK_MERCHANT_*` (B14); ключ — `Authorization: Bearer`, сравнение по sha256 |
| payment | id, merchant_id, merchant_reference, idempotency_key, client_secret, amount, status, card_last4, failure_code, expires_at, created_at, updated_at, version | `requires_payment → succeeded / failed / expired` ([D-0010](decisions/D-0010-payment-page-status-expiry.md)); подтверждение финального платежа — отказ; `merchant_reference` = id top_up магазина; `(merchant_id, idempotency_key)` уникален — повтор создания отдаёт тот же платёж; карта согласована со статусом (CHECK) |
| event | id, payment_id, type, seq, created_at | `payment.succeeded`, `payment.failed`, `payment.expired`; полезная нагрузка вебхука; только вставка; `seq` — позиция в ленте сверки, берётся под advisory-блокировкой ленты в порядке commit ([D-0017](decisions/D-0017-paymock-event-feed-offset.md)) |
| webhook_delivery | id, event_id, trigger (`auto`/`manual`), fault, fault_rule_id, status, attempt, response_code, last_failure, next_attempt_at, delivered_at | `scheduled → delivered / failed`, `dropped` — сразу по правилу `drop`, без попыток; одна auto-доставка на событие в его транзакции; `next_attempt_at` — очередь диспетчера ([D-0024](decisions/D-0024-paymock-delivery-polling.md)); исход пишется, только если доставка ждёт ту же попытку; финальные статусы и связь статуса с `next_attempt_at`/`delivered_at` держат CHECK |
| fault_rule | id, mode, delay_s, remaining, event_type, payment_id, is_deleted | `deliver`, `drop`, `delay`; `delay_s` только у `delay` (1..3600), `remaining` 1..1000 или бессрочно; применяется самое специфичное (платёж выше типа), затем старшее; расход — в транзакции события под `FOR NO KEY UPDATE`; soft delete; ручная доставка правила не читает ([D-0026](decisions/D-0026-manual-redelivery-bypasses-faults.md)) |

### Ключевые потоки

1. **Пополнение**: SPA → shop `POST top-ups` (top_up `created`, commit) → shop → paymock `create payment` (после
   commit, ключ идемпотентности = id top_up) → top_up `pending`, SPA получает `client_secret` → покупатель вводит
   тестовую карту в форму **на странице магазина**, SPA подтверждает платёж прямо в публичной ручке paymock (данные
   карты в бэкенд магазина не попадают) → payment `succeeded` → event → доставка вебхука (Taskiq) → shop проверяет
   подпись, пишет webhook_event, зачисляет (I2, I4). Страница показывает **два уровня статуса** ([D-0010](decisions/D-0010-payment-page-status-expiry.md)): «у
   оператора» — ответ мока на подтверждение, «на балансе» — опрос статуса пополнения в магазине. Магазин при возврате
   покупателя у оператора сам не спрашивает. Не подтверждённый за срок платёж мок закрывает `expired` →
   `payment.expired` → пополнение `expired` вебхуком или сверкой.
2. **Сверка**: scheduler shop (`every`) или кнопка → тот же use case → лента событий paymock по смещению пачками ([D-0017](decisions/D-0017-paymock-event-feed-offset.md), [D-0018](decisions/D-0018-offset-pagination-sync-feed.md)) →
   для каждого финального платежа — та же команда зачисления / отказа / истечения → reconciliation_item → смещение вперёд.
3. **Поздний вебхук**: зачисление уже есть → no-op, webhook_event `late`, баланс не меняется.
4. **Оплата заказа**: блокировка строки счёта → проверка остатка → ledger_entry списания → баланс → order `paid`;
   параллельный второй запрос ждёт блокировку и получает отказ «недостаточно средств» (R7).

## Требования ТЗ → подфазы

| R | Требование | Где реализуется | Где доказывается |
|---|---|---|---|
| R1 | Своя платёжная страница: сумма, запуск, состояние | 4.1, 5.1 | qa 4.1; acceptance 6.1; приёмка 8.1 |
| R2 | Вебхук отражается на балансе без сверки | 3.2, 4.1 | qa 4.1; acceptance 6.2 |
| R3 | Сверка отдельно от вебхуков, оба канала у мока, видно восстановленное | 3.1, 4.2, 5.2 | qa 4.2; acceptance 6.1 |
| R4 | Поздний вебхук после сверки не меняет остаток | 4.2 | qa 4.2; acceptance 6.2 |
| R5 | Оплата из баланса, результат виден | 2.2, 5.1 | qa 2.2; acceptance 6.1 |
| R6 | История: остаток, статусы, что изменило баланс | 2.2, 4.1, 4.2, 5.2 | qa 2.2/4.x; приёмка 8.1 |
| R7 | $100, две параллельные оплаты по $80: одна принята, вторая отказ | 2.2 | qa 2.2; acceptance 6.1 — «одна проверка» сдачи ([D-0007](decisions/D-0007-acceptance-suite-in-repo.md)) |
| R8 | Выдерживает всплески нагрузки | 2.2, 4.1, 6.1 | лесенка 6.2 ([D-0042](decisions/D-0042-load-burst-ladder-nothing-lost.md), [D-0045](decisions/D-0045-statement-timeout-busy-and-mock-feed-ceiling.md)) |
| R9 | Сдача: README-запуск, решения и ограничения, экспорт сессий | 7.1, 8.1, 8.2 | приёмка 8.1 |

## Блокеры и вопросы

| # | Вопрос | Состояние | Где закрывается |
|---|---|---|---|
| B1 | Маскирование сведений о третьих лицах в экспорте; публичный GitHub и куда класть экспорт | решено [D-0016](decisions/D-0016-sessions-export-masked-in-repo.md) (ответ рекрутера): метки с сохранением порядка и контекста; экспорт — в публичном репо | 8.2 |
| B2 | `/qa-install` без сервиса невозможен | закрыт в 1.2: контракт по живым `shop` и `paymock` | 1.2 |
| B3 | Следы донора `identity` в `kit.auth` | закрыт в 2.1: докстринги и префикс ключа отзыва без `identity`, `NoRevocations` ([D-0005](decisions/D-0005-demo-login-kit-jwt.md)) | 2.1 |
| B4 | Проверки у проверяющего без центра тестирования | решено [D-0007](decisions/D-0007-acceptance-suite-in-repo.md) | 1.2, 6.1, 8.1 |
| B5 | Источник заказов | закрыт в 2.1: заказ из товара сида, сумма — цена каталога, клиент цену не передаёт ([D-0008](decisions/D-0008-catalog-seed-orders.md)) | 2.1 |
| B6 | Имя пакета оператора совпадает со stdlib `operator` | закрыт в 1.1: пакет и схема `paymock` | 1.1 |
| B7 | Лента сверки: по `seq` платежей или по ленте событий | закрыт в 3.1 ([D-0017](decisions/D-0017-paymock-event-feed-offset.md)): `GET /api/paymock/v1/events` — лента событий limit/offset в формате [D-0018](decisions/D-0018-offset-pagination-sync-feed.md), `seq` под advisory-блокировкой в порядке commit; без пропусков при параллельной записи — `qa/int/paymock/test_events_feed.py` | 3.1 |
| B8 | Семантика повторов вебхука (число, паузы) и окно сверки (интервал, перекрытие) | повторы закрыты в 3.2 допущением: 5 попыток, паузы 10 с / 1 мин / 5 мин / 30 мин, таймаут 5 с (соединение 2 с), успех — только 2xx, без редиректов и jitter (`paymock.domain.deliveries.RetrySchedule`); окно сверки закрыто в 4.2 допущением: интервал 60 с, окно свежести 10 с (только расписание, [D-0034](decisions/D-0034-manual-reconciliation-sync-no-grace.md)), перекрытие 100 событий, страница 100, ≤ 10 страниц за запуск, аренда 5 мин; очистка inbox — раз в 5 мин, 14 дней, пачка 1000 (`shop.bootstrap.settings.ReconciliationSettings`, `InboxSettings`; `docs/reconciliation.md` § Допущения) | 3.2, 4.2 |
| B9 | Версия Node и раздача SPA (nginx, прокси `/api`) | частично закрыт в 5.1: Node 22 (`engines >=22.22`, `.nvmrc`), npm и `package-lock.json`, прокси Vite одного origin к `/api/shop` и `/api/paymock`; раздача nginx — 5.2 | 5.1, 5.2 |
| B10 | Публичность ядра: кит и workflow существовали до задания | решено [D-0002](decisions/D-0002-task-frame-time-and-prior-tooling.md), строка в сдаточном документе | 7.1 |
| B11 | В рантайме кита нет HTTP-клиента (в lock только `httpx2` dev-группы), а исходящие вызовы нужны обоим сервисам | закрыт в 3.2: `httpx2` в рантайме кита, фабрика `kit.http.client.create_http_client` (без редиректов, корреляция из контекста); `aiohttp` отклонён — транзитивная зависимость taskiq | 3.2 (первым), 4.1 |
| B12 | Приёма и подписи вебхуков нет ни в каноне, ни в ките (канон знает только события NATS с inbox) | закрыт: подпись — 3.2 (`kit.webhooks`, `t=<unix>,v1=<hex HMAC-SHA256("{t}." + тело)>`, окно 300 с); приём, журнал и дедупликация — 4.1, правило проекта `rules/webhooks.md` ([D-0030](decisions/D-0030-webhook-inbox-journal.md)) | 3.2, 4.1 |
| B13 | Фронт вне канона архитектуры и центра тестирования | решено [D-0006](decisions/D-0006-react-vite-spa.md): проверки — сборка, линт, acceptance, приёмка 8.1 | 5.x |
| B14 | Мок оператора по канону — полноценный сервис со слоями: тяжелее, чем нужно заглушке | принято: единообразие и тестируемость важнее; упрощения в моке — строкой в его брифинге | 3.1 |

## Допущения (переносятся в сдаточный документ в 7.1)

- Одна валюта USD, суммы `numeric(18,2)`; пределы суммы пополнения — 1.00–10 000.00 включительно ([D-0032](decisions/D-0032-top-up-amount-limits.md)), вне —
  422 `top_up_amount_out_of_range`.
- Пополнение (4.1): `Idempotency-Key` обязателен, ключ свой у покупателя и хранится бессрочно; повтор с той же суммой —
  то же пополнение и платёж (`Idempotent-Replayed: true`), с другой — 409 `idempotency_key_reused`, как у `paymock`
  (IETF draft-ietf-httpapi-idempotency-key-header-09 § 2.7 советует 422 — расхождение принято: конвенция проекта и
  фронт уже знают 409). `client_secret` не хранится ([D-0031](decisions/D-0031-client-secret-not-stored.md)): на повторе магазин спрашивает платёж у оператора.
- Вызов оператора из магазина — таймаут 5 с, соединение 2 с (как доставка вебхуков, B8, не сверено); таймаут, сбой
  соединения, 5xx и 429 — 503 `operator_unavailable`, пополнение остаётся `created`, повтор с тем же ключом безопасен
  (ключ оператора — id пополнения); иной 4xx оператора — пополнение `failed` и лог `error`.
- Пополнение `created`, для которого оператор так и не создал платёж (сбой и покупатель не вернулся), остаётся
  `created`: уборки нет.
- Приём вебхука ([D-0030](decisions/D-0030-webhook-inbox-journal.md), `rules/webhooks.md`): неверная или нет подписи — 400 `webhook_signature_invalid`; подписанное,
  но непригодное — 200 `rejected`; событие по финальному пополнению — 200 `late`; повтор — 200 `duplicate`. Журнал
  растёт на каждый запрос, неподписанный спам ограничен лимитом тела (64 KiB) и перегрузкой; отметки inbox старше 14
  дней удаляет `shop-worker` (4.2).
- Сверка (4.2): числа B8 — допущение, не сверены; ручной запуск синхронный, ограничен 10 страницами ленты; ключ панели
  из env вместо аутентификации оператора панели — допущение демо ([D-0033](decisions/D-0033-shop-reconciliation-panel-key.md)); рестарт магазина во время доставки
  доказан настоящим рестартом `shop-api` в 6.2 (`tests/acceptance/run.sh`, [D-0041](decisions/D-0041-acceptance-real-shop-restart.md)).
- Оператор — мок ([D-0009](decisions/D-0009-embedded-payment-form-mock.md)); его семантика (статусы, `client_secret`, подпись HMAC, повторы, курсор) — описана как
  допущение. Реальной интеграции нет сознательно: нагрузку R8 через тестовый режим настоящего оператора не доказать.
  Порт оператора в shop повторяет форму PaymentIntents/Events — адаптер настоящего оператора встаёт за него; в
  сдаточном документе — «Путь к реальному оператору» (7.1).
- Вход — demo, без паролей ([D-0005](decisions/D-0005-demo-login-kit-jwt.md)): токен выдаётся любому покупателю сида. Ключ подписи генерируется в памяти
  `api` при старте ([D-0013](decisions/D-0013-demo-login-ephemeral-key.md)): ключей нет ни в репо, ни в окружении; рестарт `api` требует повторного входа, реплика
  `api` одна; отзыва токенов нет, токен живёт до `exp` (по умолчанию сутки).
- Каталог — сид без управления ([D-0008](decisions/D-0008-catalog-seed-orders.md)); заказ оплачивается целиком, частичной оплаты и возвратов нет.
- Возвраты, chargeback и отмена успешного пополнения оператором — вне объёма.
- Неподтверждённый платёж истекает у оператора через 30 минут (`PAYMOCK_PAYMENT_TTL_S=1800`, [D-0010](decisions/D-0010-payment-page-status-expiry.md)); граница
  включительная; переход в `expired` делает сверка истечения `paymock` раз в 2 с ([D-0024](decisions/D-0024-paymock-delivery-polling.md), без таймера): платёж
  истекает не позже срока + ~2 с; подтверждение после срока — 409 `payment_expired` и до, и после сверки.
- Вебхук оператора ([D-0024](decisions/D-0024-paymock-delivery-polling.md), B8, B12): тело — элемент ленты `GET /events`, заголовки `Paymock-Event-Id` и
  `Paymock-Signature` (формат по образцу `Stripe-Signature`, с первоисточником не сверен); повторы — 5 попыток с
  паузами 10 с / 1 мин / 5 мин / 30 мин, затем `failed`; доставка — не чаще раза в секунду диспетчера (минимум taskiq),
  потерянная передача воркеру ждёт аренду (таймауты + 30 с). Панель сбоев — по ключу магазина ([D-0025](decisions/D-0025-paymock-panel-merchant-key.md)), ручная
  доставка — мимо правил ([D-0026](decisions/D-0026-manual-redelivery-bypasses-faults.md)); повтор события получателю — штатный дубль, дедупликация по `event_id` — 4.1.
- Ключ идемпотентности создания платежа хранится бессрочно; повтор с теми же параметрами отдаёт платёж в текущем
  состоянии (у Stripe — 24 ч и исходный ответ). Мок принимает три тестовые карты Stripe: `4242…` — успех,
  `4000000000000002` — `card_declined`, `4000000000009995` — `insufficient_funds`; другой номер — `card_not_supported`.
- Номер карты вводится в форму SPA магазина и уходит прямо в мок; мок принимает только тестовые номера. В проде поле
  карты — iframe оператора (ограничение PCI, [D-0010](decisions/D-0010-payment-page-status-expiry.md)).
- Demo-JWT во фронте хранится в `sessionStorage` вкладки: переживает перезагрузку, у вкладки своя сессия, «Выход» —
  локальная очистка (ручки logout нет). Платёж до 5.3 создаёт dev-маршрут прокси Vite с ключом магазина, только в
  `npm run dev` (5.1).

## Фазы и промты

Каждый промт вставляется в новую сессию в корне репо как есть. Промт самодостаточен для старта: суть подфазы с
сущностями и правилами, что уже есть на входе (закрытые подфазы и их scratchpad), список «Читать — только это» —
разделы этого плана, файлы решений, канон и образцы центра архитектуры, код и кит — только то, что нужно этой
подфазе; что выяснить, что не входит, критерий готовности, параметры `/plan` (слаг брифинга и плана, ветка, tdd, риск)
и правила закрытия. Плейсхолдеров нет: пути абсолютные или от корня репо, слаги фиксированы — scratchpad прошлой
подфазы находится по имени `.claude/scratchpad-` + её слаг. Сессия делает `/investigate`, по брифингу без открытых
вопросов — `/plan` в той же сессии, дальше — по способу выполнения, который предложит `/plan`.

### Ф1. Основание

#### 1.1 Каркас двух сервисов, dev-compose, CI

Цель: два пустых, но живых сервиса по канону, общий dev-стенд и CI гейтов. Снимает плейсхолдеры `__SVC__`
(`pyproject.toml`) и `__SERVICE_MANIFESTS__` (`Dockerfile`).
Входит: сервисы shop и paymock по «Чеклисту нового сервиса» (слои, `__main__` с ролями, bootstrap, settings, health,
alembic с пустой первой ревизией своей схемы); контракты import-linter на оба сервиса; `docker-compose.yml` (postgres
18, nats с JetStream, миграции отдельным одноразовым сервисом, `api` обоих сервисов); `.env.example`; GitHub Actions с
гейтами. Не входит: доменные таблицы, worker и scheduler (появятся с первой задачей), фронт.
Готово, когда: `docker compose up` поднимает всё, `/health` и `/ready` обоих сервисов отвечают, четыре гейта зелёные
локально и в Actions, `lint-imports` держит контракты обоих сервисов.
Документация: `knowledge/system.md` — части и процессы; docs — каркас `docs/architecture.md` (сервисы, схема процессов).

```
/investigate Подфаза 1.1 «Каркас двух сервисов, dev-compose, CI» глобального плана payrecon.

Суть: завести два живых, пока пустых сервиса по канону — `shop` (магазин) и `paymock` (мок платёжного оператора; не `operator`: имя занято stdlib), общий `docker-compose.yml` для разработки и CI гейтов в GitHub Actions. Снимаются плейсхолдеры каркаса `__SVC__` (`pyproject.toml`) и `__SERVICE_MANIFESTS__` (`Dockerfile`).

На входе: `main` содержит только каркас центра архитектуры — кит `packages/kit/src/kit/`, `pyproject.toml`, `Dockerfile`, `uv.lock`; каталога `services/` нет. GitLab CI каркаса удалён — CI только GitHub Actions.

Читать — только это:
- План `.claude/knowledge/roadmap.md`: § «1.1 Каркас двух сервисов, dev-compose, CI», § «Сервисы и процессы», § «Сквозные правила (каждая подфаза)».
- Решения: `.claude/knowledge/decisions/D-0004-canon-infra-nats-taskiq.md` (Postgres + NATS/Taskiq, роли процессов), `.claude/knowledge/decisions/D-0009-embedded-payment-form-mock.md` (paymock — отдельный сервис, связь с shop только HTTP), `.claude/knowledge/decisions/D-0001-main-only-branch-model.md` (только `main`).
- Канон: `~/.claude/architecture/canon/core/architecture.md` § «Слои сервиса», § «Контракты зависимостей», § «Процессы», § «Чеклист нового сервиса»; `~/.claude/architecture/canon/stacks/fastapi-async/README.md` § «Роли процессов»; `~/.claude/architecture/canon/stacks/fastapi-async/build-ci.md` § «Зависимости», § «Образ»; `~/.claude/architecture/canon/stacks/fastapi-async/http-api.md` § «Health»; `~/.claude/architecture/canon/stacks/fastapi-async/persistence.md` § «Общая БД, схема на сервис», § «Миграции».
- Образец: `~/.claude/architecture/reference/orders/src/orders/__main__.py`, `~/.claude/architecture/reference/orders/src/orders/bootstrap/settings.py`, `~/.claude/architecture/reference/orders/src/orders/bootstrap/http.py`, `~/.claude/architecture/reference/orders/src/orders/bootstrap/container.py`, `~/.claude/architecture/reference/orders/src/orders/bootstrap/processes.py`, `~/.claude/architecture/reference/orders/migrations/env.py`, `~/.claude/architecture/reference/orders/pyproject.toml`.
- Кит и корень: `packages/kit/src/kit/http/app.py`, `packages/kit/src/kit/http/health.py`, `packages/kit/src/kit/settings.py`, `packages/kit/src/kit/db/migrations.py`, `pyproject.toml` (секция import-linter), `Dockerfile`.

Выяснить: что чеклист требует от нового сервиса; как кит собирает api-процесс, health и ready; как import-linter принимает два сервиса (root_packages, containers, modules, forbidden_modules кита, ignore_imports домена); как один `Dockerfile` собирает образ каждого сервиса; как compose прогоняет миграции обеих схем до старта api; версии python, uv и actions для GitHub Actions (Node для pyright — из колеса nodejs-wheel-binaries); свободны ли порты 5432, 4222, 8000, 8001.

Не входит: доменные таблицы, роли `worker` и `scheduler`, фронт, тесты (контракт тестирования ставит 1.2).

Готово: `docker compose up` поднимает postgres 18, nats с JetStream, миграции и оба api; `/health` и `/ready` обоих отвечают 200; гейты `uv run ruff check --no-fix .`, `uv run ruff format --check .`, `uv run pyright -p pyproject.toml`, `uv run lint-imports` зелёные локально и в Actions.

Дальше: брифинг сохранить под слагом `service-skeletons`; без открытых вопросов — `/plan` в этой сессии: слаг `service-skeletons`, ветка `feat/service-skeletons` от `origin/main`, tdd `none` (контракта тестирования ещё нет), риск medium. Закрытие подфазы: git — `.claude/rules/git.md` (слияние ветки в `main` `--no-ff`, `git push origin main`); документация, статус `done` и строка «Журнала фаз» — `.claude/knowledge/roadmap.md` § «Сквозные правила (каждая подфаза)». Переходы — строго `.claude/rules/sessions.md`: каждую следующую сессию цепочки (`/test red`, `/continue`, `/test` после `/qa-transfer`, исправление) открывай сам через `/new-session` с готовым промтом; промт владельцу для вставки не выдавать; конвейер не использовать.
```

#### 1.2 `/qa-install` и каркас acceptance

Цель: контракт тестирования по наблюдаемому поведению живых сервисов и стенд центра; каркас набора acceptance,
запускаемого контейнером ([D-0007](decisions/D-0007-acceptance-suite-in-repo.md)).
Входит: `/qa-install` целиком (контракт, `qa/`, стенд с двумя сервисами и NATS, `make stand-up`, `kit-selftest`,
`migrate-check`); каталог tests/acceptance с одним smoke-тестом (health обоих сервисов), его Dockerfile/requirements,
сервис compose `acceptance` в профиле, цель запуска одной командой. Не входит: сценарии acceptance (6.1).
Готово, когда: `make stand-up`, `make kit-selftest`, `make migrate-check` зелёные; smoke acceptance проходит
контейнером при поднятом compose, на хосте нужен только Docker.
Документация: открытые `null # не установлено` контракта — в «Журнал фаз»; docs — раздел «Как запустить проверки».

```
/investigate Подфаза 1.2 «/qa-install и каркас acceptance» глобального плана payrecon.

Суть: подключить проект к центру тестирования `~/.claude/testing` командой `/qa-install` по живым сервисам и завести каркас приёмочного набора `tests/acceptance`, который проверяющий запускает без центра — на хосте только Docker.

На входе: подфаза 1.1 закрыта — сервисы `services/shop` и `services/paymock` (health, ready, alembic-схемы `shop` и `paymock`), `docker-compose.yml` с postgres 18 и nats, CI гейтов. `.claude/testing.yml`, `qa/`, `GNUmakefile` нет; `/qa/` и `/GNUmakefile` уже в корневом `.gitignore`. Итоги 1.1 — `.claude/scratchpad-service-skeletons.md` (Decisions Log).

Читать — только это:
- План `.claude/knowledge/roadmap.md`: § «1.2 `/qa-install` и каркас acceptance», § «Сквозные правила (каждая подфаза)».
- Решения: `.claude/knowledge/decisions/D-0007-acceptance-suite-in-repo.md` (два слоя: `qa/` локально по центру; `tests/acceptance` в git — чёрный ящик против compose, запуск контейнером, на хосте только Docker).
- Открытые вопросы: `.claude/knowledge/open-issues.md` (отложенный `/qa-install`).
- Центр тестирования: `~/.claude/commands/qa-install.md`, `~/.claude/testing/README.md`, `~/.claude/testing/rulebook/run.md`, `~/.claude/testing/rulebook/evidence.md`, `~/.claude/testing/scaffold/testing.yml`, `~/.claude/testing/stacks/README.md` § «Несколько сервисов на стенде», образец стенда `~/.claude/testing/stacks/fastapi/stand/compose.qa.yml`, `~/.claude/testing/stacks/fastapi/stand/Dockerfile.qa`, `~/.claude/testing/stacks/fastapi/stand/stand.mk`.
- Факты для контракта: `docker-compose.yml`, `services/shop/src/shop/bootstrap/`, `services/paymock/src/paymock/bootstrap/`, `services/shop/migrations/`, `services/paymock/migrations/`, `packages/kit/src/kit/http/errors.py`, `packages/kit/src/kit/auth/`, `packages/kit/src/kit/pagination.py`.

Выяснить: какие факты контракта уже наблюдаемы (порты, health_path, пути миграций, форма ошибок кита), а какие пока `null # не установлено`; как стенд поднимает два сервиса, NATS и настоящие миграции, не задевая dev-compose (порты, имя проекта compose); как контейнер `tests/acceptance` получает адреса сервисов и запускается одной командой.

Не входит: сценарии acceptance (6.1).

Готово: `make stand-up`, `make kit-selftest`, `make migrate-check` зелёные; smoke-тест acceptance (health и ready обоих сервисов) зелёный командой `docker compose --profile acceptance run --rm acceptance` при поднятом compose; открытые `null` перечислены строкой «Журнала фаз».

Дальше: брифинг под слагом `qa-install-acceptance`; без открытых вопросов — `/plan` в этой сессии: слаг `qa-install-acceptance`, ветка `chore/qa-install-acceptance` от `origin/main`, tdd `none`, риск low; первый шаг реализации — `/qa-install` (черновик контракта — окном владельцу), второй — каркас `tests/acceptance` со smoke-тестом. Закрытие подфазы: git — `.claude/rules/git.md` (слияние ветки в `main` `--no-ff`, `git push origin main`); документация, статус `done` и строка «Журнала фаз» — `.claude/knowledge/roadmap.md` § «Сквозные правила (каждая подфаза)». Переходы — строго `.claude/rules/sessions.md`: каждую следующую сессию цепочки (`/test red`, `/continue`, `/test` после `/qa-transfer`, исправление) открывай сам через `/new-session` с готовым промтом; промт владельцу для вставки не выдавать; конвейер не использовать.
```

### Ф2. Ядро магазина

#### 2.1 Покупатель, demo-вход, каталог, заказы

Цель: покупатель входит и создаёт заказ из каталога; граница владельца во всех выборках ([D-0005](decisions/D-0005-demo-login-kit-jwt.md), [D-0008](decisions/D-0008-catalog-seed-orders.md)).
Входит: customer, account (создаётся с покупателем, баланс 0), product (сид), order (`unpaid`); demo-вход (список
demo-покупателей, выпуск JWT ключом стенда), `RevocationList` без Redis, переименование следов `identity` в
`kit.auth`; ручки: demo-вход, каталог, создать заказ, список и карточка своих заказов. Не входит: оплата, леджер.
Готово, когда: чужой заказ не виден (404 по канону), цена заказа — с сервера, без токена — 401; `make verify` зелёный;
`make migrate-check` зелёный на первой таблице ([D-0011](decisions/D-0011-migrate-check-deferred.md)).
Документация: `knowledge/system.md` (вход, владелец), глоссарий (покупатель, счёт, заказ, товар); docs — допущение demo-входа.

```
/investigate Подфаза 2.1 «Покупатель, demo-вход, каталог, заказы» глобального плана payrecon.

Суть: в сервисе `shop` — покупатели и их счета, demo-вход с JWT кита, каталог товаров сидом и заказы из товара; граница владельца в каждой выборке. Сущности: customer (id, name — сид demo-покупателей); account (id, customer_id уникален, currency USD, balance `numeric(18,2)` с `CHECK balance >= 0`, создаётся с покупателем, баланс 0); product (id, sku уникален, title, price — сид, обязательно товар за 80.00); order (id, customer_id, product_id, amount — снимок цены сервера, status `unpaid`/`paid`, created_at, paid_at). Ручки: список demo-покупателей и вход (выдаёт токен), каталог, создать заказ, список своих заказов (курсор), карточка своего заказа.

На входе: подфазы 1.1 и 1.2 закрыты — каркас `services/shop/src/shop/` без таблиц, контракт `.claude/testing.yml`, стенд `qa/stand/`. Итоги — `.claude/scratchpad-service-skeletons.md`, `.claude/scratchpad-qa-install-acceptance.md`.

Читать — только это:
- План `.claude/knowledge/roadmap.md`: § «2.1 Покупатель, demo-вход, каталог, заказы», § «Сущности shop (схема `shop`)», § «Сквозные правила (каждая подфаза)».
- Решения: `.claude/knowledge/decisions/D-0005-demo-login-kit-jwt.md` (вход выдаёт JWT ключом стенда, отзыв — без Redis, переименовать следы `identity` в ките), `.claude/knowledge/decisions/D-0008-catalog-seed-orders.md` (каталог сидом, цена — с сервера).
- Открытые вопросы: `.claude/knowledge/open-issues.md` (следы донора `identity`).
- Канон: `~/.claude/architecture/canon/core/domain.md`, `~/.claude/architecture/canon/core/use-cases.md` § «Команда», § «Запрос», `~/.claude/architecture/canon/core/naming.md`, `~/.claude/architecture/canon/core/lessons.md` § «Инварианты и границы», § «Безопасность и границы сервиса»; `~/.claude/architecture/canon/stacks/fastapi-async/persistence.md` § «Модели», § «Маппер, репозиторий, query», § «Миграции»; `~/.claude/architecture/canon/stacks/fastapi-async/http-api.md` § «Ошибки», § «Аутентификация и права», § «Пагинация», § «Деньги и числа в API».
- Образец: `~/.claude/architecture/reference/orders/src/orders/domain/order.py`, `~/.claude/architecture/reference/orders/src/orders/application/use_cases/commands.py`, `~/.claude/architecture/reference/orders/src/orders/application/use_cases/queries.py`, `~/.claude/architecture/reference/orders/src/orders/application/permissions.py`, `~/.claude/architecture/reference/orders/src/orders/infrastructure/repositories.py`, `~/.claude/architecture/reference/orders/src/orders/infrastructure/persistence/models.py`, `~/.claude/architecture/reference/orders/src/orders/presentation/http/orders.py`, `~/.claude/architecture/reference/orders/src/orders/presentation/http/schemas.py`.
- Кит: `packages/kit/src/kit/auth/tokens.py` (`TokenIssuer`, `TokenVerifier`), `packages/kit/src/kit/auth/revocation.py` (`RevocationList`), `packages/kit/src/kit/auth/authenticator.py`, `packages/kit/src/kit/authz.py`, `packages/kit/src/kit/http/auth.py`, `packages/kit/src/kit/ioc.py` (`AuthProvider`).
- Тесты: выдержка контракта — `python3 -I ~/.claude/testing/kit/tools/contract_get.py summary`.

Выяснить: где ключи подписи стенда и как их задать в compose и на qa-стенде; реализацию `RevocationList` без Redis; что переименовать в `kit.auth`; модели и миграцию с сидом каталога и demo-покупателей; коды ошибок ручек (без токена, чужой заказ, неизвестный товар); какие `null # не установлено` контракта `.claude/testing.yml` закрываются первыми ручками и таблицами (`api_contract.auth`, `auth_levels`, `soft_delete`, `pagination.applies_to`, `isolation.prefixes`, `openapi.schemathesis`, `mockable`, `mutation.targets`) — до `/test red`, по наблюдаемому коду.

Не входит: оплата заказа, леджер, пополнения.

Готово: без токена — 401; чужой заказ — 404; сумма заказа — с сервера, не из запроса; сид содержит товар за 80.00; `make verify` зелёный; `make migrate-check` зелёный на первой таблице ([D-0011](decisions/D-0011-migrate-check-deferred.md)); закрытые `null` контракта — с якорями; в `knowledge/glossary.md` — термины «стенд» и «acceptance».

Дальше: брифинг под слагом `customers-catalog-orders`; без открытых вопросов — `/plan` в этой сессии: слаг `customers-catalog-orders`, ветка `feat/customers-catalog-orders` от `origin/main`, tdd `red-first` (Design несёт контракт ручек, правила R и коды ошибок; тесты S1 пишет отдельная сессия `/test red` до кода), риск medium. Закрытие подфазы: git — `.claude/rules/git.md` (слияние ветки в `main` `--no-ff`, `git push origin main`); документация, статус `done` и строка «Журнала фаз» — `.claude/knowledge/roadmap.md` § «Сквозные правила (каждая подфаза)». Переходы — строго `.claude/rules/sessions.md`: каждую следующую сессию цепочки (`/test red`, `/continue`, `/test` после `/qa-transfer`, исправление) открывай сам через `/new-session` с готовым промтом; промт владельцу для вставки не выдавать; конвейер не использовать.
```

#### 2.2 Счёт, леджер, оплата заказа из баланса

Цель: ядро денег — I1, I3 и R7 на уровне хранилища.
Входит: ledger_entry, `CHECK balance >= 0`, команда списания под `FOR NO KEY UPDATE` строки счёта, оплата заказа
(`unpaid → paid`, идемпотентно по заказу, отказ «недостаточно средств» без записи), `BusyError` в ответах, ручки
«оплатить заказ», «баланс», «лента проводок со ссылкой на причину» (курсорная пагинация); команда зачисления
`CreditTopUp` как доменная операция без источника (вызовут 4.1 и 4.2; в 2.2 — только для тестов через сид).
Не входит: пополнения через оператора.
Готово, когда: int-тест R7 — две одновременные оплаты по $80 при $100: ровно одна `paid`, вторая — отказ, баланс $20,
I1 держится; повтор оплаты того же заказа — no-op; `make verify` зелёный.
Документация: `knowledge/system.md` (леджер, блокировка, инварианты); `D-NNNN`, если модель баланса отступит от
«Модели системы»; docs — раздел «Деньги и конкурентность».

```
/investigate Подфаза 2.2 «Счёт, леджер, оплата заказа из баланса» глобального плана payrecon.

Суть: ядро денег в `shop` и проверка ТЗ «при 100 USD две одновременные оплаты разных заказов по 80 USD — первая принята, вторая отклонена из-за нехватки средств». ledger_entry — неизменяемая лента (id, account_id, kind `order_debit`/`topup_credit`, amount, balance_after, order_id, top_up_id, created_at; ровно одна ссылка; уникальность order_id и top_up_id). Колонка top_up_id — без FK: таблица пополнений появится в 4.1. Оплата заказа: блокировка строки счёта `FOR NO KEY UPDATE` → проверка остатка в домене → проводка списания → баланс → order `paid` — одна транзакция; повтор оплаты оплаченного заказа — тот же результат без записи; нехватка средств — бизнес-отказ без записи; ожидание блокировки дольше `lock_timeout` — 503 `busy`. Доменная команда зачисления по пополнению (идемпотентна по top_up_id) — для 4.1 и 4.2. Ручки: оплатить заказ, баланс, лента проводок со ссылкой на причину (курсор).

На входе: подфаза 2.1 закрыта — customer, account (баланс 0), product, order `unpaid`, demo-вход в `services/shop/src/shop/`. Итоги — `.claude/scratchpad-customers-catalog-orders.md` (Decisions Log, «Передача в /test»).

Читать — только это:
- План `.claude/knowledge/roadmap.md`: § «2.2 Счёт, леджер, оплата заказа из баланса», § «Сущности shop (схема `shop`)» (инварианты I1–I4), § «Ключевые потоки» п. 4, § «Требования ТЗ → подфазы» (R5–R8).
- Решения: `.claude/knowledge/decisions/D-0008-catalog-seed-orders.md`, `.claude/knowledge/decisions/D-0007-acceptance-suite-in-repo.md` (гонка R7 — «одна проверка» сдачи).
- Канон: `~/.claude/architecture/canon/stacks/fastapi-async/persistence.md` § «Unit of Work», § «Маппер, репозиторий, query», § «Блокировка или изоляция», § «Грабли» (populate_existing); `~/.claude/architecture/canon/stacks/fastapi-async/http-api.md` § «Ошибки» (503 busy), § «Деньги и числа в API», § «Пагинация»; `~/.claude/architecture/canon/core/lessons.md` § «Инварианты и границы».
- Образец: `~/.claude/architecture/reference/orders/src/orders/infrastructure/repositories.py` (блокирующее чтение), `~/.claude/architecture/reference/orders/src/orders/application/use_cases/commands.py` (`_lock_owned`), `~/.claude/architecture/reference/orders/src/orders/domain/money.py`, `~/.claude/architecture/reference/orders/src/orders/presentation/http/orders.py` (BusyError в responses), `~/.claude/architecture/reference/stock/src/stock/infrastructure/repositories.py` (`add_if_absent`, ON CONFLICT).
- Кит: `packages/kit/src/kit/db/uow.py`, `packages/kit/src/kit/db/integrity.py`, `packages/kit/src/kit/settings.py` (`lock_timeout_ms`), `packages/kit/src/kit/pagination.py`.
- Тесты: `python3 -I ~/.claude/testing/kit/tools/contract_get.py summary`; как int-тест сеет баланс — `~/.claude/testing/rulebook/run.md` § «Данные и изоляция — набор переживает повторный прогон».

Выяснить: где проверка остатка (домен) и где страховка БД (CHECK); как сделать оплату идемпотентной по заказу и зачисление — по top_up_id; форма ленты для истории (R6); как int-тест на стенде шлёт две оплаты одновременно и сеет 100 USD.

Не входит: пополнения через оператора, приём вебхуков.

Готово: int-тест R7 — ровно один заказ `paid`, второй — отказ, баланс 20.00, баланс равен сумме проводок; повторная оплата — no-op; `make verify` зелёный.

Дальше: брифинг под слагом `ledger-order-payment`; без открытых вопросов — `/plan` в этой сессии: слаг `ledger-order-payment`, ветка `feat/ledger-order-payment` от `origin/main`, tdd `red-first` (R7 — первый тест S1), риск high. Закрытие подфазы: git — `.claude/rules/git.md` (слияние ветки в `main` `--no-ff`, `git push origin main`); документация, статус `done` и строка «Журнала фаз» — `.claude/knowledge/roadmap.md` § «Сквозные правила (каждая подфаза)». Переходы — строго `.claude/rules/sessions.md`: каждую следующую сессию цепочки (`/test red`, `/continue`, `/test` после `/qa-transfer`, исправление) открывай сам через `/new-session` с готовым промтом; промт владельцу для вставки не выдавать; конвейер не использовать.
```

### Ф3. Оператор-мок

#### 3.1 Платежи, подтверждение картой, список операций

Цель: оператор принимает платёж, подтверждает его тестовой картой из браузера и отдаёт операции для сверки — первый
из двух каналов сведений (R3).
Входит: merchant (сид, API-ключ магазина), payment, event; серверное API (ключ магазина): создать платёж (ключ
идемпотентности, в ответе `client_secret`), получить, лента событий для сверки limit/offset ([D-0017](decisions/D-0017-paymock-event-feed-offset.md), [D-0018](decisions/D-0018-offset-pagination-sync-feed.md); закрыть B7); публичная ручка для
браузера: подтвердить платёж по `client_secret` тестовой картой (успех, отказ) — без HTML-страницы мока
([D-0009](decisions/D-0009-embedded-payment-form-mock.md)); подтверждение финального платежа — отказ; срок жизни платежа `expires_at` и переход `expired`
([D-0010](decisions/D-0010-payment-page-status-expiry.md); сам таймер — 3.2, число срока — допущение здесь); переход статуса пишет event. Не входит: доставка
вебхуков (3.2).
Пагинация ([D-0018](decisions/D-0018-offset-pagination-sync-feed.md), добавлено 2026-12-21): offset-примитивы кита (`limit`/`offset`, `{items, total, limit, offset}`),
перевод четырёх курсорных списков `shop` (demo-покупатели, каталог, заказы, лента проводок) с правкой тестов `qa/`,
контракта `testing.yml` и `docs/`; удаление курсорных примитивов кита; [D-0014](decisions/D-0014-empty-cursor-first-page.md) → `replaced_by: D-0018`.
Готово, когда: повтор создания с тем же ключом возвращает тот же платёж; подтверждение чужим или неверным
`client_secret`, финального или истёкшего платежа отказывает; лента событий отдаёт операции по смещению без пропусков при параллельной записи;
списки `shop` и `paymock` — limit/offset, курсорных примитивов в ките и сервисах нет; `make verify` зелёный.
Документация: `knowledge/system.md` (оператор-мок, его API); docs — «Контракт оператора-мока» (допущение).

```
/investigate Подфаза 3.1 «Платежи, подтверждение картой, список операций» глобального плана payrecon.

Суть: в сервисе `paymock` — оператор принимает платёж, подтверждает его тестовой картой из браузера и отдаёт операции для сверки (первый из двух каналов сведений ТЗ). merchant (сид одного магазина: API-ключ, webhook_url, webhook_secret из окружения); payment (merchant_reference — id пополнения магазина, idempotency_key, client_secret, amount, currency, status `requires_payment` → `succeeded`/`failed`/`expired`, card_last4, expires_at, seq, updated_at); event (`payment.succeeded`, `payment.failed`, `payment.expired`). Серверное API с ключом магазина: создать платёж (`Idempotency-Key`, в ответе `client_secret`), получить, список для сверки с курсором. Публичная ручка для браузера: подтвердить по `client_secret` тестовой картой (успех, отказ); финальный или истёкший платёж — отказ. Срок жизни — `expires_at`; сам таймер истечения — 3.2. Форма API — по образцу Stripe PaymentIntents/Events, чтобы адаптер настоящего оператора встал за порт магазина.

На входе: подфазы 1.1–2.2 закрыты; `services/paymock/src/paymock/` — каркас без таблиц, контракт `.claude/testing.yml` и стенд готовы. Итоги каркаса — `.claude/scratchpad-service-skeletons.md`.

Читать — только это:
- План `.claude/knowledge/roadmap.md`: § «3.1 Платежи, подтверждение картой, список операций», § «Сущности paymock (схема `paymock`)», § «Ключевые потоки» пп. 1–2, § «Блокеры и вопросы» (B7, B11, B14), § «Допущения (переносятся в сдаточный документ в 7.1)».
- Решения: `.claude/knowledge/decisions/D-0009-embedded-payment-form-mock.md` (форма карты на странице магазина, публичная ручка по `client_secret`, форма API по PaymentIntents/Events), `.claude/knowledge/decisions/D-0010-payment-page-status-expiry.md` (истечение, отказ на финальном платеже).
- Канон: `~/.claude/architecture/canon/core/domain.md`, `~/.claude/architecture/canon/core/use-cases.md` § «Команда», § «Запрос»; `~/.claude/architecture/canon/core/lessons.md` § «Инварианты и границы» (уникальность при гонке); `~/.claude/architecture/canon/stacks/fastapi-async/persistence.md` § «Индексы», § «Маппер, репозиторий, query», § «Грабли»; `~/.claude/architecture/canon/stacks/fastapi-async/http-api.md` § «Адреса», § «Ошибки», § «Аутентификация и права», § «Пагинация».
- Образец: `~/.claude/architecture/reference/orders/src/orders/domain/order.py`, `~/.claude/architecture/reference/orders/src/orders/application/use_cases/commands.py`, `~/.claude/architecture/reference/orders/src/orders/infrastructure/repositories.py`, `~/.claude/architecture/reference/orders/src/orders/presentation/http/orders.py`.
- Семантика-ориентир: Stripe PaymentIntents и List events — через `docs-scout` (Context7), только как образец формы, не как зависимость.

Выяснить и закрыть: B7 — лента сверки (`seq` платежей или лента событий; формат — limit/offset, [D-0018](decisions/D-0018-offset-pagination-sync-feed.md)) (с причиной; как не потерять запись, закоммиченную позже соседней); аутентификация магазина API-ключом; что проверяет публичная ручка подтверждения и как браузер до неё дотягивается (один origin через прокси фронта или CORS — согласовать с B9); тестовые номера карт и их исходы; срок жизни платежа — допущение с числом.

Не входит: доставка вебхуков, таймер истечения, панель сбоев (3.2).

Готово: повтор создания с тем же ключом — тот же платёж; подтверждение тестовой картой меняет статус и пишет event; чужой или неверный `client_secret`, финальный или истёкший платёж — отказ; лента событий отдаёт операции по смещению без пропусков при параллельной записи; пагинация по `.claude/rules/pagination.md` и `.claude/knowledge/decisions/D-0018-offset-pagination-sync-feed.md` — offset-примитивы кита, четыре списка `shop` переведены (тесты `qa/`, `testing.yml`, `docs/`), курсорных примитивов нет; `make verify` зелёный.

Дальше: брифинг под слагом `paymock-payments`; без открытых вопросов — `/plan` в этой сессии: слаг `paymock-payments`, ветка `feat/paymock-payments` от `origin/main`, tdd `red-first`, риск medium. Закрытие подфазы: git — `.claude/rules/git.md` (слияние ветки в `main` `--no-ff`, `git push origin main`); документация, статус `done` и строка «Журнала фаз» — `.claude/knowledge/roadmap.md` § «Сквозные правила (каждая подфаза)». Переходы — строго `.claude/rules/sessions.md`: каждую следующую сессию цепочки (`/test red`, `/continue`, `/test` после `/qa-transfer`, исправление) открывай сам через `/new-session` с готовым промтом; промт владельцу для вставки не выдавать; конвейер не использовать.
```

#### 3.2 Вебхуки, доставка с повторами, панель сбоев

Цель: второй канал сведений — вебхуки, со сбоями по заказу (задержка, потеря, повтор), как у настоящего оператора.
Входит: webhook_delivery, fault_rule; доставка Taskiq-задачей worker'а (подпись HMAC, таймаут, ограниченные повторы
с паузами — закрыть B8 числами); правила сбоев `deliver / drop / delay` на N событий или бессрочно; ручки панели
сбоев и журнал доставок; повторная ручная доставка события; таймер истечения неподтверждённого платежа
(`schedule_once`, `payment.expired`, [D-0010](decisions/D-0010-payment-page-status-expiry.md)). Появляются роли `worker` и `scheduler` paymock.
Готово, когда: событие доставляется подписанным; при `drop` — не доставляется ни разу; при `delay` — позже; при
недоступном магазине — повторы по расписанию и `failed` после последней; неподтверждённый платёж истекает в срок и
даёт `payment.expired`, подтверждённый до срока — не истекает; `make verify` зелёный.
Документация: `knowledge/system.md` (доставка, сбои); docs — «Вебхуки оператора» (формат, подпись, повторы).

```
/investigate Подфаза 3.2 «Вебхуки, доставка с повторами, панель сбоев» глобального плана payrecon.

Суть: второй канал сведений оператора — вебхуки со сбоями по заказу, как у настоящего оператора, плюс таймер истечения неподтверждённого платежа. webhook_delivery (event_id, attempt, status `scheduled` → `delivered`/`failed`/`dropped`, response_code, fault, next_attempt_at); fault_rule (mode `deliver`/`drop`/`delay`, delay_s, remaining — число следующих событий или бессрочно). Доставка — задача Taskiq воркера `paymock`: подпись HMAC с меткой времени, таймаут, ограниченные повторы с паузами, `failed` после последней. Панель сбоев (API для SPA 5.3): правила — с выбором события (на тип события и на конкретный платёж, [D-0020](decisions/D-0020-parallel-lanes-and-cuts.md)), журнал доставок, ручная повторная доставка события. Истечение: `schedule_once` на `expires_at` → `expired` + `payment.expired`, если платёж ещё не финален. Появляются роли `worker` и `scheduler` у `paymock`.

На входе: подфаза 3.1 закрыта — payment, event, серверное и публичное API в `services/paymock/src/paymock/`. Итоги — `.claude/scratchpad-paymock-payments.md` (Decisions Log: лента событий limit/offset [D-0017](decisions/D-0017-paymock-event-feed-offset.md), срок жизни). Это дорожка A параллельной реализации ([D-0020](decisions/D-0020-parallel-lanes-and-cuts.md)): основной каталог, единственный владелец стенда `qa` и ревизий alembic; рядом идут дорожки B (SPA) и C (acceptance) в своих worktree — `.claude/rules/git.md` § «Параллельные дорожки» (перед слиянием `git merge --ff-only origin/main`, база знаний — только свои файлы).

Читать — только это:
- План `.claude/knowledge/roadmap.md`: § «3.2 Вебхуки, доставка с повторами, панель сбоев», § «Сущности paymock (схема `paymock`)», § «Ключевые потоки» п. 1, § «Блокеры и вопросы» (B8, B11, B12).
- Решения: `.claude/knowledge/decisions/D-0004-canon-infra-nats-taskiq.md` (доставка и повторы — задачи Taskiq), `.claude/knowledge/decisions/D-0009-embedded-payment-form-mock.md`, `.claude/knowledge/decisions/D-0010-payment-page-status-expiry.md` (истечение).
- Канон: `~/.claude/architecture/canon/stacks/fastapi-async/scheduling.md` § «Как ставить», § «Задача и роли», § «Что держит кит», § «Грабли»; `~/.claude/architecture/canon/stacks/fastapi-async/messaging.md` § «Outbox» (почему не dual write); `~/.claude/architecture/canon/stacks/fastapi-async/persistence.md` § «Блокировка или изоляция»; `~/.claude/architecture/canon/stacks/fastapi-async/build-ci.md` § «Зависимости» (обоснование новой зависимости).
- Образец: `~/.claude/architecture/reference/orders/src/orders/application/ports.py` (порт планировщика), `~/.claude/architecture/reference/orders/src/orders/infrastructure/scheduling.py`, `~/.claude/architecture/reference/orders/src/orders/presentation/tasks.py`, `~/.claude/architecture/reference/orders/src/orders/presentation/consumers.py`, `~/.claude/architecture/reference/orders/src/orders/bootstrap/processes.py`, `~/.claude/architecture/reference/orders/src/orders/application/use_cases/reactions.py` (`ScheduleOrderExpiry`, `ExpireOrder`).
- Кит: `packages/kit/src/kit/scheduling/schedule.py` (`schedule_once`, `every`), `packages/kit/src/kit/scheduling/tasks.py`, `packages/kit/src/kit/scheduling/middleware.py`, `packages/kit/src/kit/scheduling/process.py`.

Выяснить и закрыть: B11 — HTTP-клиент для исходящих вызовов (в рантайме кита его нет; один клиент на оба сервиса, версия из Context7); как поставить доставку из commit-безопасной точки (outbox своего события или аналог — канон против dual write); как применить fault_rule атомарно к событию; формат подписи (заголовок, метка времени, окно); B8 — число повторов и паузы (допущение с числами); гонка таймера истечения с подтверждением (действие идемпотентно и проверяет состояние); как стенд проверяет недоступность магазина.

Не входит: приём вебхука в магазине (4.1).

Готово: событие доставляется подписанным; `drop` — ни одной доставки; `delay` — позже; недоступный получатель — повторы по расписанию и `failed`; неподтверждённый платёж истекает в срок с `payment.expired`, подтверждённый до срока — нет; `make verify` зелёный.

Дальше: брифинг под слагом `paymock-webhooks`; без открытых вопросов — `/plan` в этой сессии: слаг `paymock-webhooks`, ветка `feat/paymock-webhooks` от `origin/main`, tdd `red-first`, риск medium. Закрытие подфазы: git — `.claude/rules/git.md` (слияние ветки в `main` `--no-ff`, `git push origin main`); документация, статус `done` и строка «Журнала фаз» — `.claude/knowledge/roadmap.md` § «Сквозные правила (каждая подфаза)». Переходы — строго `.claude/rules/sessions.md`: каждую следующую сессию цепочки (`/test red`, `/continue`, `/test` после `/qa-transfer`, исправление) открывай сам через `/new-session` с готовым промтом; промт владельцу для вставки не выдавать; конвейер не использовать.
```

### Ф4. Пополнение и сверка

#### 4.1 Пополнение end-to-end: инициация, статус, приём вебхука

Цель: R1 и R2 — покупатель пополняет баланс, подтверждённое пополнение доступно без сверки.
Входит: top_up, webhook_event; порт оператора в shop и HTTP-адаптер к paymock (вызов после commit, таймаут, ключ
идемпотентности = id top_up, отказ оператора → `failed`); ручки: создать пополнение (пределы суммы, в ответе
`client_secret` для формы на странице магазина — [D-0009](decisions/D-0009-embedded-payment-form-mock.md); `Idempotency-Key` от SPA — повтор возвращает то же
пополнение, [D-0010](decisions/D-0010-payment-page-status-expiry.md)), статус пополнения (уровень «на балансе»), список своих пополнений; ручка приёма вебхука
(подпись, журнал, дубликат → no-op); зачисление — команда из 2.2 с `credited_via = webhook`; `payment.failed` →
top_up `failed`, `payment.expired` → `expired`; ревизия сида — ещё 3–5 именованных demo-покупателей для
проверки несколькими вкладками ([D-0020](decisions/D-0020-parallel-lanes-and-cuts.md): ревизии alembic пишет только дорожка A).
Готово, когда: сценарий «сумма → подтверждение картой в мок → вебхук → баланс» проходит на стенде; повторная доставка того же
события не меняет баланс (I2); повтор создания с тем же `Idempotency-Key` — то же пополнение; неверная подпись —
отказ без эффекта; `make verify` зелёный.
Документация: `knowledge/system.md` (поток пополнения); docs — «Поток пополнения», пределы суммы в допущениях.

```
/investigate Подфаза 4.1 «Пополнение end-to-end: инициация, статус, приём вебхука» глобального плана payrecon.

Суть: требования ТЗ R1 и R2 — покупатель пополняет баланс, подтверждённое пополнение доступно без сверки. В `shop`: top_up (customer_id, idempotency_key, amount, status `created` → `pending` → `succeeded`/`failed`/`expired`, operator_payment_id уникален, credited_via `webhook`/`reconciliation`, credited_at, recovered_by_run_id); webhook_event (event_id уникален, payment_id, type, signature_ok, outcome `applied`/`duplicate`/`late`/`rejected`, received_at). Порт оператора по форме PaymentIntents/Events и HTTP-адаптер к `paymock`: top_up `created` → commit → вызов оператора с ключом идемпотентности = id top_up → `pending` и `client_secret`; отказ или таймаут оператора — по правилам канона. Ручки: создать пополнение (`Idempotency-Key` от SPA, пределы суммы, в ответе `client_secret`), статус пополнения (уровень «на балансе»), список своих пополнений, приём вебхука (подпись, журнал, дубликат — no-op). Зачисление — команда из 2.2 с `credited_via = webhook`; `payment.failed` → `failed`, `payment.expired` → `expired`. FK ledger_entry.top_up_id → top_up — здесь.

На входе: закрыты 2.2 (леджер, команда зачисления), 3.1 и 3.2 (API, вебхуки и истечение `paymock`). Итоги — `.claude/scratchpad-ledger-order-payment.md`, `.claude/scratchpad-paymock-payments.md`, `.claude/scratchpad-paymock-webhooks.md` (формат подписи, HTTP-клиент B11). Что уже есть после 3.2 (merge `8cbe1a1`): `paymock` шлёт вебхуки на `http://shop-api:8000/api/shop/v1/webhooks/operator` с секретом `PAYMOCK_MERCHANT_WEBHOOK_SECRET` (dev — `whsec_payrecon_dev_secret`; `docker-compose.yml`, `.env.example`) — путь ручки приёма и секрет `shop` согласовать с ними; тело вебхука = элемент ленты событий (`EventOut`); подпись — `kit.webhooks.verify` (`t=…,v1=…`, окно 300 с), исходящий HTTP — `kit.http.client.create_http_client` (`httpx2`); повторы доставки — 5 попыток (B8); роли `paymock` `worker` и `scheduler` в compose, истечение платежа шлёт `payment.expired`.

Читать — только это:
- План `.claude/knowledge/roadmap.md`: § «4.1 Пополнение end-to-end: инициация, статус, приём вебхука», § «Сущности shop (схема `shop`)» (I2, I4), § «Ключевые потоки» п. 1, § «Требования ТЗ → подфазы» (R1, R2), § «Блокеры и вопросы» (B11, B12).
- Решения: `.claude/knowledge/decisions/D-0009-embedded-payment-form-mock.md` (порт по PaymentIntents/Events, `client_secret`), `.claude/knowledge/decisions/D-0010-payment-page-status-expiry.md` (два уровня статуса: магазин у оператора сам не спрашивает; `Idempotency-Key`; истечение), `.claude/knowledge/decisions/D-0024-paymock-delivery-polling.md` (как `paymock` доставляет), `.claude/knowledge/decisions/D-0029-spa-ledger-rows-deferred.md` (строки ленты `topup_credit` SPA ждёт от 4.1 по контракту `LedgerEntryOut`).
- Канон: `~/.claude/architecture/canon/stacks/fastapi-async/persistence.md` § «Маппер, репозиторий, query» (чтение перед внешним вызовом), § «Блокировка или изоляция»; `~/.claude/architecture/canon/core/lessons.md` § «Инварианты и границы» (уникальность при гонке); `~/.claude/architecture/canon/stacks/fastapi-async/http-api.md` § «Ошибки», § «Деньги и числа в API», § «Middleware и перегрузка».
- Образец: `~/.claude/architecture/reference/orders/src/orders/application/ports.py`, `~/.claude/architecture/reference/orders/src/orders/application/use_cases/reactions.py` (короткая транзакция до внешнего вызова), `~/.claude/architecture/reference/stock/src/stock/infrastructure/repositories.py` (`add_if_absent`).
- Кит: `packages/kit/src/kit/messaging/inbox.py` (`SqlEventInbox` — кандидат на дедупликацию вебхуков), `packages/kit/src/kit/http/middleware.py` (`OverloadMiddleware`), `packages/kit/src/kit/webhooks.py` (подпись), `packages/kit/src/kit/http/client.py` (HTTP-клиент).
- Правило: `.claude/rules/git.md` § «Параллельные дорожки» (дорожка A: перед слиянием `git switch main` и `git merge --ff-only origin/main` — `main` двигают и дорожки B, C).

Выяснить: порядок транзакций и внешнего вызова; повтор при таймауте оператора; проверку подписи и журнал (B12 — в каноне вебхуков нет; кандидат в правило проекта `.claude/rules/`); дедупликацию по event_id и уникальность зачисления; переходы статусов; пределы суммы — допущение с числами; как стенд прогоняет поток с двумя сервисами и NATS.

Не входит: сверка и поздний вебхук (4.2), интерфейс (5.3). Входит также ревизия сида: ещё 3–5 именованных demo-покупателей для проверки несколькими вкладками (`.claude/knowledge/decisions/D-0020-parallel-lanes-and-cuts.md`).

Готово: на стенде «создать пополнение → подтвердить тестовой картой в `paymock` → вебхук → баланс» проходит; повторная доставка события баланс не меняет; повтор создания с тем же `Idempotency-Key` — то же пополнение; неверная подпись — отказ без эффекта; `make verify` зелёный.

Дальше: брифинг под слагом `top-up-webhook`; без открытых вопросов — `/plan` в этой сессии: слаг `top-up-webhook`, ветка `feat/top-up-webhook` от `origin/main`, tdd `red-first`, риск high. Закрытие подфазы: git — `.claude/rules/git.md` (слияние ветки в `main` `--no-ff`, `git push origin main`); документация, статус `done` и строка «Журнала фаз» — `.claude/knowledge/roadmap.md` § «Сквозные правила (каждая подфаза)». Переходы — строго `.claude/rules/sessions.md`: каждую следующую сессию цепочки (`/test red`, `/continue`, `/test` после `/qa-transfer`, исправление) открывай сам через `/new-session` с готовым промтом; промт владельцу для вставки не выдавать; конвейер не использовать.
```

#### 4.2 Сверка: периодическая и ручная, восстановленные операции, поздний вебхук

Цель: R3 и R4 — пропущенное восстанавливается по данным оператора, видно, что именно, поздний вебхук остатка не
меняет.
Входит: reconciliation_run, reconciliation_item, reconciliation_cursor; use case сверки (смещение в ленте событий [D-0017](decisions/D-0017-paymock-event-feed-offset.md) с перекрытием `offset − K`,
пачки, каждый платёж — в своей транзакции той же командой зачисления с `credited_via = reconciliation` или переход в
`failed` / `expired`); периодический запуск `every()` (роли `worker`, `scheduler` shop) и ручка «сверить сейчас»; один запуск за
раз; поздний вебхук → webhook_event `late`; гонка «вебхук и сверка одновременно» → одно зачисление; ручки: список
запусков сверки, запуск с восстановленными операциями.
Готово, когда: на стенде — `drop` на мок → пополнение `pending` → сверка → `succeeded`, `credited_via =
reconciliation`, item `recovered`; затем доставка того же события → `late`, баланс прежний; параллельные вебхук и
сверка — одно зачисление; рестарт shop во время доставки — восстановлено сверкой; `make verify` зелёный.
Документация: `knowledge/system.md` (сверка); docs — «Сверка» (интервал, окно, что считается восстановленным).

```
/investigate Подфаза 4.2 «Сверка: периодическая и ручная, восстановленные операции, поздний вебхук» глобального плана payrecon.

Суть: требования ТЗ R3 и R4 — магазин получает сведения об операциях отдельно от вебхуков, восстанавливает пропущенные пополнения, показывает, какие восстановлены; поздний вебхук остаток не меняет. В `shop`: reconciliation_run (trigger `schedule`/`manual`, status, cursor_from, cursor_to, fetched, recovered, started_at, finished_at), reconciliation_item (run_id, top_up_id, operator_payment_id, action `recovered`/`marked_failed`/`marked_expired`/`already_applied`/`unknown_payment`), reconciliation_cursor (singleton). Один use case сверки: список операций `paymock` по курсору с перекрытием, пачками; каждый платёж — в своей транзакции той же командой зачисления с `credited_via = reconciliation` или переходом в `failed`/`expired`; курсор двигается только успешным запуском; одновременно — один запуск. Запуск: периодически `every()` (роли `worker` и `scheduler` у `shop`) и ручкой «сверить сейчас». Поздний вебхук → webhook_event `late`. Ручки: список запусков, запуск с восстановленными операциями.

На входе: закрыты 3.1 (лента событий для сверки, limit/offset, [D-0017](decisions/D-0017-paymock-event-feed-offset.md)), 3.2 (сбои доставки), 4.1 (пополнение, команда зачисления, webhook_event). Итоги — `.claude/scratchpad-paymock-payments.md` (лента событий: limit/offset по `seq` в порядке commit, [D-0017](decisions/D-0017-paymock-event-feed-offset.md), [D-0018](decisions/D-0018-offset-pagination-sync-feed.md) — «курсор» сверки здесь означает позицию в этой ленте, не курсорную пагинацию), `.claude/scratchpad-paymock-webhooks.md` (правила сбоев `drop`/`delay`, журнал доставок, повторная доставка — панель по ключу магазина, `docs/web/web-paymock-fault-panel.md`; истечение платежа), `.claude/scratchpad-top-up-webhook.md`. Что уже есть после 4.1 (merge `cc555ea`): общий шаг расчёта `SettleTopUp` (I4) — сверка зовёт его же, а не пишет своё зачисление; приём вебхука — inbox кита и журнал строкой на приём, финальное пополнение → 200 `late` ([D-0030](decisions/D-0030-webhook-inbox-journal.md), `.claude/rules/webhooks.md`); блокировки «счёт → пополнение»; `client_secret` не хранится ([D-0031](decisions/D-0031-client-secret-not-stored.md)); ручки `docs/web/web-shop-top-ups.md`.

Читать — только это:
- План `.claude/knowledge/roadmap.md`: § «4.2 Сверка: периодическая и ручная, восстановленные операции, поздний вебхук», § «Сущности shop (схема `shop`)» (I2, I4), § «Ключевые потоки» пп. 2–3, § «Требования ТЗ → подфазы» (R3, R4), § «Блокеры и вопросы» (B8).
- Решения: `.claude/knowledge/decisions/D-0004-canon-infra-nats-taskiq.md` (сверка — `every()` кита, тот же use case, что ручная), `.claude/knowledge/decisions/D-0010-payment-page-status-expiry.md` (истечение через сверку), `.claude/knowledge/decisions/D-0018-offset-pagination-sync-feed.md` (лента и списки — limit/offset), `.claude/knowledge/decisions/D-0024-paymock-delivery-polling.md` (фоновые роли `paymock` опросом таблиц — образец для ролей `shop`), `.claude/knowledge/decisions/D-0030-webhook-inbox-journal.md`.
- Правила: `.claude/rules/webhooks.md`, `.claude/rules/paymock-background.md` (отступление от канона scheduling в `paymock`), `.claude/rules/git.md` § «Параллельные дорожки» (дорожка A: перед слиянием `git switch main` и `git merge --ff-only origin/main`).
- Канон: `~/.claude/architecture/canon/stacks/fastapi-async/scheduling.md` § «Периодическое действие и сверка-страховка», § «Задача и роли», § «Грабли»; `~/.claude/architecture/canon/stacks/fastapi-async/persistence.md` § «Блокировка или изоляция», § «Грабли» (SKIP LOCKED); `~/.claude/architecture/canon/core/lessons.md` § «Состояния и жизненный цикл».
- Образец: `~/.claude/architecture/reference/orders/src/orders/application/use_cases/reactions.py` (`ExpireOverdueOrders`: GRACE, BATCH, транзакция на объект), `~/.claude/architecture/reference/orders/src/orders/presentation/tasks.py` (`PERIODIC`), `~/.claude/architecture/reference/orders/src/orders/bootstrap/processes.py` (scheduler, worker), `~/.claude/architecture/reference/orders/src/orders/infrastructure/persistence/models.py` (частичный индекс).
- Кит: `packages/kit/src/kit/scheduling/schedule.py` (`every`), `packages/kit/src/kit/scheduling/process.py`.

Выяснить: как исключить две сверки одновременно (ручная и по расписанию); перекрытие смещения и момент его движения; платёж, которого магазин не знает; как отличить восстановленное от уже зачисленного; гонку «вебхук и сверка одновременно»; как стенд моделирует `drop`, поздний вебхук и рестарт магазина во время доставки; B8 — интервал и окно сверки (допущение с числами).

Не входит: интерфейс панели сверки (5.3).

Готово: на стенде `drop` → пополнение `pending` → сверка → `succeeded`, `credited_via = reconciliation`, item `recovered`; доставка того же события после — `late`, баланс прежний; параллельные вебхук и сверка — одно зачисление; рестарт магазина во время доставки — восстановлено сверкой; `make verify` зелёный.

Дальше: брифинг под слагом `reconciliation`; без открытых вопросов — `/plan` в этой сессии: слаг `reconciliation`, ветка `feat/reconciliation` от `origin/main`, tdd `red-first`, риск high. Закрытие подфазы: git — `.claude/rules/git.md` (слияние ветки в `main` `--no-ff`, `git push origin main`); документация, статус `done` и строка «Журнала фаз» — `.claude/knowledge/roadmap.md` § «Сквозные правила (каждая подфаза)». Переходы — строго `.claude/rules/sessions.md`: каждую следующую сессию цепочки (`/test red`, `/continue`, `/test` после `/qa-transfer`, исправление) открывай сам через `/new-session` с готовым промтом; промт владельцу для вставки не выдавать; конвейер не использовать.
```

### Ф5. Интерфейс ([D-0006](decisions/D-0006-react-vite-spa.md)) — дорожка B ([D-0020](decisions/D-0020-parallel-lanes-and-cuts.md))

#### 5.1 SPA: каркас, вход, каталог, заказы, форма карты

Цель: покупатель в браузере входит, видит каталог, создаёт и оплачивает заказ из баланса; страница пополнения
сверстана с формой карты, но кнопка «создать пополнение» подключается в 5.3 (ручки `shop` ещё нет).
Входит: Vite + React + TypeScript в каталоге `frontend`; клиент API; demo-вход; каталог, создание и оплата заказа
с результатом (успех, `insufficient_funds`, `busy`); баланс; страница пополнения — сумма, форма тестовой карты,
подтверждение прямо в публичной ручке `paymock` по `client_secret` и статус «у оператора» (по API 3.1); dev-прокси
Vite одного origin к `/api/shop/` и `/api/paymock/` (B9 закрыт в 3.1). Вид — с полировкой, без графиков и фильтров.
Работает в worktree `/home/<user>/projects/maddevs-lane-spa`. Не входит: история и контейнер (5.2), создание
пополнения в `shop`, статус «на балансе», панели сверки и сбоев (5.3).
Готово, когда: вход → каталог → заказ → оплата проходят руками на dev-стенде основного каталога; форма карты
подтверждает платёж `paymock`; сборка и линт зелёные.
Документация: `docs/frontend.md` — страницы, запуск фронта в разработке.

```
/investigate Подфаза 5.1 «SPA: каркас, вход, каталог, заказы, форма карты» глобального плана payrecon.

Суть: дорожка B параллельной реализации — SPA растёт рядом с бэкендом. Vite + React + TypeScript в каталоге `frontend`. Покупатель: demo-вход → каталог → создание заказа → оплата из баланса с результатом (успех, нехватка средств, `busy`) → баланс. Страница пополнения сверстана: сумма → форма тестовой карты на этой же странице → подтверждение прямо в публичной ручке `paymock` по `client_secret` → статус «у оператора». Создание пополнения в `shop` и статус «на балансе» подключаются в 5.3 (ручки ещё нет) — до этого платёж для формы создаётся на стороне `paymock` dev-путём, который выяснит брифинг, без правки бэкенда. Dev-прокси Vite одного origin к `/api/shop/` и `/api/paymock/`. Вид — с полировкой; графиков и фильтров нет; тестов фронта нет.

Где работать: worktree `/home/<user>/projects/maddevs-lane-spa`, ветка `feat/spa-core` от `origin/main`; `.claude` там — симлинк на базу знаний основного каталога. Бэкенд для разработки — dev-compose основного каталога `/home/<user>/projects/maddevs` (порты 8000 и 8001), его не перезапускать и не править.

На входе: закрыты 1.1–3.1; API — OpenAPI `shop` (`http://localhost:8000/api/shop/openapi.json`) и `paymock` (`http://localhost:8001/api/paymock/openapi.json`); пагинация списков — limit/offset ([D-0018](decisions/D-0018-offset-pagination-sync-feed.md)). Итоги — `.claude/scratchpad-paymock-payments.md` (публичная ручка, один origin через прокси, `.claude/briefing-paymock-payments.md:103-105`), `.claude/scratchpad-ledger-order-payment.md` (оплата, баланс, лента).

Читать — только это:
- План `.claude/knowledge/roadmap.md`: § «5.1 SPA: каркас, вход, каталог, заказы, форма карты», § «Ключевые потоки» пп. 1 и 4, § «Блокеры и вопросы» (B9, B13), § «Сквозные правила (каждая подфаза)».
- Решения: `.claude/knowledge/decisions/D-0020-parallel-lanes-and-cuts.md` (дорожки, что B не трогает, слияние без checkout `main`), `.claude/knowledge/decisions/D-0006-react-vite-spa.md`, `.claude/knowledge/decisions/D-0009-embedded-payment-form-mock.md` (форма карты на странице магазина), `.claude/knowledge/decisions/D-0010-payment-page-status-expiry.md` (два уровня статуса, ограничение по PCI), `.claude/knowledge/decisions/D-0018-offset-pagination-sync-feed.md`.
- Правила: `.claude/rules/git.md` § «Параллельные дорожки».
- Документация Vite, React, TypeScript — через `docs-scout` (Context7), актуальные версии.

Выяснить и закрыть: версия Node и менеджер пакетов (B9); генерация типов из OpenAPI или ручные типы — без лишних зависимостей; хранение demo-JWT; как форма получает `client_secret` до 4.1 без правки бэкенда; линт.

Не входит: история и контейнер (5.2); создание пополнения в `shop`, статус «на балансе», панели сверки и сбоев (5.3); любые правки `services/`, `packages/`, `uv.lock`, `docs/architecture.md` — нужда в них строкой владельцу.

Готово: на dev-стенде основного каталога в браузере проходит вход → каталог → заказ → оплата; форма карты подтверждает платёж `paymock`; сборка и линт зелёные; `docs/frontend.md`.

Дальше: брифинг под слагом `spa-core`; без открытых вопросов — `/plan` в этой сессии: слаг `spa-core`, ветка `feat/spa-core`, tdd `none` (фронт вне центра тестирования; проверки — сборка, линт, сценарий руками), риск medium. Закрытие подфазы: git — `.claude/rules/git.md` § «Параллельные дорожки» (слияние без checkout `main`); база знаний — только свои файлы; статус `done` и строка «Журнала фаз» — `.claude/knowledge/roadmap.md` § «Сквозные правила (каждая подфаза)». Переходы — строго `.claude/rules/sessions.md`: каждую следующую сессию цепочки (`/test red`, `/continue`, `/test` после `/qa-transfer`, исправление) открывай сам через `/new-session` с готовым промтом; промт владельцу для вставки не выдавать; конвейер не использовать.
```

#### 5.2 SPA: история, контейнер, CI фронта

Цель: R6 в браузере и фронт в `docker compose up`.
Входит: история — доступный остаток, лента проводок с причиной (заказ или пополнение), статусы заказов; контейнер
`frontend` (multi-stage сборка, nginx, прокси `/api/shop/` и `/api/paymock/`) — сервисом в `docker-compose.yml`
последним шагом, отдельными строками; `.github/workflows/frontend.yml` (сборка и линт). Дорожка B, тот же worktree.
Не входит: пополнения в истории, пометка «восстановлено сверкой», панели (5.3).
Готово, когда: история показывает проводки оплат; `docker compose up` поднимает и фронт, сценарий 5.1 проходит через
nginx; Actions фронта зелёные.
Документация: `docs/frontend.md` — история, контейнер.

```
/investigate Подфаза 5.2 «SPA: история, контейнер, CI фронта» глобального плана payrecon.

Суть: дорожка B. История в SPA (требование ТЗ R6): доступный остаток, лента проводок с причиной (заказ или пополнение), статусы заказов; пагинация limit/offset. Контейнер `frontend`: multi-stage сборка, nginx, прокси одного origin к `/api/shop/` и `/api/paymock/`; сервис в `docker-compose.yml` — последним шагом подфазы, отдельными строками, чтобы слияние с дорожкой A не конфликтовало. `.github/workflows/frontend.yml` — сборка и линт.

Где работать: worktree `/home/<user>/projects/maddevs-lane-spa`, новая ветка `feat/spa-history` от `origin/main` (после влития 5.1). Стенд — свой compose-проект дорожки B по [D-0028](decisions/D-0028-lane-b-own-stand.md): `docker compose -p payrecon-lane-b -f docker-compose.yml -f docker-compose.local.yml up -d --build --wait` (файл `docker-compose.local.yml` уже лежит в корне worktree, вне git; порты postgres 15491, shop 18491, paymock 18492); стенд основного каталога не трогать. После `git switch` на свежий `origin/main` пересобрать стенд: `docker-compose.yml` изменён в 6.1 (теги образов параметризованы, [D-0022](decisions/D-0022-lane-c-compose-isolation.md)).

На входе: подфаза 5.1 закрыта (merge `28aea87`) — `frontend`, вход, каталог, заказы, форма карты; dev-маршрут платежа есть только у `npm run dev`, в prod-сборке создание платежа выключено (`docs/frontend.md` § «Пополнение до 5.3: dev-путь платежа»). Успешная оплата вживую — в 5.3, до пополнения оплата заканчивается `insufficient_funds` ([D-0027](decisions/D-0027-spa-pay-success-deferred.md)). Итоги — `.claude/scratchpad-spa-core.md`; лента и баланс — `.claude/scratchpad-ledger-order-payment.md`.

Читать — только это:
- План `.claude/knowledge/roadmap.md`: § «5.2 SPA: история, контейнер, CI фронта», § «Требования ТЗ → подфазы» (R6), § «Сквозные правила (каждая подфаза)».
- Решения: `.claude/knowledge/decisions/D-0020-parallel-lanes-and-cuts.md`, `.claude/knowledge/decisions/D-0006-react-vite-spa.md`, `.claude/knowledge/decisions/D-0018-offset-pagination-sync-feed.md`, `.claude/knowledge/decisions/D-0022-lane-c-compose-isolation.md`, `.claude/knowledge/decisions/D-0027-spa-pay-success-deferred.md`, `.claude/knowledge/decisions/D-0028-lane-b-own-stand.md`.
- Правила: `.claude/rules/git.md` § «Параллельные дорожки».
- Код: `frontend`, `docker-compose.yml`, `.github/workflows/gates.yml` (образец workflow), `docs/frontend.md`.

Выяснить: хватает ли API для «что изменило баланс» (не хватает — строка владельцу для дорожки A, не обход на фронте); как nginx проксирует оба API в контейнере; порядок старта фронта в compose; кэш зависимостей в Actions; что видит страница пополнения в контейнере nginx (ключа магазина в nginx и в бандле нет).

Не входит: пополнения в истории, «восстановлено сверкой», панели сверки и сбоев (5.3); правки `services/`, `packages/`, `uv.lock`, `docs/architecture.md`.

Готово: история показывает остаток и проводки оплат; `docker compose up` поднимает фронт, сценарий 5.1 проходит через nginx (оплата — до `insufficient_funds`, [D-0027](decisions/D-0027-spa-pay-success-deferred.md)); Actions фронта зелёные (проверка через публичный API GitHub); `docs/frontend.md` дополнен.

Дальше: брифинг под слагом `spa-history`; без открытых вопросов — `/plan` в этой сессии: слаг `spa-history`, ветка `feat/spa-history`, tdd `none`, риск low. Закрытие подфазы: git — `.claude/rules/git.md` § «Параллельные дорожки»; база знаний — только свои файлы; статус `done` и строка «Журнала фаз» — `.claude/knowledge/roadmap.md` § «Сквозные правила (каждая подфаза)». Переходы — строго `.claude/rules/sessions.md`: каждую следующую сессию цепочки (`/test red`, `/continue`, `/test` после `/qa-transfer`, исправление) открывай сам через `/new-session` с готовым промтом; промт владельцу для вставки не выдавать; конвейер не использовать.
```

#### 5.3 SPA: пополнение end-to-end, панели сверки и сбоев

Цель: R1 и наглядность R3–R4 в браузере после готовности бэкенда.
Входит: создание пополнения в `shop` с `Idempotency-Key`, два уровня статуса («у оператора» и «на балансе» опросом
`shop`, тексты всех исходов, включая истечение); пополнения в истории с пометкой «восстановлено сверкой»; панель
сверки (запуски, восстановленные, «сверить сейчас»); панель сбоев `paymock` (правила `deliver`/`drop`/`delay` с
выбором события, журнал доставок, повторная доставка). Вид — с полировкой, без графиков и фильтров.
Готово, когда: из браузера проходит демо «потерять вебхук → видеть `pending` → сверить → видеть восстановленное →
доставить поздно → остаток прежний»; при `drop` страница пополнения показывает «у оператора: оплачено, на балансе:
ждём уведомление»; сборка и линт зелёные.
Документация: `docs/frontend.md` — демо-сценарии в интерфейсе.

```
/plan Подфаза 5.3 «SPA: пополнение end-to-end, панели сверки и сбоев» глобального плана payrecon.

Суть: дорожка B, финал SPA после бэкенда. Пополнение: сумма → создание пополнения в `shop` с `Idempotency-Key` → форма тестовой карты (5.1) → подтверждение в `paymock` по `client_secret` → два уровня статуса: «у оператора» (ответ `paymock`) и «на балансе» (опрос `shop`), тексты всех исходов, включая истечение. История: пополнения с пометкой «восстановлено сверкой». Панель сверки: запуски, восстановленные операции, «сверить сейчас». Панель сбоев `paymock`: правила `deliver`/`drop`/`delay` с выбором события, журнал доставок, повторная доставка. Вид — с полировкой, без графиков и фильтров; тестов фронта нет.

Где работать: worktree `/home/<user>/projects/maddevs-lane-spa`, ветка `feat/spa-top-up-panels` от `origin/main`. Бэкенд — свой стенд дорожки B ([D-0028](decisions/D-0028-lane-b-own-stand.md)): `docker compose -p payrecon-lane-b -f docker-compose.yml -f docker-compose.local.yml up -d --build --wait` после `git switch --detach origin/main` — с 3.2–4.2 в compose новые роли (`paymock` и `shop` `worker`/`scheduler`) и переменные (`OPERATOR_*`, `SHOP_PANEL_KEY`, `SHOP_RECONCILIATION_*`, `.env.example`); при конфликте портов новых сервисов — переопределения в `docker-compose.local.yml`.

На входе: закрыты 4.2 и 5.2. Итоги — `.claude/scratchpad-spa-core.md`, `.claude/scratchpad-spa-history.md`, `.claude/scratchpad-top-up-webhook.md` (создание и статус пополнения), `.claude/scratchpad-reconciliation.md` (запуски, восстановленные), `.claude/scratchpad-paymock-webhooks.md` (правила сбоев, журнал доставок). Контракты: `docs/web/web-shop-top-ups.md` (создание и статус пополнения), `docs/web/web-shop-reconciliation-panel.md` (запуски, «сверить сейчас», items; ключ панели `SHOP_PANEL_KEY` — [D-0033](decisions/D-0033-shop-reconciliation-panel-key.md), ручной запуск синхронно и без окна свежести — [D-0034](decisions/D-0034-manual-reconciliation-sync-no-grace.md)), `docs/web/web-paymock-fault-panel.md` (правила сбоев, журнал, повторная доставка; ключ магазина — [D-0025](decisions/D-0025-paymock-panel-merchant-key.md)), `docs/reconciliation.md`. Ключи панелей — только dev-значения из `.env.example`; в бандл SPA их не зашивать: как SPA получает ключ панели (ввод на странице, dev-прокси) — решить в плане, развилка — окном владельцу. Успешная оплата и строки ленты вживую проверяются здесь ([D-0027](decisions/D-0027-spa-pay-success-deferred.md), [D-0029](decisions/D-0029-spa-ledger-rows-deferred.md)).

Читать — только это:
- План `.claude/knowledge/roadmap.md`: § «5.3 SPA: пополнение end-to-end, панели сверки и сбоев», § «Ключевые потоки» пп. 1–3, § «Требования ТЗ → подфазы» (R1, R3, R4, R6), § «Сквозные правила (каждая подфаза)».
- Решения: `.claude/knowledge/decisions/D-0020-parallel-lanes-and-cuts.md`, `.claude/knowledge/decisions/D-0009-embedded-payment-form-mock.md`, `.claude/knowledge/decisions/D-0010-payment-page-status-expiry.md`.
- Правила: `.claude/rules/git.md` § «Параллельные дорожки».
- Код: `frontend`, OpenAPI `shop` и `paymock` на поднятом compose, `docs/frontend.md`.

Выяснить: интервал опроса статуса; как показать «восстановлено сверкой» по данным API; хватает ли API панелей (не хватает — строка владельцу, правка бэкенда отдельной подфазой дорожки A).

Не входит: приёмочный набор и нагрузка (6.2); правки `services/`, `packages/`, `uv.lock`, `docs/architecture.md`.

Готово: из браузера проходит демо «потерять вебхук → видеть `pending` → сверить → видеть восстановленное → доставить поздно → остаток прежний»; при `drop` страница пополнения показывает «у оператора: оплачено, на балансе: ждём уведомление»; сборка, линт и Actions фронта зелёные; `docs/frontend.md` — демо-сценарии.

Дальше: без `/investigate` и брифинга ([D-0038](decisions/D-0038-hq-auto-acceptance-plan-without-investigate.md)) — план сразу в этой сессии: слаг `spa-top-up-panels`, ветка `feat/spa-top-up-panels`, tdd `none`, риск medium. Закрытие подфазы: git — `.claude/rules/git.md` § «Параллельные дорожки»; база знаний — только свои файлы; статус `done` и строка «Журнала фаз» — `.claude/knowledge/roadmap.md` § «Сквозные правила (каждая подфаза)». Переходы — строго `.claude/rules/sessions.md`: каждую следующую сессию цепочки (`/test red`, `/continue`, `/test` после `/qa-transfer`, исправление) открывай сам через `/new-session` с готовым промтом; промт владельцу для вставки не выдавать; конвейер не использовать.
```

### Ф6. Приёмочный набор и нагрузка — дорожка C ([D-0020](decisions/D-0020-parallel-lanes-and-cuts.md))

#### 6.1 Acceptance: каркас, сценарии без пополнения, инструмент нагрузки

Цель: подготовить доказательства для проверяющего без центра тестирования ([D-0007](decisions/D-0007-acceptance-suite-in-repo.md)) до готовности пополнений.
Входит: каркас сценариев `tests/acceptance` (клиенты `shop` и `paymock`, свои покупатели на прогон, изоляция данных,
отчёт); сценарии, не требующие пополнения: 401 без токена, чужой заказ 404, цена заказа с сервера, оплата при
нулевом балансе — `insufficient_funds`, платёж `paymock` и подтверждение картой, истёкший или финальный платёж —
отказ; инструмент нагрузки (`tests/acceptance/load/`: SQL-скрипт покупателей нагрузки, генератор, отчёт p95, ошибок,
503) с пробным прогоном на каталоге и заказах; параметры портов `${VAR:-порт}` в `docker-compose.yml`, профиль `load`;
`.schemathesis/` в `.gitignore`. Работает в worktree `/home/<user>/projects/maddevs-lane-acceptance`, compose —
проект `payrecon-lane-c`.
Готово, когда: набор зелёный контейнером на свежем `docker compose -p payrecon-lane-c up` два прогона подряд; каждый
сценарий показан красным на заведомо неверном ожидании; пробный прогон нагрузки даёт отчёт.
Документация: `docs/acceptance.md` — как запустить, что доказывает каждый сценарий.

```
/investigate Подфаза 6.1 «Acceptance: каркас, сценарии без пополнения, инструмент нагрузки» глобального плана payrecon.

Суть: дорожка C параллельной реализации — доказательства для проверяющего без центра тестирования (на хосте только Docker) готовятся рядом с бэкендом. Каркас `tests/acceptance`: клиенты `shop` и `paymock`, свои покупатели на каждый прогон, изоляция данных, отчёт. Сценарии, не требующие пополнения: без токена — 401, чужой заказ — 404, сумма заказа с сервера, оплата при нулевом балансе — `insufficient_funds`, платёж `paymock` и подтверждение тестовой картой, финальный или истёкший платёж — отказ. Инструмент нагрузки в `tests/acceptance/load/`: SQL-скрипт покупателей нагрузки (тестовые данные, не миграция), генератор на asyncio, отчёт — p95, доля ошибок и 503 `busy`; пробный прогон на каталоге и заказах. Полный профиль нагрузки (много покупателей пополняют и платят плюс горячий счёт), R7 и сценарии пополнения, сверки и вебхуков — в 6.2 после бэкенда.

Где работать: worktree `/home/<user>/projects/maddevs-lane-acceptance`, ветка `feat/acceptance-harness` от `origin/main`; `.claude` — симлинк на базу знаний основного каталога. Свой стек: `docker compose -p payrecon-lane-c` на своих портах — для этого порты в `docker-compose.yml` становятся `${VAR:-порт}` (значения по умолчанию прежние); dev-стенд основного каталога не трогать.

На входе: закрыты 1.1–3.1; smoke-набор и сервис `acceptance` в профиле compose — из 1.2. Итоги — `.claude/scratchpad-qa-install-acceptance.md`, `.claude/scratchpad-customers-catalog-orders.md`, `.claude/scratchpad-ledger-order-payment.md`, `.claude/scratchpad-paymock-payments.md`.

Читать — только это:
- План `.claude/knowledge/roadmap.md`: § «6.1 Acceptance: каркас, сценарии без пополнения, инструмент нагрузки», § «Сущности shop (схема `shop`)» (I1–I4), § «Требования ТЗ → подфазы», § «Сквозные правила (каждая подфаза)».
- Решения: `.claude/knowledge/decisions/D-0020-parallel-lanes-and-cuts.md` (дорожки, профиль нагрузки, что C не трогает), `.claude/knowledge/decisions/D-0007-acceptance-suite-in-repo.md` (набор в git, на хосте только Docker), `.claude/knowledge/decisions/D-0018-offset-pagination-sync-feed.md`.
- Правила: `.claude/rules/git.md` § «Параллельные дорожки».
- Код: `tests/acceptance`, `docker-compose.yml`, `.gitignore`.

Выяснить: как набор создаёт своих покупателей и не зависит от прошлых прогонов (seed-скрипт в контейнере, своя схема имён); как параметризовать порты compose, не ломая dev-стенд и шапку запуска; чем гнать нагрузку без тяжёлой зависимости; какие числа считать прохождением.

Не входит: R7, пополнение, сверка, вебхуки, полный профиль нагрузки (6.2); правки `services/`, `packages/`, `uv.lock`, `pyproject.toml`, `docs/architecture.md`, ревизий alembic — нужда в них строкой владельцу.

Готово: набор зелёный контейнером на свежем `docker compose -p payrecon-lane-c up` два прогона подряд; каждый сценарий показан красным на заведомо неверном ожидании (записать как); пробный прогон нагрузки даёт отчёт с числами; `docs/acceptance.md`.

Дальше: брифинг под слагом `acceptance-harness`; без открытых вопросов — `/plan` в этой сессии: слаг `acceptance-harness`, ветка `feat/acceptance-harness`, tdd `none` (это сам набор проверок), риск medium. Закрытие подфазы: git — `.claude/rules/git.md` § «Параллельные дорожки»; база знаний — только свои файлы; статус `done` и строка «Журнала фаз» — `.claude/knowledge/roadmap.md` § «Сквозные правила (каждая подфаза)». Переходы — строго `.claude/rules/sessions.md`: каждую следующую сессию цепочки (`/test red`, `/continue`, `/test` после `/qa-transfer`, исправление) открывай сам через `/new-session` с готовым промтом; промт владельцу для вставки не выдавать; конвейер не использовать.
```

#### 6.2 Acceptance: пополнение, R7, сверка, вебхуки, нагрузка

Цель: доказательства R1–R8 чёрным ящиком и R8 с числами.
Входит: сценарии пополнения (R1, R2), R7 — гонка двух оплат по 80 USD при 100 USD, повтор 20 раз на свежих
покупателях («одна проверка» сдачи), потерянный вебхук → сверка восстанавливает (R3), поздний и дублированный вебхук
— остаток прежний (R4), рестарт магазина во время доставки; полный профиль нагрузки ([D-0020](decisions/D-0020-parallel-lanes-and-cuts.md)): много покупателей
пополняют и платят плюс горячий счёт; отчёт — p95, доля ошибок и 503, I1 (баланс = сумма проводок), I2 (одно
зачисление на пополнение); разбор узких мест: пул, индексы и планы горячих выборок, `lock_timeout`.
Готово, когда: набор зелёный на свежем `docker compose -p payrecon-lane-c up` два прогона подряд; сценарии показаны
красными на неверном ожидании; отчёт нагрузки с числами.
Документация: `docs/acceptance.md` — «одна проверка» (R7), нагрузка (числа, пределы).

```
/plan Подфаза 6.2 «Acceptance: пополнение, R7, сверка, вебхуки, нагрузка» глобального плана payrecon.

Суть: дорожка C после бэкенда — доказательства требований ТЗ R1–R8 чёрным ящиком через HTTP, запуск контейнером. Сценарии: пополнение через `paymock` с вебхуком (R1, R2); R7 — при 100 USD две одновременные оплаты по 80 USD: одна принята, вторая отказ, повтор 20 раз на свежих покупателях — «одна проверка» сдачи; потерянный вебхук (сбой `drop` в `paymock`) → сверка восстанавливает (R3); поздний и дублированный вебхук — остаток прежний (R4); рестарт магазина во время доставки — восстановлено. Нагрузка — один профиль из двух частей: много покупателей одновременно пополняют и платят, плюс горячий счёт (параллельные пополнения и оплаты одного покупателя); отчёт — p95, доля ошибок и 503 `busy`, I1 (баланс равен сумме проводок у каждого счёта), I2 (каждое пополнение зачислено ровно раз); разбор узких мест: пул соединений, индексы и планы горячих выборок, `lock_timeout`.

Где работать: worktree `/home/<user>/projects/maddevs-lane-acceptance`, ветка `feat/acceptance-load` от `origin/main`; стек — `docker compose -p payrecon-lane-c`. После `git switch --detach origin/main` стенд пересобрать: с 5.2 в `docker-compose.yml` есть сервис `frontend` — стенду дорожки C нужен свой порт `PUBLISH_FRONTEND_PORT=28080` в его env-наборе (`docs/acceptance.md` § параллельный стенд); с 3.2 и 4.1 — роли `paymock` `worker`/`scheduler` и связка `shop` ↔ `paymock` (`OPERATOR_*`, `.env.example`).

На входе: закрыты 4.2 и 6.1. Итоги — `.claude/scratchpad-acceptance-harness.md` (каркас, инструмент нагрузки), `.claude/scratchpad-top-up-webhook.md`, `.claude/scratchpad-reconciliation.md`, `.claude/scratchpad-paymock-webhooks.md` (как воспроизводимо уронить и задержать вебхук).

Читать — только это:
- План `.claude/knowledge/roadmap.md`: § «6.2 Acceptance: пополнение, R7, сверка, вебхуки, нагрузка», § «Сущности shop (схема `shop`)» (I1–I4), § «Требования ТЗ → подфазы», § «Сквозные правила (каждая подфаза)».
- Решения: `.claude/knowledge/decisions/D-0020-parallel-lanes-and-cuts.md` (профиль нагрузки, объём сценариев), `.claude/knowledge/decisions/D-0007-acceptance-suite-in-repo.md` (R7 — «одна проверка»), `.claude/knowledge/decisions/D-0009-embedded-payment-form-mock.md` (почему нагрузка доказывается на моке).
- Канон: `~/.claude/architecture/canon/stacks/fastapi-async/persistence.md` § «Индексы», § «Блокировка или изоляция»; `~/.claude/architecture/canon/stacks/fastapi-async/http-api.md` § «Middleware и перегрузка».
- Код: `tests/acceptance`, `docker-compose.yml`, `packages/kit/src/kit/settings.py` (пул, таймауты).

Нагрузка — что уже известно (`.claude/knowledge/open-issues.md`, 6.1): при 50 одновременных p95 2055 мс > бюджета 500 мс, ошибок и 503 нет, один процесс uvicorn `shop-api` ≈ 70–90 rps, колено между 10 и 25. Решить и записать: какой профиль всплеска честно показывает «держит всплески» (без 5xx, I1 и I2 сходятся, 503 `busy` — штатный отказ) и что из предела описать в 7.1; масштабирование api (воркеры, реплики) — строка владельцу, не правка бэкенда здесь. Замеры нагрузки снимать, когда другие дорожки не гоняют стенды (одновременно идут 5.3 и 7.1, [D-0037](decisions/D-0037-finish-acceleration-lane-d-docs-parallel.md)).

Выяснить: как сымитировать рестарт магазина без docker socket хоста (сбой `paymock` предпочтительнее); как отправить две оплаты одновременно; какие числа считать прохождением; что делать с узким местом, если найдено (строка владельцу и в дорожку A, не правка бэкенда здесь).

Не входит: сдаточная документация (7.1); правки `services/`, `packages/`, ревизий alembic.

Готово: набор зелёный на свежем `docker compose -p payrecon-lane-c up` два прогона подряд; каждый новый сценарий показан красным на неверном ожидании; отчёт нагрузки с числами; `docs/acceptance.md` — «одна проверка» и нагрузка.

Дальше: без `/investigate` и брифинга ([D-0038](decisions/D-0038-hq-auto-acceptance-plan-without-investigate.md)) — план сразу в этой сессии: слаг `acceptance-load`, ветка `feat/acceptance-load`, tdd `none`, риск medium. Закрытие подфазы: git — `.claude/rules/git.md` § «Параллельные дорожки»; база знаний — только свои файлы; статус `done` и строка «Журнала фаз» — `.claude/knowledge/roadmap.md` § «Сквозные правила (каждая подфаза)». Переходы — строго `.claude/rules/sessions.md`: каждую следующую сессию цепочки (`/test red`, `/continue`, `/test` после `/qa-transfer`, исправление) открывай сам через `/new-session` с готовым промтом; промт владельцу для вставки не выдавать; конвейер не использовать.
```

#### 6.3 Исправление: несколько воркеров API ([D-0043](decisions/D-0043-api-workers-shared-signing-key.md))

Цель: «выдерживать разные нагрузки» с запасом — ёмкость API в несколько раз выше, сверх неё мгновенный 503.
Входит: воркеры uvicorn у `shop-api` и `paymock-api` (число из настроек, в compose — больше одного); ключ подписи
demo-входа `shop` из окружения вместо генерации в памяти ([D-0013](decisions/D-0013-demo-login-ephemeral-key.md)); сведение соединений БД с `max_connections`;
docs. Работает в worktree `/home/<user>/projects/maddevs-lane-scale`, ветка `fix/api-workers`.
Готово, когда: гейты зелёные; `tests/acceptance` зелёный на своём стенде с несколькими воркерами; токен, выданный
одним воркером, принимается всеми; рестарт `shop-api` токен не обесценивает; Actions зелёные.

```
/plan Исправление 6.3 «Несколько воркеров API и общий ключ подписи demo-входа» глобального плана payrecon ([D-0043](decisions/D-0043-api-workers-shared-signing-key.md)).

Суть: решение владельца [D-0043](decisions/D-0043-api-workers-shared-signing-key.md) — `shop-api` и `paymock-api` работают несколькими воркерами uvicorn, чтобы сервис держал всплески с запасом; сверх ёмкости — по-прежнему мгновенный 503 `overloaded` с `Retry-After` (`packages/kit/src/kit/http/middleware.py:110`, `max_in_flight` — `packages/kit/src/kit/settings.py:130`). Сейчас оба API — один процесс: `uvicorn.run(create_app(settings, api), …)` в `services/shop/src/shop/__main__.py` и `services/paymock/src/paymock/__main__.py`; воркеры uvicorn требуют строку импорта и фабрику (`factory=True`) — настройки читаются внутри фабрики в каждом воркере. Ключ подписи demo-входа сейчас генерируется в памяти (`services/shop/src/shop/bootstrap/providers.py:127`, `settings.py:19`, [D-0013](decisions/D-0013-demo-login-ephemeral-key.md)) — со вторым воркером токены ломаются: ключ — из окружения (Ed25519 в PEM или сид; dev-значение — в `.env.example` и умолчании `docker-compose.yml`, как `sk_test_payrecon_dev`; без значения вне dev — отказ старта, не тихая генерация). Соединения: пул 10 + 10 на процесс (`packages/kit/src/kit/settings.py:53-54`) × воркеры × роли обоих сервисов должны уложиться в `max_connections` PostgreSQL (по умолчанию 100) — уменьшить пул на процесс или поднять `max_connections` в compose; расчёт — в `docs/architecture.md`. Число воркеров — настройка (по умолчанию 1); в compose `shop` — 4, `paymock` — 2 (подстроить по замеру: хост 8 ядер, на нём же PostgreSQL).

Где работать: worktree `/home/<user>/projects/maddevs-lane-scale` (уже создан от `origin/main`, `.claude` — симлинк на базу основного каталога), ветка `fix/api-workers`. Стенд — свой compose-проект `payrecon-lane-scale`: `COMPOSE_PROJECT_NAME`, `IMAGE_TAG=lane-scale` и свободные порты `PUBLISH_*` (параметры — `docker-compose.yml:5-6`, `docs/acceptance.md` § параллельный стенд; заняты 5432/8000/8001 основного, 15491/18490-18492 дорожки B, порты дорожки C — `docker compose ls`). Чужие стенды не трогать.

Читать — только это:
- Решения: `.claude/knowledge/decisions/D-0043-api-workers-shared-signing-key.md`, `.claude/knowledge/decisions/D-0013-*.md`, `.claude/knowledge/decisions/D-0042-load-burst-ladder-nothing-lost.md`.
- Код: оба `__main__.py`, `services/shop/src/shop/bootstrap/{settings,providers,http}.py`, `services/paymock/src/paymock/bootstrap/http.py`, `packages/kit/src/kit/http/app.py`, `packages/kit/src/kit/settings.py`, `docker-compose.yml`, `.env.example`, `docs/architecture.md`.
- Документация uvicorn (workers, factory) — через `docs-scout` (Context7), версия из `uv.lock`.
- Правила: `.claude/rules/git.md` § «Параллельные дорожки» (вливание из worktree без checkout `main`).

Не входит: правки `qa/` (в worktree его нет; набор `qa/` не прогоняется — проверка чёрным ящиком), лесенка нагрузки (её снимает 6.2 после влития), фронт.

Готово: гейты `uv run ruff check --no-fix .`, `uv run ruff format --check .`, `uv run pyright -p pyproject.toml`, `uv run lint-imports` зелёные; на стенде `payrecon-lane-scale` с несколькими воркерами `tests/acceptance` зелёный (запуск — `docs/acceptance.md`); отдельная проверка: вход → 50 запросов с одним токеном — 0 ответов 401 (запросы расходятся по воркерам); рестарт `shop-api` → тот же токен принимается; Actions зелёные (публичный API GitHub); `docs/architecture.md` и `.env.example` дополнены; [D-0013](decisions/D-0013-demo-login-ephemeral-key.md) — строка «История» со ссылкой на [D-0043](decisions/D-0043-api-workers-shared-signing-key.md).

Дальше: план сразу в этой сессии, без `/investigate` ([D-0038](decisions/D-0038-hq-auto-acceptance-plan-without-investigate.md)): слаг `api-workers`, ветка `fix/api-workers`, tdd `none` (набор `qa/` недоступен в worktree, проверка — гейты, acceptance и CI), риск medium; реализация — в этой же сессии (исправление небольшое). Закрытие: слияние по `.claude/rules/git.md` § «Параллельные дорожки» (`git fetch` → `git switch --detach origin/main` → `git merge --no-ff fix/api-workers` → `git push origin HEAD:main`; пуш отклонён — снова `git fetch` и то же; конфликт — стоп, владельцу); база знаний — только свои файлы; статус `done` и строка «Журнала фаз» — `.claude/knowledge/roadmap.md`. Переходы — строго `.claude/rules/sessions.md`: следующую сессию открывай сам через `/new-session`; промт владельцу для вставки не выдавать; конвейер не использовать.
```

### Ф7. Документация сдачи

#### 7.1 Документация сдачи

Цель: R9 — материалы, по которым другой инженер завтра принимает сервис.
Входит: корневой README ([D-0019](decisions/D-0019-curated-workflow-publication.md): вход с двумя дверями — «продукт» и «как делалось» (каталог `workflow/` корня репо собирает 8.1; у двери — одна фраза о роли агентов по [D-0036](decisions/D-0036-agents-role-sessions-vs-subagents.md));
что это, как запустить на тестовых данных одной командой, основной сценарий по шагам, как запустить проверки, где что лежит); docs: архитектура (сервисы, процессы, потоки, схема сущностей), решения
(выжимка `D-0001…` без ссылок на локальную базу), схема архитектуры и одна диаграмма последовательности «пополнение →
вебхук или сверка → баланс» ([D-0020](decisions/D-0020-parallel-lanes-and-cuts.md)), допущения, проверки и «одна проверка» (R7 с объяснением, почему
она ловит реальную гонку), ограничения, эксплуатация «если сценарий перестал работать — с чего начать» (логи,
таблицы webhook_event и reconciliation_*, панель сбоев, health); строка о ките и workflow до задания (B10); «Путь к реальному оператору» — что заменить в адаптере порта и почему в
задании мок ([D-0009](decisions/D-0009-embedded-payment-form-mock.md)).
Готово, когда: README проходится буквально на этой машине из чистого каталога; ссылки в docs живые; ни слова о
`~/.claude` как требовании к проверяющему.
Документация: это она; `knowledge/system.md` сверен с docs.

```
/plan Подфаза 7.1 «Документация сдачи» глобального плана payrecon.

Суть: требование ТЗ «Что приложить» — завтра сервис передают другому инженеру; из материалов понятно, как воспроизвести результат и с чего начать разбор, если сценарий перестал работать. Корень репо — для ревьюера (`.claude/knowledge/decisions/D-0019-curated-workflow-publication.md`). Схема архитектуры и одна диаграмма последовательности «пополнение → вебхук или сверка → баланс». Корневой README — вход с двумя дверями: «продукт» и «как делалось» (ссылка на `workflow/`, его собирает 8.1; у двери — одна фраза о роли агентов: автономия по гейтам, числу решений и объёму задачи; это задание — большая фича, поэтому реализация и тесты в управляемой сессии, субагенты — разведка, оркестрация штабом и параллельными дорожками — `.claude/knowledge/decisions/D-0036-agents-role-sessions-vs-subagents.md`); что это, запуск на тестовых данных одной командой, основной сценарий по шагам, запуск проверок (`tests/acceptance`), где что лежит. `docs/`: архитектура (сервисы, процессы, потоки, сущности), существенные решения (выжимка решений владельца без ссылок на локальную базу знаний), допущения, проверки и «одна проверка» (R7 — почему ловит настоящую гонку), известные ограничения (PCI-упрощение формы карты, мок вместо оператора, нагрузка на одной машине), «Путь к реальному оператору», эксплуатация «если сценарий сломался» (логи, таблицы webhook_event и reconciliation, панель сбоев, health), строка о ките и workflow, существовавших до задания.

На входе: закрыты 1.1–4.2; параллельно идут 5.3 (дорожка B, SPA) и 6.2 (дорожка C, приёмочный набор и нагрузка) — [D-0037](decisions/D-0037-finish-acceleration-lane-d-docs-parallel.md). Работа — в основном каталоге, ветка от свежего `origin/main`. Фрагменты `docs/` от подфаз (`docs/frontend.md`, `docs/acceptance.md` и др.) дописывают 5.3 и 6.2 сами; отчёт нагрузки — `.claude/scratchpad-acceptance-load.md` (появится в 6.2). Порядок: всё, что не зависит от 5.3 и 6.2, — сразу; последний шаг перед слиянием — дождаться merge 5.3 и 6.2 в `origin/main` (`git fetch`, `git log origin/main`), сверить README и docs с их итогами (демо-сценарии SPA, числа нагрузки, «одна проверка»), затем слияние по `.claude/rules/git.md` § «Параллельные дорожки» (дорожка A: `git switch main`, `git merge --ff-only origin/main`).

Читать — только это:
- План `.claude/knowledge/roadmap.md`: § «7.1 Документация сдачи», § «Допущения (переносятся в сдаточный документ в 7.1)», § «Блокеры и вопросы» (B10), § «Журнал фаз», § «Требования ТЗ → подфазы» (R9).
- Решения — весь реестр `.claude/knowledge/decisions/README.md` (переносится выжимкой); особо `.claude/knowledge/decisions/D-0002-task-frame-time-and-prior-tooling.md`, `.claude/knowledge/decisions/D-0007-acceptance-suite-in-repo.md`, `.claude/knowledge/decisions/D-0009-embedded-payment-form-mock.md`, `.claude/knowledge/decisions/D-0010-payment-page-status-expiry.md`.
- Система: `.claude/knowledge/system.md`, `.claude/knowledge/glossary.md`.
- Репо: `docs/`, `docker-compose.yml`, `tests/acceptance`, `.env.example`.

Выяснить: чего не хватает для запуска одной командой на чистой машине; какие допущения ещё не перенесены; что в `docs/` расходится с кодом; что проверяющему смотреть при поломке — по реальным логам и таблицам. Текст пишет агент `doc-writer` по брифингу; сверку с кодом и вердикт — сама сессия.

Не входит: `workflow/` и экспорт сессий (8.1), приёмка из чистого клона (8.2).

Готово: README проходится буквально из чистого каталога на этой машине; в `docs/` нет мёртвых ссылок и требований к `~/.claude`, `uv` или центру тестирования для проверяющего.

Дальше: без `/investigate` и брифинга ([D-0038](decisions/D-0038-hq-auto-acceptance-plan-without-investigate.md)) — план сразу в этой сессии: слаг `delivery-docs`, ветка `docs/delivery-docs` от `origin/main`, tdd `none`, риск low. Закрытие подфазы: git — `.claude/rules/git.md` (слияние ветки в `main` `--no-ff`, `git push origin main`); документация, статус `done` и строка «Журнала фаз» — `.claude/knowledge/roadmap.md` § «Сквозные правила (каждая подфаза)». Переходы — строго `.claude/rules/sessions.md`: каждую следующую сессию цепочки (`/test red`, `/continue`, `/test` после `/qa-transfer`, исправление) открывай сам через `/new-session` с готовым промтом; промт владельцу для вставки не выдавать; конвейер не использовать.
```

### Ф8. Процесс работы, приёмка глазами рекрутера и передача

#### 8.1 Workflow и экспорт сессий

Цель: раздел ТЗ «Что приложить» о работе с агентами — отобранный процесс в `workflow/` и полный экспорт сессий
([D-0019](decisions/D-0019-curated-workflow-publication.md), [D-0016](decisions/D-0016-sessions-export-masked-in-repo.md)).
Входит: `workflow/README.md` (одна страница: штаб и реализаторы, цикл подфазы, red-first, приёмка A1–A8, гейты; раздел «Как здесь используются агенты» — позиция владельца [D-0036](decisions/D-0036-agents-role-sessions-vs-subagents.md): автономия по гейтам, числу решений и объёму; мелкие фиксы — агентам, большая фича — в управляемой сессии, субагенты — разведка, оркестрация штабом и дорожками);
`workflow/decisions/` (решения D-* как есть); `workflow/roadmap.md` (план, промты, «Журнал фаз»);
`workflow/evidence.md` (из `knowledge/evidence.md`, колонка «Транскрипт» — файл экспорта и строка);
`workflow/agent-instructions/` (`CLAUDE.md`, `rules/` проекта); `workflow/qa-tests/` (`qa/int`, `qa/unit` для чтения,
пометка «запускаются только в рабочем стенде автора»); `workflow/sessions/` (JSONL главных сессий и субагентов,
включая штаб, неудачные попытки и смену подхода; `INDEX.md` и `INDEX.json` «файл → сессия → подфаза → роль → агент», у сессии — число решений владельца окном и субагентов по типам, [D-0036](decisions/D-0036-agents-role-sessions-vs-subagents.md)).
Сборка — скриптом в scratchpad (вне репо), снимок, а не перенос: `.claude/` остаётся локальным. Маскирование по
[D-0016](decisions/D-0016-sessions-export-masked-in-repo.md) — по всему `workflow/`, самопроверка до коммита: ноль совпадений по шаблонам. Ссылки на `~/.claude/...` —
текстом с пометкой «локальный центр, не публикуется». Не публикуются: сырые scratchpad'ы, брифинги, handoff,
`testing.yml`, стенд, снимки центров.
Готово, когда: `workflow/` влит в `main`, самопроверка маски — ноль совпадений, корневой README ведёт в `workflow/`.
Документация: «Журнал фаз».

```
/investigate Подфаза 8.1 «Workflow и экспорт сессий» глобального плана payrecon.

Суть: раздел ТЗ «Что приложить» о работе с AI-агентами. В публичный репо кладётся отобранный процесс — каталог `workflow/` — и полный экспорт сессий: запросы, ответы, вызовы инструментов и результаты, включая неудачные попытки и смену подхода; какой файл к какому агенту относится. Конфиденциальное и сведения о третьих лицах замаскированы метками с сохранением последовательности, контекста и полноты. Корень репо уже собран для ревьюера (7.1); `workflow/` — вторая дверь README.

Как идёт ([D-0037](decisions/D-0037-finish-acceleration-lane-d-docs-parallel.md)): две части одной scratchpad `workflow-export`. **Подготовка — сейчас, дорожка D**, worktree `/home/<user>/projects/maddevs-lane-workflow` (`.claude` — симлинк на базу основного каталога): исследование, план, скрипты маскирования, индекса сессий и сборки `workflow/` в `/home/<user>/projects/maddevs/.claude/tools/workflow-export/` (на диске, вне репо и вне git знания), пробный прогон в каталог вне репо (`/tmp/claude-1000/workflow-dry/` или scratchpad сессии) и самопроверка маски — ноль совпадений. В репо подготовка ничего не коммитит; ветку не создаёт. Чеклист плана заканчивается шагом «финальный прогон — по запуску штаба», после пробного прогона сессия останавливается с отчётом. **Финал — после приёмки 7.1**: штаб открывает `/continue .claude/scratchpad-workflow-export.md` — прогон на полном наборе сессий, самопроверка, ветка `docs/workflow-export` от `origin/main`, коммит, слияние. Сейчас идут другие сессии (4.2, затем 5.3, 6.2, 7.1): их транскрипты растут — скрипты должны быть повторяемыми, индекс — пересобираться целиком. `.claude/knowledge/evidence.md` заполняет штаб по мере приёмки.

Читать — только это:
- План `.claude/knowledge/roadmap.md`: § «8.1 Workflow и экспорт сессий», § «Как пользоваться», § «Штаб: приёмка подфазы».
- Решения: `.claude/knowledge/decisions/D-0019-curated-workflow-publication.md` (состав `workflow/`, что не публикуется), `.claude/knowledge/decisions/D-0016-sessions-export-masked-in-repo.md` (маскирование, публичный репо, лимиты GitHub), `.claude/knowledge/decisions/D-0036-agents-role-sessions-vs-subagents.md` (позиция владельца о роли агентов — раздел `workflow/README.md` и счётчики субагентов в индексе).
- Источники снимка: `.claude/knowledge/decisions/`, `.claude/knowledge/roadmap.md`, `.claude/knowledge/evidence.md`, `.claude/CLAUDE.md`, `.claude/rules/`, `qa/int/`, `qa/unit/`.
- Сессии: каталог `~/.claude/projects/-home-<user>-projects-maddevs/` — файлы `.jsonl` главных сессий; у сессии рядом каталог с тем же именем: `subagents` (JSONL субагентов и `.meta.json` с `agentType`, `description`, `toolUseId`) и `tool-results`. Сессии, открытые не из корня проекта, — поиск по `~/.claude/projects` по слову payrecon.

Устройство файлов: `/compact` историю не удаляет — тот же файл и `sessionId`, строка `system/compact_boundary` (trigger, preTokens, postTokens) и сгенерированное сообщение `isCompactSummary: true` — это не запрос владельца: пометить в индексе и маскировать наравне; после границы `parentUuid: null`, поэтому экспортируется сырой JSONL целиком, не вид после `--resume`.

Выяснить: полный список сессий задания и их соответствие подфазам (первое сообщение, дата); размер файлов против лимитов GitHub (100 МБ — отказ, 50 МБ — предупреждение) и как сжать или поделить крупные без потери порядка; шаблоны маскирования — собрать поиском по самим файлам и по снимку `workflow/`, не по памяти (почта, имя, личные пути и имена файлов, домены и проекты работодателя и клиентов, токены); как маскировать, не ломая JSON и порядок событий; как доказать полноту маски (повторный поиск по шаблонам — ноль совпадений); как заполнить колонку «Транскрипт» `evidence.md` (файл экспорта и строка доказательства). Скрипты сборки и маскирования — в scratchpad сессии, вне репо.

Готово: в `main` — `workflow/` по D-0019 (README, decisions, roadmap, evidence с транскриптами, agent-instructions, qa-tests, sessions с `INDEX.md` и `INDEX.json`); отчёт самопроверки маски — ноль совпадений до коммита; корневой README ведёт в `workflow/`; в `workflow/` нет сырых scratchpad'ов, брифингов, `testing.yml` и снимков центров.

Дальше: брифинг под слагом `workflow-export`; без открытых вопросов — `/plan` в этой сессии: слаг `workflow-export`, ветка `docs/workflow-export` от `origin/main` (создаётся только в финале), tdd `none`, риск high (публичный репо — утечка необратима: коммит только после зелёной самопроверки). Подготовка завершается пробным прогоном и отчётом; `/continue` финала открывает штаб, не эта сессия. Закрытие подфазы: git — `.claude/rules/git.md` (слияние ветки в `main` `--no-ff`, `git push origin main`); статус `done` и строка «Журнала фаз» — `.claude/knowledge/roadmap.md` § «Сквозные правила (каждая подфаза)». Переходы — строго `.claude/rules/sessions.md`: каждую следующую сессию цепочки (`/test red`, `/continue`, `/test` после `/qa-transfer`, исправление) открывай сам через `/new-session` с готовым промтом; промт владельцу для вставки не выдавать; конвейер не использовать.
```

#### 8.2 Приёмка глазами рекрутера и передача

Цель: принять сдачу так, как её примет проверяющий: только то, что в git, только Docker на хосте, никакого центра
тестирования, `uv`, `~/.claude`, локальных `.env` и кэшей; затем передать.
Входит: клон `origin/main` в новый каталог вне рабочего дерева; шаги README буквально; `docker compose up` с нуля
(без локальных образов проекта — `--build`, чистые тома); основной сценарий руками в браузере; набор acceptance
контейнером; проверка `workflow/`: ссылки живые или помечены «локальный центр», индекс сессий сходится с файлами;
поиск утечек по всему репо и истории git (секреты, личные пути, `~/.claude` как требование, имена третьих лиц,
повторная самопроверка маски); протокол приёмки: шаг → ожидание → факт. Найденный дефект — не чинить в приёмке:
строка протокола, возврат в подфазу-владельца (ветка `fix/<слаг>`, тот же цикл), затем приёмка заново с нуля.
Затем: текст письма рекрутеру; досылка — хвосты сессий 8.1 и 8.2 тем же скриптом маскирования последним коммитом. Сессия не может выгрузить собственный транскрипт целиком, поэтому самый последний коммит хвостов делает штаб после завершения сессии 8.2: одна команда скриптов `.claude/tools/workflow-export/` (полная пересборка `workflow/sessions/` и индекса), самопроверка маски — ноль совпадений, коммит, merge; затем письмо. Отдельной подфазы нет.
Готово, когда: протокол приёмки без открытых дефектов, всё с чистого клона; письмо готово, владелец отправил;
статус всех подфаз `done`.
Документация: протокол приёмки — в docs; итог — «Журнал фаз», финальная строка.

```
/plan Подфаза 8.2 «Приёмка глазами рекрутера и передача» глобального плана payrecon.

Срок и порядок ([D-0038](decisions/D-0038-hq-auto-acceptance-plan-without-investigate.md), решение владельца): сразу план, без `/investigate`; предел сдачи ≈03:40 — приёмка из клона, письмо и досылка хвостов должны уложиться к ≈03:25. Хвосты: прогон скриптов `/home/<user>/projects/maddevs/.claude/tools/workflow-export/` (`README.md` там же) в worktree `/home/<user>/projects/maddevs-lane-workflow` — ветка `docs/sessions-tail` от свежего `origin/main`, самопроверка 0 совпадений до и после `git add`, merge по `.claude/rules/git.md` § «Параллельные дорожки»; самый последний коммит хвостов (с транскриптом этой сессии) делает штаб после её завершения. Маска — выборочная проверка штаба по `3de0ba6`: в `workflow/sessions` остались `<infra-7>-*` и `<infra-8>` (≈350 вхождений — описания навыков и глобальный `CLAUDE.md` в системных сообщениях; <infra-14> — от работодателя) и частично маскированная почта `us***@gmail.com`: до прогона хвостов — окно владельцу «добавить `<infra-7>`, `<infra-8>` в семена маски (`config.json` `seeds`) / оставить», рекомендация — добавить. Номера подфаз в `docs/acceptance.md:52,79` — не трогать без слова владельца.

Суть: финал. Принять сдачу так, как её примет проверяющий: только содержимое git и Docker на хосте — без `~/.claude/testing`, `qa/`, `uv`, локальных `.env`, кэшей и образов проекта; рабочее дерево `/home/<user>/projects/maddevs` не используется. Клон `origin/main` в новый каталог `/home/<user>/projects/payrecon-acceptance`; шаги README буквально; `docker compose up --build` с чистыми томами; основной сценарий руками в браузере; `tests/acceptance` контейнером; `workflow/` глазами ревьюера (ссылки живые или помечены «локальный центр, не публикуется», `sessions/INDEX.json` сходится с файлами, `evidence.md` ведёт в транскрипты); поиск утечек по репо и истории git (секреты, личные пути, почта кроме автора коммитов, имена третьих лиц, `~/.claude` как требование к проверяющему; повторная самопроверка маски `workflow/`). Протокол: шаг → ожидание → факт (вывод команды, скриншот). Дефект в приёмке не чинится: строка протокола, возврат в подфазу-владельца (ветка исправления с префиксом `fix/`, названная по дефекту, тот же цикл), затем приёмка заново с нуля. После приёмки — текст письма рекрутеру (ссылка на репо, две двери README, где «одна проверка», как запустить) и досылка хвостов сессий 8.1 и 8.2 в `workflow/sessions/` тем же скриптом маскирования; отправку делает владелец.

На входе: закрыты 1.1–8.1; README, `docs/`, `tests/acceptance`, `workflow/` в `origin/main`; скрипт маскирования 8.1 — путь в `.claude/scratchpad-workflow-export.md`.

Читать — только это:
- План `.claude/knowledge/roadmap.md`: § «8.2 Приёмка глазами рекрутера и передача», § «Требования ТЗ → подфазы» (R1–R9).
- Решения: `.claude/knowledge/decisions/D-0007-acceptance-suite-in-repo.md` (на хосте только Docker), `.claude/knowledge/decisions/D-0016-sessions-export-masked-in-repo.md`, `.claude/knowledge/decisions/D-0019-curated-workflow-publication.md`.
- Репо в клоне: README, `docs/`, `docker-compose.yml`, `tests/acceptance`, `workflow/`.

Выяснить: как гарантировать чистоту (своё имя проекта compose, `docker compose down -v`, сборка без кэша, свободные порты рядом с dev-стендом); какие шаги README и сценарии ТЗ проходим и чем фиксируем факт; как искать утечки по всей истории git (`git log -p`, поиск по шаблонам 8.1); как дослать хвосты сессий, не нарушив индекс.

Не входит: исправление найденного (возврат в подфазу-владельца).

Готово: протокол приёмки без открытых дефектов, всё с чистого клона; протокол — в `docs/` через ветку; письмо рекрутеру готово; хвосты сессий 8.1 и 8.2 досланы последним коммитом после зелёной самопроверки маски.

Дальше: брифинг под слагом `recruiter-acceptance`; без открытых вопросов — `/plan` в этой сессии: слаг `recruiter-acceptance`, ветка `docs/recruiter-acceptance` от `origin/main`, tdd `none`, риск high (публичный репо, последний коммит — досылка сессий). Закрытие: git — `.claude/rules/git.md` (слияние ветки в `main` `--no-ff`, `git push origin main`); статус `done` и финальная строка «Журнала фаз» в `.claude/knowledge/roadmap.md`. Переходы — строго `.claude/rules/sessions.md`: каждую следующую сессию цепочки (`/test red`, `/continue`, `/test` после `/qa-transfer`, исправление) открывай сам через `/new-session` с готовым промтом; промт владельцу для вставки не выдавать; конвейер не использовать.
```

## Журнал фаз

| Дата | Подфаза | Что | Ссылка |
|---|---|---|---|
| 2026-12-21 | план | глобальный план: 8 фаз, 14 подфаз; решения D-0001…D-0008 | этот файл |
| 2026-12-21 | план | промты переписаны самодостаточными: суть, вход, «Читать — только это» с точными ссылками, готовность, параметры `/plan`; без плейсхолдеров | этот файл |
| 2026-12-21 | план | Stripe test mode пересмотрен и отвергнут, мок остаётся; порт оператора — по форме PaymentIntents/Events ([D-0009](decisions/D-0009-embedded-payment-form-mock.md)) | этот файл |
| 2026-12-21 | план | платёжная страница сверена с ТЗ: два уровня статуса, истечение, Idempotency-Key ([D-0010](decisions/D-0010-payment-page-status-expiry.md)) | этот файл |
| 2026-12-21 | план | оценки в человеко-часах сняты; форма карты встроена в страницу магазина ([D-0009](decisions/D-0009-embedded-payment-form-mock.md) вместо [D-0003](decisions/D-0003-payment-operator-mock-service.md)); B11–B14 из сверки с центром архитектуры | этот файл |
| 2026-12-21 | 1.1 | done: сервисы `shop` и `paymock` (роль `api`, health/ready, пустая ревизия своей схемы), import-linter на оба (`4 kept`, пробы нарушений ломают контракты), `docker-compose.yml` (postgres 18, nats JetStream, одноразовые миграции, api на 8000/8001), CI гейтов; merge `f5f9739` — Actions failure: у `setup-uv` нет тега `v10`, fix `82b04b4` (пин на коммит v10.4.2) — Actions success, run 50751076734 | `.claude/scratchpad-service-skeletons.md` § Decisions Log |
| 2026-12-21 | 1.1 | accepted (штаб, A1–A8): merge `f5f9739` + fix `82b04b4` в `origin/main`, ветки задач на remote нет; Actions run 50751076734 — success; плейсхолдеров каркаса нет; доказательства гейтов, проб import-linter и compose (health/ready 200, ready 503 без postgres) — в Decisions Log scratchpad; `kb check` зелёный | `.claude/scratchpad-service-skeletons.md` |
| 2026-12-21 | 1.2 | done: контракт `.claude/testing.yml` (kit 3.8.1), `qa/` и стенд `payrecon-qa` (`qa-shop` 18481, `qa-paymock` 18482, БД 15481, NATS; один qa-образ из корневого `uv.lock`) — `make stand-up` healthy, `kit-selftest` 35 passed; `make migrate-check` — ожидаемый красный «head migrations created no table» по [D-0011](decisions/D-0011-migrate-check-deferred.md), зелёный переносится в «Готово» 2.1, отзыв в inbox центра; `tests/acceptance` smoke (health/ready обоих сервисов) — 4 passed контейнером, красный при остановленном `paymock-api`; healthcheck API в dev-compose; `docs/testing.md`. Открытые `null # не установлено`: `api_contract.auth`, `auth_levels`, `soft_delete`, `pagination.applies_to`, `isolation.prefixes`, `openapi.schemathesis` (qa-fuzz, `TOKEN_CMD`); пустые `mockable`, `mutation.targets` — закрываются с первых ручек и таблиц (2.1) | `.claude/scratchpad-qa-install-acceptance.md` § Decisions Log |
| 2026-12-21 | 1.2 | accepted (штаб, A1–A8): merge `8458a95` в `origin/main`, ветки задачи на remote нет, `qa/` и `GNUmakefile` вне git; Actions run 50756766423 — success; доказательства stand-up, kit-selftest 35 passed, acceptance 4 passed и красный без paymock — в Decisions Log scratchpad; отступления от «Готово» оформлены решениями владельца: красный `migrate-check` — [D-0011](decisions/D-0011-migrate-check-deferred.md) (зелёный перенесён в «Готово» 2.1), слияние без `make verify` — [D-0012](decisions/D-0012-verify-deferred-1-2.md) (verify proven обязателен с 2.1); B2 закрыт | `.claude/scratchpad-qa-install-acceptance.md` |
| 2026-12-21 | план | промт 2.1 дополнен по приёмке 1.2: закрыть `null` контракта тестирования до `/test red`, термины «стенд» и «acceptance» в глоссарий | этот файл |
| 2026-12-21 | 2.1 | done (реализация; `/qa-transfer` → `/test` → слияние — следом): `shop` — покупатели и счета (сид), demo-вход JWT с ключом в памяти `api` ([D-0013](decisions/D-0013-demo-login-ephemeral-key.md)), каталог (сид), заказы с суммой из каталога и границей владельца; ручки `/api/shop/v1/{demo/customers,demo/login,products,orders,orders/{id}}`; ревизии структуры `71deeab265b0` и сида `917e2ccb5284`; `kit.auth.NoRevocations`, следы `identity` сняты (B3). Красный S1 — 60 int-тестов до кода, `make red-check` — 60 passed; `make test` — 87 passed; `make migrate-check` — OK (new source, [D-0011](decisions/D-0011-migrate-check-deferred.md)); `make verify` ещё не proven: живые мутанты домена (`extra` у `Money`, цена > 0 у `Product`) и `mutation.targets` с `errors.py` — закрывает `/test`; отступления — Decisions Log | `.claude/scratchpad-customers-catalog-orders.md` § Decisions Log |
| 2026-12-21 | 2.1 | accepted (штаб, A1–A8): merge `67ab6d5` в `origin/main` (дерево = `d3dbcaf`, на котором `make verify` proven 15:05, полный: test 115 passed, red 60, mutate money/order/product 100 %, migrate-check OK); ветки задачи на remote нет, `qa/` вне git; Actions run 50766375541 — success; D-0013, D-0014 — выбор владельца; B3 закрыт. Замечания: строка реализатора выше осталась промежуточной («verify ещё не proven») — итог в этой строке; scratchpad `customers-catalog-orders` не переведён в `status: done` (чеклист закрыт); `.schemathesis/` не в `.gitignore` — в `open-issues.md` | `.claude/scratchpad-customers-catalog-orders.md` § Результат /test |
| 2026-12-21 | план | B1 закрыт ответом рекрутера ([D-0016](decisions/D-0016-sessions-export-masked-in-repo.md)): метки вместо сведений о третьих лицах с сохранением порядка, контекста и полноты; экспорт — в публичном репо; 8.2 переведена на ветку `docs/sessions-export-handover`, риск high | этот файл |
| 2026-12-21 | 2.2 | done: `shop` — `Account`, лента `ledger_entries` (сумма со знаком, [D-0015](decisions/D-0015-ledger-signed-amount.md)), оплата заказа из баланса под `FOR NO KEY UPDATE` счёта (порядок «счёт → заказ», идемпотентно по заказу, `insufficient_funds`, 503 `busy`), `CreditTopUp` без входа (до 4.1); ручки `POST /orders/{id}/pay`, `GET /account`, `GET /account/ledger`; ревизия `61ddd1055652` (+ `fillfactor = 70` у `accounts`). Красный S1 — 43 теста; S3: R9 — `test_shop_constraints` c8–c14, NOP по слепым зонам (блокировка счёта, владелец, `busy`, знак `delta`, выборки счёта и ленты, ревизия), fuzz E1–E3 без новых находок, `migrate_seed.sql` + `migrate_verify.sql` (I1, `fillfactor`). `make verify` proven, полный: 192 passed, red 43, mutate money/order/account/ledger 100 %, migrate-check на данных; merge `debeae6` в `origin/main`, ветки задачи на remote нет, `qa/` вне git; Actions — не проверены из сессии (`gh` без входа) | `.claude/scratchpad-ledger-order-payment.md` § Результат /test |
| 2026-12-21 | 2.2 | accepted (штаб, A1–A8): merge `debeae6` в `origin/main` (дерево = `5cd4b06`); Actions run 50779308364 — success (реализатор не проверял — проверено штабом); красный записан 15:41 до первого коммита кода 15:47, `make verify` proven 16:19 на влитом дереве; проверка ТЗ R7 — `qa/int/shop/test_order_payment.py` (100.00, две оплаты по 80.00 → один `paid`, `insufficient_funds`, баланс 20.00 = сумма проводок); D-0015 — выбор владельца; scratchpad `done`, Issues пуст | `.claude/scratchpad-ledger-order-payment.md` |
| 2026-12-21 | план | «Сквозные правила», Git: проверка Actions через публичный API без `gh` — в 2.2 реализатор её пропустил | этот файл |
| 2026-12-21 | план | пагинация ([D-0018](decisions/D-0018-offset-pagination-sync-feed.md), владелец): единый limit/offset, включая ленту сверки (согласовано с [D-0017](decisions/D-0017-paymock-event-feed-offset.md)); правило `rules/pagination.md`; переделка кита и четырёх списков `shop` — в объёме 3.1; центр — `/arch-update` после приёмки 3.1 | этот файл |
| 2026-12-21 | план | сдача по [D-0019](decisions/D-0019-curated-workflow-publication.md) (владелец): корень — для ревьюера, `workflow/` — отобранный процесс; 8.1 → «Workflow и экспорт сессий» (слаг `workflow-export`), 8.2 → «Приёмка глазами рекрутера и передача» (чистый клон проверяет и `workflow/`, затем письмо и досылка хвостов сессий); `knowledge/evidence.md` — строку пишет штаб при `accepted`, заполнен за 1.1–2.2 | этот файл |
| 2026-12-21 | план | дорожки A–D и сокращения ([D-0020](decisions/D-0020-parallel-lanes-and-cuts.md)): 5.x → 5.1, 5.2, 5.3; 6.x → 6.1, 6.2; 7.1 зависит от 5.3 и 6.2; 4.1 добавляет demo-покупателей; `rules/git.md` § «Параллельные дорожки». Переходы между сессиями — только `/new-session` ([D-0021](decisions/D-0021-sessions-via-new-session.md)): `rules/sessions.md` в `always_rules`, раздел `CLAUDE.md`, «Как пользоваться», «Сквозные правила», строка «Переходы» во всех промтах | этот файл |
| 2026-12-21 | 3.1 | done: `paymock` — платёж по ключу магазина (`Idempotency-Key`, `ON CONFLICT` + чтение, повтор — текущее состояние), публичное подтверждение тестовой картой по `client_secret` (чужой секрет — 404, отказ карты — исход `failed`), лента событий limit/offset без пропусков (`seq` под advisory-блокировкой, [D-0017](decisions/D-0017-paymock-event-feed-offset.md)); ревизия `3a1f0c9d7b52`; пагинация [D-0018](decisions/D-0018-offset-pagination-sync-feed.md) — offset-примитивы кита, четыре списка `shop` (breaking, docs-дельта), курсор из кита удалён, [D-0014](decisions/D-0014-empty-cursor-first-page.md) → superseded. Merge `7ecb6eb` в `origin/main`, Actions run 50793942220 — success; красный 141 тест до кода; `make verify` proven 17:47 (полный: 388 passed, red, mutate payment 93.42 % с 5 эквивалентными, money и card — 100 %, migrate-check); fuzz green — 8 исключений по окну владельца; NOP — все `Enforced at` слепых зон и ограничения БД. Не тестом: 503 `busy` ленты (xdist), номер карты в логах — проходом по коду | `.claude/scratchpad-paymock-payments.md` § Результат /test |
| 2026-12-21 | 3.1 | accepted (штаб, A1–A8): merge `7ecb6eb` в `origin/main` (дерево = `8f32a6f`); Actions run 50793942220 — success; красный записан 17:04 до первого коммита кода 17:07, `make verify` proven 17:47 на влитом дереве (388 passed, мутации payment 93.42 % с 5 эквивалентными, money и card 100 %, migrate-check); breaking API `shop` задокументирован (`docs/web`, `docs/qa`); D-0014 → superseded; scratchpad `done`, Issues пуст | `.claude/scratchpad-paymock-payments.md` |
| 2026-12-21 | 5.1 | done: SPA `frontend/` — Vite 8, React 19, TS 5.9 (пин из-за peer `openapi-typescript`), React Router 8, Oxlint с правилами хуков; вход demo-покупателем (JWT в `sessionStorage`, сброс на 401), каталог «Купить» = заказ + оплата, заказы limit/offset, три исхода оплаты, баланс в шапке, пополнение: dev-маршрут прокси Vite с ключом магазина → форма тестовой карты → статус «у оператора»; типы из OpenAPI (`src/api/generated`); стенд `payrecon-lane-b` ([D-0028](decisions/D-0028-lane-b-own-stand.md)). Проверки: `npm run build`, `npm run lint` зелёные, `sk_test` и dev-маршрута в `dist` нет; сценарий [D-0027](decisions/D-0027-spa-pay-success-deferred.md) headless на стенде lane-b — 16/16 (вход, `insufficient_funds` из каталога и заказов, 4242 оплачено, повтор — 409, 0002 отказ, не тестовая — 422, номер карты не в storage и консоли, рестарт `shop-api` → 401 → вход); `docs/frontend.md`. Merge `28aea87` в `origin/main` без checkout `main`, ветки задачи на remote нет; Python-гейты (ruff, format, lint-imports) зелёные; Actions run 50801427818 — success | `.claude/scratchpad-spa-core.md` § Decisions Log |
| 2026-12-21 | 5.1 | accepted (штаб, A1–A8): merge `28aea87` в `origin/main` (дерево = `1dad850`, ветка от `7ecb6eb`, 8 фазовых коммитов, без трейлеров); ветки задачи на remote нет; `.env` и `qa/` в merge нет — только `frontend/.env.example` с публичным dev-ключом `sk_test_payrecon_dev` (тот же, что в `.env.example` и `docker-compose.yml` с 3.1); Actions run 50801427818 — success; tdd `none`, проверки — сборка, линт, сценарий 16/16 на стенде lane-b; успешная оплата вживую перенесена в 5.3 по [D-0027](decisions/D-0027-spa-pay-success-deferred.md), свой стенд — [D-0028](decisions/D-0028-lane-b-own-stand.md), оба — выбор владельца; `docs/frontend.md` есть; scratchpad `done`, чеклист закрыт; `kb check` — 0 | `.claude/scratchpad-spa-core.md` |
| 2026-12-21 | план | промт 5.2 сверен с итогами 5.1: стенд дорожки B — свой ([D-0028](decisions/D-0028-lane-b-own-stand.md)), пересборка после изменения compose в 6.1 ([D-0022](decisions/D-0022-lane-c-compose-isolation.md)), оплата через nginx — до `insufficient_funds` ([D-0027](decisions/D-0027-spa-pay-success-deferred.md)), выяснить вид страницы пополнения в контейнере | этот файл |
| 2026-12-21 | 6.1 | done: `tests/acceptance` — покупатели прогона SQL через psycopg ([D-0023](decisions/D-0023-acceptance-customers-via-sql.md)) и demo-вход, клиенты `shop`/`paymock`/`paymock_short_ttl`, ключ магазина; сценарии S1–S6: 401 без токена и с мусорным (`token_missing`/`token_invalid`, `api_key_missing`), чужой заказ 404 как несуществующий, сумма из каталога и 422 на `amount`, `insufficient_funds` без записи (I3), платёж оператора 4242/0002 и идемпотентный create, 409 финального и истёкшего (оба кода, [D-0022](decisions/D-0022-lane-c-compose-isolation.md), [D-0024](decisions/D-0024-paymock-delivery-polling.md)); `python -m load` (профиль `load`, пороги — жёсткие и бюджет); compose — `PUBLISH_*_PORT`, `${IMAGE_TAG:-dev}`, `paymock-api-short-ttl` (без `.env` конфиг по умолчанию совпадает с прежним); `docs/acceptance.md`, `.schemathesis/` в `.gitignore`. Свежий стенд `payrecon-lane-c`: 19 passed два прогона подряд, красный по каждому S1–S6 на неверном ожидании; нагрузка 50/50/30 с — 68.5 rps, 0 unexpected/5xx/503, p95 2055 мс > бюджета 500 — FAIL, владелец принял как упор в железо хоста (колено: 10 — PASS, 25 — FAIL). Гейты ruff/format/pyright/lint-imports зелёные; merge `451754c` в `origin/main` без checkout `main`, ветки задачи на remote нет; Actions run 50801889585 — success | `.claude/scratchpad-acceptance-harness.md` § Decisions Log |
| 2026-12-21 | 6.1 | accepted (штаб, A1–A8): merge `451754c` в `origin/main` поверх 5.1 (ветка от `7ecb6eb`, 6 фазовых коммитов, без трейлеров; разница merge и ветки побайтно равна диффу 5.1 — ручных правок при слиянии нет); ветки задачи на remote нет; `.env` и `qa/` в merge нет, `.schemathesis/` в `.gitignore`; Actions run 50801889585 — success; tdd `none`, проверки — 19 passed два прогона подряд на свежем `payrecon-lane-c`, красный по каждому S1–S6; [D-0022](decisions/D-0022-lane-c-compose-isolation.md), [D-0023](decisions/D-0023-acceptance-customers-via-sql.md) — выбор владельца; scratchpad `done`, чеклист закрыт. Замечание: нагрузка 50/50/30 с — p95 2055 мс > бюджета 500 (FAIL принят владельцем как упор в хост; колено 10 — PASS, 25 — FAIL, один uvicorn ≈ 70–90 rps) — пункт в `open-issues.md` к 6.2 и 7.1 | `.claude/scratchpad-acceptance-harness.md` |
| 2026-12-21 | 5.2 | done: `/history` — «Доступно» (`balance`, перечитывается при входе) и лента `GET /account/ledger` страницами по 20 (дата, причина по `kind` со ссылкой на `/orders`, сумма со знаком, остаток после); строки ленты вживую — с 4.1 ([D-0029](decisions/D-0029-spa-ledger-rows-deferred.md)), вёрстка проверена подменой ответа; контейнер `frontend` (node:22-alpine → nginx-unprivileged 1.30.5, uid 101, :8080): прокси `/api/shop/`, `/api/paymock/` через `resolver 127.0.0.11` + переменная, SPA fallback, кэш assets; сервис `frontend` последним в `docker-compose.yml` (`PUBLISH_FRONTEND_PORT`, `IMAGE_TAG`, ждёт healthy API); сценарий 5.1 через nginx на стенде lane-b — до `insufficient_funds`, пересоздание `shop-api` → 401 и «Сессия истекла», 5xx нет, `sk_test` в образе нет; `.github/workflows/frontend.yml` (lint, build, проверка ключа, docker build); B9 — раздача nginx закрыта; merge `ddb37c4` — Actions gates 50805853218 и frontend 50805853221 success. Владельцу: дорожке C — `PUBLISH_FRONTEND_PORT=28080` в env-наборе стенда | `.claude/scratchpad-spa-history.md` § Decisions Log |
| 2026-12-21 | 5.2 | accepted (штаб, A1–A8): merge `ddb37c4` в `origin/main` (дерево = `645e0f0`, ветка от `451754c`, 5 фазовых коммитов, без трейлеров); ветки задачи на remote нет; `.env`, `qa/`, `docker-compose.local.yml` в merge нет; Actions gates 50805853218 и frontend 50805853221 — success; tdd `none`, проверки — сценарий 5.1 через nginx на стенде lane-b, `sk_test` в образе нет; строки ленты вживую — в 5.3 по [D-0029](decisions/D-0029-spa-ledger-rows-deferred.md) (выбор владельца); `docs/frontend.md` дополнен; scratchpad `done`, чеклист закрыт. К 6.2: стенду дорожки C — `PUBLISH_FRONTEND_PORT=28080` (сервис `frontend` теперь в compose) | `.claude/scratchpad-spa-history.md` |
| 2026-12-21 | 3.2 | done: `paymock` — вебхуки событий платежа с подписью кита (`kit.webhooks`, `t=…,v1=…` HMAC-SHA256), тело = элемент ленты; доставка опросом таблиц ([D-0024](decisions/D-0024-paymock-delivery-polling.md)): `webhook_deliveries` в транзакции события, диспетчер раз в 1 с (`claim_due`, MATERIALIZED CTE + `SKIP LOCKED`, аренда), воркер шлёт вне транзакции и пишет исход только для той же попытки; повторы 5 × 10 с/1 мин/5 мин/30 мин (B8 — допущение); правила сбоев `deliver`/`drop`/`delay` (специфичность, `remaining`, soft delete); панель по ключу магазина ([D-0025](decisions/D-0025-paymock-panel-merchant-key.md)): `POST/GET/DELETE /fault-rules`, `GET /webhook-deliveries`, `POST /events/{id}/redeliver` мимо правил ([D-0026](decisions/D-0026-manual-redelivery-bypasses-faults.md)); истечение — сверка раз в 2 с, `confirm` на `expired` → `payment_expired`; роли `worker` и `scheduler`, `httpx2` в рантайм кита (B11), ревизия `12d3def76534`. Тесты red-first: 53 красных до кода (`red-check` proven на финальном дереве), S3 — +4 файла (N1 и аренда, CHECK новых таблиц, OpenAPI границ, детали домена), NOP по слепым зонам, мутации `faults`/`deliveries`/`payment`/`kit.webhooks` — 100%; fuzz нашёл дефект схемы `FaultRuleIn` (сырые `ge`/`le`) — исправлен `2f56928`, 2 отклонения приняты владельцем в `qa/fuzz/exclusions.yml`; `make verify` proven (`red` — NOTE: после слияния `origin/main` merge-base не предок записи, отзыв в центр); merge `8cbe1a1` в `origin/main` (`--no-ff`), ветки задачи на remote нет | `.claude/scratchpad-paymock-webhooks.md` § Результат /test |
| 2026-12-21 | 3.2 | accepted (штаб, A1–A8): merge `8cbe1a1` в `origin/main` (дерево = `2f56928`); внутри ветки — слияние `origin/main` `4265372` без ручных правок (`git merge-tree` = дерево коммита); ветки задачи на remote нет, трейлеров нет, `.env` и `qa/` в merge нет (`.env.example` — dev-значения); Actions run 50816163747 — success; красный: t1 закрыт 18:34 до первого коммита кода 18:36, перезаписан 19:08 на базе `7ecb6eb` без кода (`impl_clean`) по окну владельца после правки только данных тестов — те же 53 nodeid, `red-check` proven на финальном дереве; `make verify` proven 19:51 на дереве `2f56928` (test, migrate-check, мутации `faults`, `deliveries`, `payment`, `kit.webhooks` — 100 %); шаг `red` в verify — advisory «post-hoc» из-за слияния `origin/main` в ветку (отзыв в центр тестирования подан реализатором); fuzz нашёл дефект `FaultRuleIn` — исправлен; `httpx2` в рантайме кита (B11) обоснован; D-0024…D-0026 — выбор владельца; scratchpad `done`. Промт 4.1 сверен: путь и секрет вебхука, `kit.webhooks`, клиент, D-0024, D-0029, слияние дорожки A | `.claude/scratchpad-paymock-webhooks.md` |
| 2026-12-21 | 4.1 | done: `shop` — пополнение через `paymock`: `POST /top-ups` (`Idempotency-Key` свой у покупателя, пределы 1.00–10 000.00 [D-0032](decisions/D-0032-top-up-amount-limits.md), Tx1 → оператор → Tx2, `client_secret` не хранится [D-0031](decisions/D-0031-client-secret-not-stored.md)), `GET /top-ups`, `GET /top-ups/{id}`; приём вебхука `POST /webhooks/operator` — подпись до разбора, inbox кита и журнал строкой на приём ([D-0030](decisions/D-0030-webhook-inbox-journal.md), правило `rules/webhooks.md`, B12 закрыт), общий шаг расчёта `SettleTopUp` (I4); ревизии `4b1c7e9a2d50` (top_ups, webhook_events, inbox, FK леджера) и `c27e5f0a9b13` (сид 4 покупателей). Тесты red-first: 76 красных до кода, `red-check` proven; S3 — +21 тест прохода по коду (N1 — чужой платёж, повторы `created`/финального, нечитаемый ответ оператора, нечисловая сумма, `updated_at`), NOP 24 теста по всем `Enforced at`, мутации `top_up.py` 100 %; fuzz — 3 отклонения приняты владельцем в `qa/fuzz/exclusions.yml`; `mockable: operator_http` в контракте; `make verify` proven (708 passed); merge `cc555ea` в `origin/main` (`--no-ff`), ветки задачи на remote нет; Actions run 50833687747 — success | `.claude/scratchpad-top-up-webhook.md` § Результат /test |
| 2026-12-21 | 4.1 | accepted (штаб, A1–A8): merge `cc555ea` в `origin/main` (дерево = `4005c20`, ветка от `8cbe1a1`, 7 фазовых коммитов, без трейлеров); ветки задачи на remote нет; `.env` и `qa/` в merge нет (`.env.example` — dev-значения `OPERATOR_*`); Actions run 50833687747 — success; красный 76 тестов записан 20:37 на `8cbe1a1` — до первого коммита кода 20:41, `make verify` proven 21:24 на дереве `4005c20` (full, 708 passed, шаг `red` — «76 были красными до кода», мутации `top_up.py` 100 %, migrate-check на данных); D-0030…D-0032 — выбор владельца; `docs/web`, `docs/qa` по новым ручкам; scratchpad `done`. Промт 4.2 сверен: лента limit/offset по `seq`, `SettleTopUp`, `late` и журнал D-0030, панель сбоев, правила вебхуков и фона, слияние дорожки A | `.claude/scratchpad-top-up-webhook.md` |
| 2026-12-21 | 4.2 | done: `shop` сам читает ленту `paymock` — расписание (роли `worker`/`scheduler`, окно свежести 10 с) и ручка панели «сверить сейчас» по `SHOP_PANEL_KEY` ([D-0033](decisions/D-0033-shop-reconciliation-panel-key.md), [D-0034](decisions/D-0034-manual-reconciliation-sync-no-grace.md)); восстановление общим `SettleTopUp` (`credited_via = reconciliation`, `recovered_by_run_id`), поздний вебхук — `late`; мьютекс запуска — блокировка курсора + уникальный индекс `running` + аренда; панель `/reconciliation/runs` (список, запуск, items с фильтром `action`); очистка inbox; ревизия `20261221_reconciliation`. Тесты red-first: 49 красных до кода, `red-check` proven; S3 — +3 файла (лента оператора в адаптере, сбой события → `failed`/`event_failed` и восстановление следующим запуском, `extra` отказа кредита), NOP по всем `Enforced at` слепых зон, мутации `reconciliation.py` 100 %, `top_up.py` 98 % (1 эквивалент); fuzz — 2 отклонения приняты владельцем (D-0018); обвязка `insert_running` — под блокировкой курсора (флак 500 в полном прогоне). `make verify` proven **точечно** (`PROVE_ONLY_THESE_SUITES=shop` + unit, решение владельца; полный прогон до того — test PASS, единственный FAIL — мутанты, закрыты); merge `70dcbf9` в `origin/main` (`--no-ff`), ветки задачи на remote нет; Actions run 50861384564 — на момент записи in_progress. Долг: флак 4.1 `test_top_up_flow` c2 (`late` от ручного запуска соседа), N1/N2 без теста | `.claude/scratchpad-reconciliation.md` § Результат /test |
| 2026-12-21 | план | позиция владельца о роли агентов в сдаче ([D-0036](decisions/D-0036-agents-role-sessions-vs-subagents.md)): реализация и тесты — в управляемой сессии, субагенты — разведка, оркестрация — штаб и дорожки; 8.1 — раздел `workflow/README.md` и счётчики субагентов в индексе сессий, 7.1 — фраза у двери «как делалось» | этот файл |
| 2026-12-21 | план | ускорение финала ([D-0037](decisions/D-0037-finish-acceleration-lane-d-docs-parallel.md)): дорожка D — подготовка 8.1 сейчас в worktree `maddevs-lane-workflow`, финал 8.1 — после 7.1; 7.1 — после 4.2 параллельно 5.3 и 6.2, слияние — после них; граф, статус, промты 7.1 и 8.1 | этот файл |
| 2026-12-21 | план | автоприёмка штабом и `/plan` без `/investigate` для 5.3, 6.2, 7.1 ([D-0038](decisions/D-0038-hq-auto-acceptance-plan-without-investigate.md)): штаб опрашивает `origin/main`, принимает влитую подфазу и сразу запускает следующую по графу; облегчённое закрытие 4.2 и урезание объёма отвергнуты | этот файл |
| 2026-12-21 | план | хвосты сессий после финала 8.1 (сессии 8.1, 8.2, штаб) — последним коммитом штаба после завершения 8.2 теми же скриптами дорожки D; отдельной подфазы нет | этот файл |
| 2026-12-21 | 4.2 | accepted (штаб, A1–A8, автоприёмка [D-0038](decisions/D-0038-hq-auto-acceptance-plan-without-investigate.md)): merge `70dcbf9` в `origin/main` (дерево = `330ec7c`, ветка от `cc555ea`, 8 фазовых коммитов, без трейлеров); ветки задачи на remote нет; `.env` и `qa/` в merge нет (`.env.example` — dev-значения `SHOP_*`); Actions run 50861384564 — success (проверено штабом); красный 49 тестов записан 22:13 на `cc555ea` — до первого коммита кода 22:19; `make verify` proven 23:44 точечно (`shop` + unit, решение владельца; изменены только `services/shop`, docs и compose — точечный набор покрывает дифф; полный прогон до того — test PASS), шаг `red` — «49 были красными до кода», мутации `reconciliation.py` 100 %, `top_up.py` 98 % (1 эквивалентный), migrate-check на данных; D-0033…D-0035 — выбор владельца; scratchpad `done`. Замечания: флак 4.1 `test_top_up_flow` c2 и N1/N2 без теста — в `open-issues.md`. Промт 5.3 сверен: свой стенд B, контракты панелей и ключи, D-0027/D-0029 | `.claude/scratchpad-reconciliation.md` |
| 2026-12-21 | 8.1 | подготовка готова (дорожка D, шаги s1–s6; проверено штабом): скрипты `.claude/tools/workflow-export/` (harvest, index, build, selfcheck; порядок — `README.md` там же), пробный прогон в `/tmp/claude-1000/workflow-dry` — 237 файлов, утечек 0, целостность 0; в репо ничего, worktree `maddevs-lane-workflow` чистый; файлы `*.local.*`, `manifest.json`, `selfcheck-report.md` содержат значения — не публикуются ([D-0039](decisions/D-0039-sessions-export-scope.md) — выбор владельца). Финал — шаг `final` через `/continue .claude/scratchpad-workflow-export.md` в worktree дорожки D после приёмки 7.1 | `.claude/scratchpad-workflow-export.md` |
| 2026-12-22 | 5.3 | done: пополнение SPA через `shop` — `POST /top-ups` с `Idempotency-Key` на попытку (тот же при повторе после сети/503, новый при правке суммы и отказе оператора), карта в `paymock`, два уровня статуса: «у оператора» и «на балансе» опросом `GET /top-ups/{id}` (15 с / 2 с), подсказка о сверке через 10 с без вебхука; история — вид «Пополнения» с «восстановлено сверкой» (`credited_via`; в строке ленты — ссылка, без N+1); панели `/panel/reconciliation` (синхронный «Сверить сейчас», 409 — опрос запуска, запуски и операции с `recovered`) и `/panel/faults` (правила `deliver`/`drop`/`delay` с выбором события, «Снять», журнал доставок с опросом `scheduled`, повторная доставка) вне сессии покупателя; ключи панелей — на прокси Vite и nginx под `/panel/api/` с белым списком путей ([D-0040](decisions/D-0040-spa-panel-keys-on-proxy.md)), nginx — шаблон `envsubst` с `NGINX_ENVSUBST_FILTER`, без env не стартует; dev-маршрут платежа удалён; CI фронта — ключей нет в `dist` и в образе, `nginx -t` на шаблоне. Демо «drop → pending → сверка → восстановлено → поздняя доставка → остаток прежний» и оплата заказа из баланса со строками ленты ([D-0027](decisions/D-0027-spa-pay-success-deferred.md), [D-0029](decisions/D-0029-spa-ledger-rows-deferred.md)) пройдены headless Chrome в двух вкладках на `npm run dev` и на контейнере :18490. Владельцу (не блокер): срока оплаты (`expires_at`) в ответах `shop` нет | `.claude/scratchpad-spa-top-up-panels.md` |
| 2026-12-22 | 5.3 | accepted (штаб, A1–A8, автоприёмка [D-0038](decisions/D-0038-hq-auto-acceptance-plan-without-investigate.md)): merge `aadc7df` в `origin/main` (дерево = `c7a86a2`, ветка от `70dcbf9`, 7 фазовых коммитов, без трейлеров); ветки задачи на remote нет; `.env`, `qa/`, `docker-compose.local.yml` в merge нет — только `frontend/.env.example` и умолчания dev-сервера Vite с публичными dev-ключами (как в корневом `.env.example`), в `dist` и образе ключей нет — проверка в CI фронта; Actions gates 50870191766 и frontend 50870191620 — success; tdd `none`, проверки — демо R3/R4 и оплата со строками ленты headless в двух вкладках на dev и контейнере; [D-0040](decisions/D-0040-spa-panel-keys-on-proxy.md) — выбор владельца; `docs/frontend.md`, `docs/web` дополнены. Замечания: шаг `final` scratchpad на момент приёмки открыт (сессия дописывает Actions и базу знаний); срока оплаты `expires_at` в ответах `shop` нет — в `open-issues.md` для ограничений 7.1 | `.claude/scratchpad-spa-top-up-panels.md` |
| 2026-12-22 | план | нагрузка сверх лесенки ([D-0043](decisions/D-0043-api-workers-shared-signing-key.md), владелец): исправление 6.3 — воркеры uvicorn у обоих API, ключ подписи demo-входа из env, соединения БД; 6.2 после влития 6.3 добавляет ступень 1000 и снимает лесенку заново; 7.1 сливается после 5.3, 6.2 и 6.3 | этот файл |
| 2026-12-22 | 6.3 | done: `shop-api` 4 и `paymock-api` 2 воркера uvicorn (`HTTP_WORKERS`, фабрика `create_app_from_env`, логирование в воркере); ключ demo-входа — `DEMO_AUTH_SIGNING_SEED` (сид Ed25519 hex, `kid` из открытого ключа, без значения — отказ старта, значение в ошибке скрыто); `max_connections` 200, бюджет ≤ 185; по запросу штаба — `POSTGRES_POOL_TIMEOUT_S` 5 с и таймаут пула → 503 `overloaded` + `Retry-After` вместо 500/504 (стенд: пул 1+0 — 260×503, 0×5xx). Стенд `payrecon-lane-scale`: acceptance 19 passed; 50 запросов одним токеном — 50×200, соединения по 4 воркерам 17/14/12/10; рестарт `shop-api` — тот же токен 50×200. Замер `GET /account` 1/2/4/6 воркеров — 142/226/292/245 rps; генератор `load` упирается сам (≈170 rps на ядро) → [D-0044](decisions/D-0044-load-generator-go-hybrid.md) гибрид Go+Python для 6.2. Merge `37ab15d` в `origin/main`, Actions `gates` run 50879269882 — success | `.claude/scratchpad-api-workers.md` § Decisions Log |
| 2026-12-22 | 6.3 | accepted (штаб, A1–A8, автоприёмка [D-0038](decisions/D-0038-hq-auto-acceptance-plan-without-investigate.md)): merge `37ab15d` в `origin/main` (дерево = `1578922`, ветка от `aadc7df`, 4 коммита, без трейлеров); ветки задачи на remote нет; `.env` и `qa/` в merge нет, сид подписи — только dev-значение с пометкой (`.env.example`, умолчание compose), без значения — отказ старта; Actions gates 50879269882 — success; tdd `none` по [D-0043](decisions/D-0043-api-workers-shared-signing-key.md) (набора `qa/` в worktree нет): гейты, acceptance 19 passed на стенде с воркерами, токен через 4 воркера 50×200, рестарт — тот же токен 50×200, таймаут пула → 503 (0×5xx); [D-0043](decisions/D-0043-api-workers-shared-signing-key.md), [D-0044](decisions/D-0044-load-generator-go-hybrid.md) — выбор владельца; `docs/architecture.md`, `docs/frontend.md` дополнены. Замечание: шаги `s7`/`final` scratchpad на момент приёмки открыты (сессия закрывает) | `.claude/scratchpad-api-workers.md` |
| 2026-12-22 | план | лесенка 6.2 на 6.3: 1000 — FAIL (D1: 57014 → 500 на горячем счёте; D2: потолок ленты `paymock` ≈ 93 rps); владелец ([D-0045](decisions/D-0045-statement-timeout-busy-and-mock-feed-ceiling.md)): D1 — исправление 6.4 сейчас, D2 — в документацию 6.2 и 7.1, гейт ступени 1000 — 0 × 5xx и деньги целы, брошенные — в отчёт; 6.2 сливается после 6.4 и повторной лесенки | этот файл |
| 2026-12-22 | 6.4 | done: 57014 (`statement_timeout`) → тот же 503 `busy` с `Retry-After`, что 55P03 и 40P01; лог тот же INFO, случаи различает `sqlstate`; `docs/architecture.md` дополнен. На стенде (`statement_timeout` 1 с, счёт заблокирован): до — 500, после — 503, ничего не записано; acceptance 19 passed. Сумма ожиданий под 15 с не воспроизводилась — за повторной лесенкой 6.2. Merge `7177a2d`, Actions `gates` run 50886671596 — success | `.claude/scratchpad-statement-timeout-busy.md` § Decisions Log |
| 2026-12-22 | 6.4 | accepted (штаб, A1–A8, автоприёмка [D-0038](decisions/D-0038-hq-auto-acceptance-plan-without-investigate.md)): merge `7177a2d` в `origin/main` 02:00 (дерево = `4def6d2`, ветка от `37ab15d`, 1 коммит, без трейлеров); ветки задачи на remote нет; `.env` и `qa/` в merge нет; дифф — `kit/db/integrity.py` (`QUERY_CANCELED` 57014 с комментарием «почему»), `kit/db/uow.py` (в набор 503 `busy`), `kit/errors.py`, `docs/architecture.md`; Actions gates 50886671596 — success; tdd `none` по [D-0045](decisions/D-0045-statement-timeout-busy-and-mock-feed-ceiling.md). Замечание: шаг `final` scratchpad на момент приёмки открыт (сессия закрывает) | `.claude/scratchpad-statement-timeout-busy.md` |
| 2026-12-22 | 6.2 | done: acceptance чёрным ящиком — пополнение картой и вебхуком, отказ карты, повтор по ключу, дубль вебхука (R1, R2), «одна проверка» R7 (20 гонок с проверкой перекрытия), потерянный вебхук → сверка (R3), поздний вебхук (R4), настоящий рестарт `shop-api` во время доставки одной командой `tests/acceptance/run.sh` ([D-0041](decisions/D-0041-acceptance-real-shop-restart.md); после [D-0043](decisions/D-0043-api-workers-shared-signing-key.md) — по `StartedAt`, токен переживает рестарт); 45 passed + рестарт, `run.sh` дважды PASS на свежем стенде, красный по каждому новому сценарию. Нагрузка — лесенка `run.sh load` ([D-0042](decisions/D-0042-load-burst-ladder-nothing-lost.md)): HTTP-цикл на Go ([D-0044](decisions/D-0044-load-generator-go-hybrid.md)), стресс-ступень 1000 с гейтом [D-0045](decisions/D-0045-statement-timeout-busy-and-mock-feed-ceiling.md); на 6.3+6.4 свободный хост: 10/50/150/1000 — 249/255/231/541 rps, p95 89/783/2241/5410 мс, всё PASS, деньги целы на каждой ступени; находки — D1 (57014 → 500, исправлено 6.4) и потолок ленты `paymock` ≈ 250 rps (описан, [D-0045](decisions/D-0045-statement-timeout-busy-and-mock-feed-ceiling.md)); healthcheck'и — ≈ 0.23 ядра на контейнер. merge `d0883fe` в `origin/main` (`--no-ff`, без трейлеров), ветки задачи на remote нет; Actions gates 50888365543 — success. Стенды B и QA остановлены владельцем на время замеров | `.claude/scratchpad-acceptance-load.md` |
| 2026-12-22 | 6.2 | accepted (штаб, A1–A8, автоприёмка [D-0038](decisions/D-0038-hq-auto-acceptance-plan-without-investigate.md)): merge `d0883fe` в `origin/main` 02:09 (дерево = `c538466`, 17 коммитов, без трейлеров); внутри ветки два слияния `origin/main`: `22fd9ba` — автоматическое, `ed0b54a` — ручное разрешение ровно одобренного владельцем конфликта шапки `docker-compose.yml` (сверено `git merge-tree`: убраны только маркеры, порядок «порты 6.2 → строки 6.3»); ветки задачи на remote нет; `.env` и `qa/` в merge нет; Actions gates 50888365543 — success; scratchpad `done`. Лесенка на 6.3 + 6.4, генератор Go ([D-0044](decisions/D-0044-load-generator-go-hybrid.md)), свободный хост: 10 — 249 rps p95 89 мс; 50 — 255 rps p95 783 мс; 150 — 231 rps p95 2241 мс; 1000 — 541 rps, p95 5410 мс, 16 369 × 503, брошено 68 — стресс-гейт [D-0045](decisions/D-0045-statement-timeout-busy-and-mock-feed-ceiling.md) пройден (0 × 5xx, все 1617 подтверждённых пополнений зачислены, I1–I3 на 801 покупателе). Потолок ленты `paymock` (D2) на свободном хосте — ≈ 250 rps / ≈ 50 подтверждений в секунду (93 — артефакт загруженного хоста); [D-0041](decisions/D-0041-acceptance-real-shop-restart.md), [D-0042](decisions/D-0042-load-burst-ladder-nothing-lost.md), [D-0044](decisions/D-0044-load-generator-go-hybrid.md), [D-0045](decisions/D-0045-statement-timeout-busy-and-mock-feed-ceiling.md) — выбор владельца | `.claude/scratchpad-acceptance-load.md` |
| 2026-12-22 | 7.1 | done: README корня — две двери («Продукт»: запуск одной командой, адреса, второй стенд, сценарий браузера 1–8, проверки `tests/acceptance/run.sh`; «Как делалось» — `workflow/`, [D-0002](decisions/D-0002-task-frame-time-and-prior-tooling.md)); `docs/` — README (порядок чтения), architecture (Mermaid: обзор, сущности, потоки), operations (логи, симптомы, read-only SQL), decisions (выжимка D-NNNN, заменённые, процессные), assumptions, limitations (в т.ч. потолок ленты `paymock` ≈ 250 rps и лесенка 6.2, [D-0045](decisions/D-0045-statement-timeout-busy-and-mock-feed-ceiling.md)), real-operator, testing (одна проверка R7). R7 доказан красным: без `with_for_update` тест acceptance — 20 failed из 20 (оба 200 `paid`), с блокировкой — 20 passed. Свежий клон: `run.sh` — `acceptance: PASS` с рестартом, headless README 1–8 — зелёный; ссылки, якоря, замыкание D-ID, запреты — чисто. Слияния `origin/main` 5.3, 6.3, 6.2+6.4 — без конфликтов. Merge `10c70cf` в `origin/main` (`--no-ff`, без трейлеров), ветки задачи на remote нет; `system.md` — ключ подписи по [D-0043](decisions/D-0043-api-workers-shared-signing-key.md) | `.claude/scratchpad-delivery-docs.md` |
| 2026-12-22 | 7.1 | accepted (штаб, A1–A8, автоприёмка [D-0038](decisions/D-0038-hq-auto-acceptance-plan-without-investigate.md)): merge `10c70cf` в `origin/main` 02:18 (дерево = `bd4fbf4`, 11 коммитов, без трейлеров; три слияния `origin/main` внутри ветки — все автоматические, `git merge-tree` = дерево); ветки задачи на remote нет; в merge только `README.md` и `docs/` — нет `.env`, `qa/`, `.claude`; поиск по README и docs — нет почты, имени, путей `/home/…` и `~/.claude`; README — две двери, ссылка на `workflow/README.md` (оживёт с финалом 8.1); Actions gates 50889996540 — success. Замечание: шаг `final` scratchpad на момент приёмки открыт (сессия закрывает). Сразу запущен финал 8.1 | `.claude/scratchpad-delivery-docs.md` |
| 2026-12-22 | 8.1 | done: `workflow/` в `main` по [D-0019](decisions/D-0019-curated-workflow-publication.md) — 47 сессий пяти каталогов проекта (добавлен `lane-scale` с 6.3 и 6.4, [D-0039](decisions/D-0039-sessions-export-scope.md)), 283 файла, 164 МБ; решения, план, `evidence.md` со строками транскриптов, инструкции агента, код тестов. Самопроверка — 0 совпадений и 0 замечаний целостности до `git add` и по индексу; отдельный поиск нашёл формы, которых не было в денилисте (логин почты без домена, имена внутри regex, два имени сервисов работодателя), — добавлены в семена, сборка повторена; 6 новых изображений просмотрены. Корневой README уже вёл в `workflow/` (7.1); в `docs/decisions.md` «появится позже» заменено ссылкой; `workflow` исключён из ruff. Гейты зелёные, merge `3de0ba6`, Actions gates 50892177287 — success. Для досылки 8.2: `git add -f workflow` (`CLAUDE.md` закрыт `.gitignore`) | `.claude/scratchpad-workflow-export.md` |
| 2026-12-22 | 8.1 | accepted (штаб, A1–A8, автоприёмка [D-0038](decisions/D-0038-hq-auto-acceptance-plan-without-investigate.md)): merge `3de0ba6` в `origin/main` 02:29 (дерево = `a71a608`, 1 коммит, без трейлеров); ветки задачи на remote нет; в merge — `workflow/` (README, decisions 46, roadmap, evidence, agent-instructions 7, qa-tests 53, sessions 174 с индексом), `.gitattributes` (`linguist-generated` для сессий), `pyproject.toml` (`extend-exclude = ["workflow"]`), `docs/decisions.md`; файлов `*.local.*`, `manifest.json`, `selfcheck-report.md` в merge нет; самопроверка — 283 файла, 0 утечек, 0 нарушений целостности; самый крупный файл — 12.5 МБ (< 50 МБ); Actions gates 50892177287 — success; scratchpad `done`. Выборочная проверка штаба: секретов нет (`sk-ant-`, `ghp_`, `github_pat_` — только в тексте шаблонов маски), личных путей и полной почты нет; остались `<infra-7>-*`/`<infra-8>` (префикс работодателя) и `us***@gmail.com` — вопрос владельцу в 8.2 перед хвостами | `.claude/scratchpad-workflow-export.md` |
| 2026-12-22 | 8.2 | done: приёмка из чистого клона по HTTPS, на хосте только Docker. Проход 1 на `3de0ba6` нашёл дефект документации (7.1): `docker compose down` после приёмочного набора оставлял `paymock-api-short-ttl` и сеть; исправлен отдельной сессией, merge `e6b44dc` (`--profile acceptance`). Проход 2 на `e6b44dc` с нового клона: сборка `--no-cache` и `up --wait` — код 0; сценарий README 1–8 и карты 0002, 9995 в Chrome — сходится; `run.sh` — 45 passed и рестарт, PASS; `run.sh load` — PASS (204/197/180/483 rps, хост делили с другим стендом); `down` и `down -v` — без остатков. `workflow/`: 476 ссылок, индекс, 48 якорей; утечек в дереве и истории не найдено. Протокол — `docs/clean-clone-check.md`, merge `568d166`. Денилист маски дополнен внутренними названиями, `workflow/` пересобран с хвостами 8.1 и 8.2; письмо рекрутеру отправляет владелец | `.claude/scratchpad-recruiter-acceptance.md` |
| 2026-12-22 | 8.2 | accepted (штаб, A1–A8, автоприёмка [D-0038](decisions/D-0038-hq-auto-acceptance-plan-without-investigate.md)): три merge поверх `3de0ba6`, у каждого дерево = коммиту ветки, по одному коммиту, без трейлеров: `e6b44dc` (`fix/stop-with-profile`, `--profile acceptance` в `down`, 5 файлов документации, gates 50895769599 — success), `568d166` (`docs/recruiter-acceptance`, протокол `docs/clean-clone-check.md` и 6 снимков, gates 50897770738 — success), `05febf2` (`docs/sessions-tail`, хвосты сессий и расширенная маска, 92 файла, gates 50898925860 — success); на remote только `main`; `.env`, `qa/`, `*.local.*`, `manifest.json`, `selfcheck-report.md` в merge нет; проверка штаба по дереву `origin/main`: `<infra-7>`/`<infra-8>` — 0, личные пути и полная почта — 0, токенов нет; `us***@gmail.com` — 13 (частичная маска, почта и так в коммитах); scratchpad `done` | `.claude/scratchpad-recruiter-acceptance.md` |
