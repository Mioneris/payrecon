---
id: D-0011
title: migrate-check в 1.2 не обязателен — первая таблица в 2.1
date: 2026-12-21
status: active
replaced_by: null
decided_by: owner
areas: [testing, delivery]
rules: []
affects: []
resolve: null
immutable: false
---
# D-0011 migrate-check в 1.2 не обязателен — первая таблица в 2.1

## Контекст

В «Готово» подфазы 1.2 стоит зелёный `make migrate-check`. Кит центра тестирования 3.8.1 отказывает, если после миграций
головы в схемах нет ни одной таблицы: `~/.claude/testing/kit/tools/migrate_check.py:393-394` — «head migrations created no
table — the run proved nothing», код возврата 1. Обе ревизии пустые: схемы `shop` и `paymock` создаёт `kit.db.migrations`,
а `upgrade()` ничего не делает (`services/*/migrations/versions/20261221_init_*.py:19-20`). Ни один ключ контракта этот
guard не выключает. Брифинг — `.claude/briefing-qa-install-acceptance.md` § «Эталон под вопросом».

## Решение

В 1.2 `make migrate-check` прогоняется, его ожидаемый красный с этой причиной записывается выводом в Decisions Log
scratchpad'а `qa-install-acceptance`. Подфаза закрывается и без зелёного `migrate-check`. Зелёный `migrate-check`
становится условием «Готово» первой подфазы, которая вводит таблицу (2.1). Расхождение фиксируется строкой «Журнала фаз»;
в `~/.claude/testing/feedback/inbox/` уходит отзыв о guard на пустом дереве.

## Отвергнуто

- Служебная таблица в обеих схемах ради инструмента: схема без домена, объём подфазы шире, а зелёный результат ничего не доказывает.
- Правка центра («пустое дерево — не ошибка») через `/qa-feedback`: 1.2 ждала бы центр, а гарантия ослабла бы для всех проектов.

## Последствия

- Закрытие 1.2: `make stand-up` и `make kit-selftest` зелёные, `make migrate-check` — записанный ожидаемый красный.
- 2.1: зелёный `make migrate-check` входит в «Готово». Первый прогон — new-source run, сид не нужен
  (`migrate_check.py:236-250`); `qa/stand/migrate_seed.sql` обязателен со следующей ревизии с таблицами.

## История

- 2026-12-21 — выбрано владельцем окном при `/investigate` подфазы 1.2.
