---
id: D-0012
title: Слияние 1.2 без make verify — verify с первого сьюта 2.1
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
# D-0012 Слияние 1.2 без make verify — verify с первого сьюта 2.1

## Контекст

`.claude/rules/git.md` требует перед слиянием в `main` статуса `make verify` proven, если в проекте есть
`.claude/testing.yml`. Подфаза 1.2 этот контракт и заводит. Набора `qa/` у неё нет: `tdd: none`, а по
`~/.claude/commands/qa-install.md` § 3.4 первый сьют пишется под фичу и задним числом не появляется. Поэтому
`make verify` отвечает NOT proven с единственным FAIL «no green full run»: pytest возвращает код 5, `no tests ran`
(`qa/.state/verify.md`, 2026-12-21 14:00).

## Решение

1.2 вливается в `main`. Доказательства — зелёные гейты, `make stand-up`, `make kit-selftest`, acceptance smoke
и `kb check`; выводы записаны в Decisions Log scratchpad'а `qa-install-acceptance`. Красный `migrate-check` ожидаем
по [D-0011](D-0011-migrate-check-deferred.md). Правило «`make verify` proven до слияния» начинает действовать с первой подфазы, где появляется сьют `qa/`
(2.1, `red-first`).

## Отвергнуто

- Int-smoke в `qa/` ради зелёного verify. Тест появился бы задним числом вопреки `qa-install.md` § 3.4, повторял бы
  acceptance и жил бы только локально.
- Не вливать и ждать 2.1: 2.1 стартует от `origin/main` и тогда ждала бы 1.2.

## Последствия

- 1.2 вливается без `make verify`. Для 2.1 и всех следующих подфаз `make verify` proven обязателен.

## История

- 2026-12-21 — выбрано владельцем окном в финале 1.2.
