# Git проекта — только main

Перекрывает Git Policy глобального CLAUDE.md ([D-0001](../../decisions/D-0001-main-only-branch-model.md)): ветки `dev` нет, `/to-dev` здесь неприменим.

- Ветка задачи `<тип>/<слаг>` (`feat|fix|refactor|chore|docs`) — от `origin/main`; фазовые коммиты — только файлы Scope.
- Конец задачи (зелёные гейты, при `testing.yml` — `make verify` proven): `git fetch`, слияние ветки в `main`
  (`--no-ff`), `git push origin main`; ветку задачи на remote не пушить. Конфликт — стоп, владельцу.
- Маркер `.claude/git.yml` не заводить: страж пуша знает только `dev | staging` и заблокирует любой пуш.
- Никогда: `--force`, `rebase`/`amend`/`reset` запушенного. Коммит — императив, английский, без трейлеров атрибуции.

## Параллельные дорожки ([D-0020](../../decisions/D-0020-parallel-lanes-and-cuts.md))

Пока идут дорожки B (SPA) и C (acceptance), каждая работает в своём worktree, а `main` двигают несколько сессий.
- Дорожка A (основной каталог): перед слиянием — `git switch main` и `git merge --ff-only origin/main`, затем как выше.
- Дорожки B и C (worktree) вливаются без checkout `main`: `git fetch` → `git switch --detach origin/main` →
  `git merge --no-ff <ветка>` → `git push origin HEAD:main`. Пуш отклонён — снова `git fetch` и то же. Конфликт —
  стоп, владельцу.
- В worktree `.claude` — симлинк на `/home/<user>/projects/maddevs/.claude`, строка `/.claude` — в `.git/info/exclude`.
- База знаний общая: коммит только своих файлов (`git -C .claude add <файлы>`, `git -C .claude commit`), не `kb commit`.
