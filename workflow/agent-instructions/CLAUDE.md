> Снимок для `workflow/`. Пути `.claude/…` — локальная база знаний проекта (опубликованные копии: `workflow/decisions/`, `workflow/roadmap.md`, `workflow/evidence.md`, `workflow/agent-instructions/`); `~/.claude/…` — локальный центр владельца, не публикуется. `[[D-NNNN]]` заменены ссылками.

# payrecon

Сервис баланса магазина: пополнения через вебхуки платёжного оператора, сверка с оператором, оплата заказов из баланса.

uv workspace: кит `packages/kit` (инфраструктура, одинаковая во всех сервисах) и сервисы `services/<svc>`.

## Канон

Архитектура, слои, имена, правила стека — центр `~/.claude/architecture` (контракт — `.claude/architecture.yml`):

- роутер «ситуация → файл» — `~/.claude/architecture/canon/INDEX.md`; читать перед `/plan`, `/audit-*`, `/review`;
- образцы на нейтральном домене «заказ и склад» — `~/.claude/architecture/reference/{orders,stock}` (только чтение);
- уроки бизнес-логики образцов — `~/.claude/architecture/canon/core/lessons.md` — перед `/plan` сервиса.

Канон центра — ступень 1 лестницы эталонов для этого проекта. Правила проекта в `.claude/rules/` дополняют его и
при расхождении перекрывают — с причиной в самом правиле. Кит после установки принадлежит проекту: правка кита —
здесь, в центр она уходит только из проекта-донора (`/arch-update`).

## Стек

`~/.claude/architecture/canon/stacks/fastapi-async/README.md` — версии на момент установки; фактические — `uv.lock`.

## Раскладка

```
pyproject.toml          workspace (members packages/*, services/*), ruff, pyright, import-linter
packages/kit/src/kit/   кит
services/<svc>/         сервис: src/<svc>/{domain,application,infrastructure,presentation,bootstrap}, migrations/
Dockerfile              один на все сервисы: --build-arg SERVICE=<svc>
.github/workflows/      CI гейтов (GitHub Actions) — заводится планом; GitLab CI каркаса убран
.claude/                план-scratchpad, architecture.yml, правила проекта (вне git)
```

## Команды

```bash
uv sync --all-packages
uv run ruff check . && uv run ruff format --check . && uv run pyright -p pyproject.toml && uv run lint-imports
python -m <svc> <role>                 # api | relay | consumer | worker | scheduler (набор — свой у сервиса)
```

Роутер сессии: куда идти, а не что там написано. Факты на дату (состав частей, числа, «следующий шаг») сюда не пишутся —
`~/.claude/knowledge/canon/core/loading.md` § «Роутер `CLAUDE.md`».

## Переходы между сессиями — только `/new-session`

Строгое правило на время реализации ([D-0021](../decisions/D-0021-sessions-via-new-session.md), `rules/sessions.md`): следующую сессию цепочки (`/test red`,
`/continue`, `/test` после `/qa-transfer`, реализацию, исправление) открываешь **сам** командой `/new-session` с
готовым промтом. Промт владельцу для вставки **не выдаётся**, даже если команда (`/plan` «Один промт и стоп»,
`/qa-transfer`) велит выдать его. Конвейер не используется. Развилка «здесь или в новой сессии» — окном с
рекомендацией «новая сессия».

## Куда идти

| Вопрос | Ссылка |
|---|---|
| Как устроена система, границы частей | → knowledge/system.md § Система — первое знакомство |
| Почему так решили; перед сменой поведения | → knowledge/decisions/README.md § Реестр решений — поиск по сути и правилам |
| Что делаем и в каком порядке | → knowledge/roadmap.md § Порядок и статус — первая подфаза `todo` и её промт |
| Что открыто, кого ждём | → knowledge/open-issues.md § Открытые вопросы — начало сессии и планирование |
| Термины домена | → knowledge/glossary.md § Глоссарий — одно слово, одно значение |
| Что где лежит в базе знаний | → knowledge/README.md § Карта — тема, которой нет в таблице |

Правила продукта (`rules/product/`) и кода (`rules/`) грузятся сами по `paths:` при касании кода.

## Нерушимые решения

Нет. Строка `[[D-NNNN]] — суть` на каждое решение с `immutable: true`; ставит и снимает только владелец.

## База знаний

Канон — `~/.claude/rules/knowledge.md`. Решение пишется в момент решения, проверка и коммит — `kb check`, `kb commit`.
