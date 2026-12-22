# Индекс сессий

50 сессий Claude Code по пяти каталогам проекта (основной и четыре worktree дорожек [D-0020](../decisions/D-0020-parallel-lanes-and-cuts.md)). Подфаза и роль выведены из первой команды сессии (`/investigate`, `/plan` — «Подфаза X.Y»; `/test red=`, `/continue`, `/test transfer=` — слаг scratchpad'а → подфаза по `roadmap.md`). Время — UTC. Окна — вызовы `AskUserQuestion` (вопрос владельцу с вариантами). Машинно-читаемо — [`INDEX.json`](INDEX.json); маска — [`MASKING.md`](MASKING.md).

## Сводка по ролям

| Роль | Сессий | Окон | С ответом | Субагенты |
|---|---|---|---|---|
| штаб | 1 | 16 | 16 | — |
| пустая (только /model) | 1 | 0 | 0 | — |
| исследование и план | 16 | 26 | 26 | Explore 13, docs-scout 4, refs-scout 3, web-fetch 1 |
| реализация | 15 | 10 | 10 | Explore 1, doc-writer 10 |
| тесты red (S1) | 6 | 1 | 1 | — |
| тесты закрытие (S3) | 6 | 6 | 6 | — |
| подготовка и финал экспорта | 2 | 0 | 0 | — |
| план и реализация (исправление) | 3 | 1 | 1 | docs-scout 1 |

## Сессии

### Дорожка `maddevs`

| Подфаза | Роль | Сессия | Начало → конец (UTC) | Строк | МБ | Окна | Субагенты | Компакты | Первая команда |
|---|---|---|---|---|---|---|---|---|---|
| — | штаб | [c48b63f7](../sessions/maddevs/c48b63f7-fa34-408f-be61-2ade39c5d1f9.jsonl) | 2026-12-21 05:44 → 01:15 | 5787 | 13.0 | 16 | — | 3 | `/model` |
| — | пустая (только /model) | [390fd9c7](../sessions/maddevs/390fd9c7-c32f-4274-8dfe-fef8d62004bf.jsonl) | 2026-12-21 06:58 → 06:58 | 10 | 0.0 | 0 | — | — | — |
| 1.1 | исследование и план | [ec620ee8](../sessions/maddevs/ec620ee8-e30a-4318-b410-85c884ac4e15.jsonl) | 2026-12-21 07:01 → 07:22 | 497 | 1.5 | 0 | — | — | `/investigate Подфаза 1.1 «Каркас двух сервисов, dev-compose, CI» глобального плана payrecon. Суть: завести два живых, пока пустых сервиса по канону — 'shop' (ма` |
| 1.1 | реализация | [4f3b0c0d](../sessions/maddevs/4f3b0c0d-efe3-4cd6-b75c-daa5861bf556.jsonl) | 2026-12-21 07:08 → 07:27 | 660 | 1.5 | 0 | — | — | `/continue .claude/scratchpad-service-skeletons.md` |
| 1.2 | исследование и план | [9fc69fb0](../sessions/maddevs/9fc69fb0-5421-4f6a-b937-6c80ae8a0ea6.jsonl) | 2026-12-21 07:29 → 07:46 | 584 | 1.8 | 1 | Explore 1 | — | `/investigate Подфаза 1.2 «/qa-install и каркас acceptance» глобального плана payrecon. Суть: подключить проект к центру тестирования '~/.claude/testing' командо` |
| 1.2 | реализация | [a1c5844d](../sessions/maddevs/a1c5844d-4197-4983-8d3a-10c461570983.jsonl) | 2026-12-21 07:50 → 08:05 | 830 | 1.8 | 2 | — | — | `/continue .claude/scratchpad-qa-install-acceptance.md` |
| 2.1 | исследование и план | [a76c79b1](../sessions/maddevs/a76c79b1-6198-49ac-9fbf-36cf4da94dce.jsonl) | 2026-12-21 08:11 → 08:21 | 632 | 1.9 | 0 | Explore 1 | — | `/investigate Подфаза 2.1 «Покупатель, demo-вход, каталог, заказы» глобального плана payrecon. Суть: в сервисе 'shop' — покупатели и их счета, demo-вход с JWT ки` |
| 2.1 | тесты red (S1) | [face1a72](../sessions/maddevs/face1a72-7d75-4a48-8202-207ec493b91e.jsonl) | 2026-12-21 08:21 → 08:31 | 735 | 1.8 | 0 | — | — | `/test red=.claude/scratchpad-customers-catalog-orders.md` |
| 2.1 | реализация | [6e3e0e83](../sessions/maddevs/6e3e0e83-5718-46e6-aa92-057017f5d48f.jsonl) | 2026-12-21 08:31 → 09:07 | 1125 | 2.6 | 1 | — | — | `/continue .claude/scratchpad-customers-catalog-orders.md ▀▀▀▀▀▀▀▀▀ ▀▀▀▀▀▀▀▀▀▀▀▄ ▀▀▀▀▀▀▀▀▀▀▄` |
| 2.1 | тесты закрытие (S3) | [1f9f277e](../sessions/maddevs/1f9f277e-fcf2-4eac-9434-6d3d8e5e9d23.jsonl) | 2026-12-21 08:47 → 09:07 | 1212 | 2.3 | 2 | — | — | `/test transfer=.claude/scratchpad-customers-catalog-orders.md` |
| 2.2 | исследование и план | [281150e8](../sessions/maddevs/281150e8-ebbd-4595-8ebe-14478b62b1ae.jsonl) | 2026-12-21 09:08 → 09:41 | 602 | 1.8 | 1 | Explore 1 | — | `/investigate Подфаза 2.2 «Счёт, леджер, оплата заказа из баланса» глобального плана payrecon. Суть: ядро денег в 'shop' и проверка ТЗ «при 100 USD две одновреме` |
| 2.2 | тесты red (S1) | [c51c4475](../sessions/maddevs/c51c4475-7f1c-4153-8985-13a6324601ee.jsonl) | 2026-12-21 09:28 → 09:45 | 830 | 2.0 | 1 | — | — | `/test red=.claude/scratchpad-ledger-order-payment.md` |
| 2.2 | реализация | [2d503071](../sessions/maddevs/2d503071-21ad-4e19-8a64-eb8ea4ff6d10.jsonl) | 2026-12-21 09:44 → 09:55 | 863 | 2.0 | 0 | — | — | `/continue .claude/scratchpad-ledger-order-payment.md` |
| 2.2 | тесты закрытие (S3) | [124bba42](../sessions/maddevs/124bba42-231a-44b9-9c7f-91819615d9f8.jsonl) | 2026-12-21 09:55 → 10:22 | 1023 | 2.2 | 0 | — | — | `/test transfer=.claude/scratchpad-ledger-order-payment.md` |
| 3.1 | исследование и план | [64093234](../sessions/maddevs/64093234-17c5-4d4c-941e-09a9145c43f4.jsonl) | 2026-12-21 10:23 → 10:50 | 730 | 2.3 | 1 | Explore 1, docs-scout 1 | — | `/investigate Подфаза 3.1 «Платежи, подтверждение картой, список операций» глобального плана payrecon. Суть: в сервисе 'paymock' — оператор принимает платёж, под` |
| 3.1 | тесты red (S1) | [d4749f57](../sessions/maddevs/d4749f57-94ed-4405-ad32-550942a8c646.jsonl) | 2026-12-21 10:51 → 11:32 | 1163 | 2.7 | 0 | — | — | `/test red=.claude/scratchpad-paymock-payments.md` |
| 3.1 | реализация | [a4211377](../sessions/maddevs/a4211377-d66c-41d8-b12d-0012ddd39c5a.jsonl) | 2026-12-21 11:06 → 11:26 | 1481 | 3.3 | 0 | doc-writer 2 | — | `/continue .claude/scratchpad-paymock-payments.md` |
| 3.1 | тесты закрытие (S3) | [01920e08](../sessions/maddevs/01920e08-0f27-4a26-979f-a9527d924c42.jsonl) | 2026-12-21 11:26 → 11:50 | 1345 | 2.9 | 1 | — | — | `/test transfer=.claude/scratchpad-paymock-payments.md` |
| 3.2 | исследование и план | [9ef60e3c](../sessions/maddevs/9ef60e3c-b55c-4389-aa2e-b33740ecd92e.jsonl) | 2026-12-21 11:52 → 12:16 | 1069 | 3.0 | 3 | Explore 1, refs-scout 1 | — | `/investigate Подфаза 3.2 «Вебхуки, доставка с повторами, панель сбоев» глобального плана payrecon. Суть: второй канал сведений оператора — вебхуки со сбоями по ` |
| 3.2 | тесты red (S1) | [9ab84e2c](../sessions/maddevs/9ab84e2c-03b0-435c-93be-c59bcf3398c0.jsonl) | 2026-12-21 12:16 → 12:34 | 942 | 2.3 | 0 | — | — | `/test red=.claude/scratchpad-paymock-webhooks.md` |
| 3.2 | реализация | [1fa4f61c](../sessions/maddevs/1fa4f61c-1332-4218-99a2-5f5ee4d70515.jsonl) | 2026-12-21 12:34 → 13:14 | 1749 | 3.9 | 1 | doc-writer 2 | — | `/continue .claude/scratchpad-paymock-webhooks.md` |
| 3.2 | тесты закрытие (S3) | [28af1e20](../sessions/maddevs/28af1e20-1b43-4879-9c24-f5ce48c446b6.jsonl) | 2026-12-21 13:14 → 13:58 | 1662 | 3.3 | 1 | — | — | `/test transfer=.claude/scratchpad-paymock-webhooks.md` |
| 4.1 | исследование и план | [307ab0b5](../sessions/maddevs/307ab0b5-e81f-45e5-b3ad-65734746d853.jsonl) | 2026-12-21 13:59 → 14:21 | 905 | 2.9 | 3 | Explore 2, docs-scout 1, refs-scout 1, web-fetch 1 | — | `/investigate Подфаза 4.1 «Пополнение end-to-end: инициация, статус, приём вебхука» глобального плана payrecon. Суть: требования ТЗ R1 и R2 — покупатель пополняе` |
| 4.1 | тесты red (S1) | [9de3bec9](../sessions/maddevs/9de3bec9-d10b-4a0f-a807-a9cb62c77cf9.jsonl) | 2026-12-21 14:21 → 14:38 | 1045 | 2.6 | 0 | — | — | `/test red=.claude/scratchpad-top-up-webhook.md` |
| 4.1 | реализация | [3ad72b00](../sessions/maddevs/3ad72b00-4066-4c68-93d3-7dd226836755.jsonl) | 2026-12-21 14:38 → 15:01 | 1612 | 3.9 | 0 | doc-writer 2 | — | `/continue .claude/scratchpad-top-up-webhook.md` |
| 4.1 | тесты закрытие (S3) | [636c5a75](../sessions/maddevs/636c5a75-5298-4f90-8295-f667b69df3fe.jsonl) | 2026-12-21 15:01 → 16:21 | 1176 | 2.6 | 1 | — | 1 | `/test transfer=.claude/scratchpad-top-up-webhook.md` |
| 4.2 | исследование и план | [788ef5f1](../sessions/maddevs/788ef5f1-6f43-471f-8ff2-a70dacc589f7.jsonl) | 2026-12-21 15:28 → 15:59 | 1119 | 3.1 | 2 | Explore 4, docs-scout 1, refs-scout 1 | — | `/investigate Подфаза 4.2 «Сверка: периодическая и ручная, восстановленные операции, поздний вебхук» глобального плана payrecon. Суть: требования ТЗ R3 и R4 — ма` |
| 4.2 | тесты red (S1) | [c57180e4](../sessions/maddevs/c57180e4-8daa-4267-9609-38ccbaf4e68c.jsonl) | 2026-12-21 15:59 → 16:14 | 919 | 2.3 | 0 | — | — | `/test red=.claude/scratchpad-reconciliation.md` |
| 4.2 | реализация | [9161e00f](../sessions/maddevs/9161e00f-c44c-45fb-9cfe-5f1ebe0ea08f.jsonl) | 2026-12-21 16:14 → 16:58 | 1898 | 4.1 | 1 | doc-writer 2 | — | `/continue .claude/scratchpad-reconciliation.md` |
| 4.2 | тесты закрытие (S3) | [6799e16c](../sessions/maddevs/6799e16c-e05b-4001-95da-35e2200c9863.jsonl) | 2026-12-21 16:57 → 18:07 | 1388 | 2.8 | 1 | — | — | `/test transfer=.claude/scratchpad-reconciliation.md` |
| 7.1 | исследование и план | [47fc72e3](../sessions/maddevs/47fc72e3-b839-4061-996c-0101a2cce430.jsonl) | 2026-12-21 17:47 → 17:55 | 632 | 1.9 | 1 | — | — | `/plan Подфаза 7.1 «Документация сдачи» глобального плана payrecon. Суть: требование ТЗ «Что приложить» — завтра сервис передают другому инженеру; из материалов ` |
| 7.1 | реализация | [272d66de](../sessions/maddevs/272d66de-273f-4ad5-b1d9-f8252c562bd0.jsonl) | 2026-12-21 17:55 → 20:22 | 2233 | 4.8 | 0 | Explore 1, doc-writer 2 | 1 | `/continue .claude/scratchpad-delivery-docs.md` |
| 8.2 | исследование и план | [c26c2662](../sessions/maddevs/c26c2662-3ceb-4d72-8b35-cb83fb254de6.jsonl) | 2026-12-21 20:32 → 20:36 | 301 | 1.2 | 2 | — | — | `/plan Подфаза 8.2 «Приёмка глазами рекрутера и передача» глобального плана payrecon. Срок и порядок ([[D-0038]], решение владельца): сразу план, без '/investiga` |
| 8.2 | реализация | [860230b1](../sessions/maddevs/860230b1-0d65-4c35-a942-3a29f73a2950.jsonl) | 2026-12-21 20:36 → 22:01 | 707 | 4.1 | 0 | — | 1 | `/continue .claude/scratchpad-recruiter-acceptance.md` |

### Дорожка `lane-spa`

| Подфаза | Роль | Сессия | Начало → конец (UTC) | Строк | МБ | Окна | Субагенты | Компакты | Первая команда |
|---|---|---|---|---|---|---|---|---|---|
| 5.1 | исследование и план | [4f5841f5](../sessions/lane-spa/4f5841f5-2d63-4cd1-b369-4e9f4c513dc4.jsonl) | 2026-12-21 11:54 → 12:14 | 757 | 2.2 | 3 | Explore 1, docs-scout 1 | — | `/investigate Подфаза 5.1 «SPA: каркас, вход, каталог, заказы, форма карты» глобального плана payrecon. Суть: дорожка B параллельной реализации — SPA растёт рядо` |
| 5.1 | реализация | [5144b295](../sessions/lane-spa/5144b295-632b-422d-b003-d132a825057d.jsonl) | 2026-12-21 12:14 → 12:34 | 1125 | 2.9 | 1 | — | — | `/continue .claude/scratchpad-spa-core.md` |
| 5.2 | исследование и план | [0e590f92](../sessions/lane-spa/0e590f92-7c32-4f16-a006-26bae8fe9782.jsonl) | 2026-12-21 12:37 → 12:49 | 662 | 1.8 | 1 | — | — | `/investigate Подфаза 5.2 «SPA: история, контейнер, CI фронта» глобального плана payrecon. Суть: дорожка B. История в SPA (требование ТЗ R6): доступный остаток, ` |
| 5.2 | реализация | [babf845c](../sessions/lane-spa/babf845c-efd6-4853-9d31-8591f2737122.jsonl) | 2026-12-21 12:49 → 13:00 | 689 | 2.1 | 0 | — | — | `/continue .claude/scratchpad-spa-history.md` |
| 5.3 | исследование и план | [7e5bcbb4](../sessions/lane-spa/7e5bcbb4-eaec-43ce-bd2a-b39e7d1650c1.jsonl) | 2026-12-21 17:47 → 17:58 | 590 | 1.8 | 2 | — | — | `/plan Подфаза 5.3 «SPA: пополнение end-to-end, панели сверки и сбоев» глобального плана payrecon. Суть: дорожка B, финал SPA после бэкенда. Пополнение: сумма → ` |
| 5.3 | реализация | [f849611e](../sessions/lane-spa/f849611e-1282-4bbe-8b6d-e15b5d8ddd56.jsonl) | 2026-12-21 17:58 → 18:37 | 1314 | 5.3 | 0 | — | — | `/continue .claude/scratchpad-spa-top-up-panels.md` |

### Дорожка `lane-acceptance`

| Подфаза | Роль | Сессия | Начало → конец (UTC) | Строк | МБ | Окна | Субагенты | Компакты | Первая команда |
|---|---|---|---|---|---|---|---|---|---|
| 6.1 | исследование и план | [cabbe058](../sessions/lane-acceptance/cabbe058-2115-4935-b395-59d8932a7c9e.jsonl) | 2026-12-21 11:54 → 12:11 | 642 | 2.0 | 2 | Explore 1 | — | `/investigate Подфаза 6.1 «Acceptance: каркас, сценарии без пополнения, инструмент нагрузки» глобального плана payrecon. Суть: дорожка C параллельной реализации ` |
| 6.1 | реализация | [339ff2c5](../sessions/lane-acceptance/339ff2c5-069e-41ba-b40d-93e0973dbcdc.jsonl) | 2026-12-21 12:11 → 12:38 | 933 | 2.1 | 1 | — | — | `/continue .claude/scratchpad-acceptance-harness.md` |
| 6.2 | исследование и план | [ce1f0e25](../sessions/lane-acceptance/ce1f0e25-188f-4708-b008-d61e0686ebc4.jsonl) | 2026-12-21 17:47 → 18:12 | 732 | 2.0 | 3 | — | — | `/plan Подфаза 6.2 «Acceptance: пополнение, R7, сверка, вебхуки, нагрузка» глобального плана payrecon. Суть: дорожка C после бэкенда — доказательства требований ` |
| 6.2 | реализация | [80c80320](../sessions/lane-acceptance/80c80320-bf06-4810-83ca-498a8a200398.jsonl) | 2026-12-21 18:12 → 21:05 | 2831 | 5.8 | 3 | — | 1 | `/continue .claude/scratchpad-acceptance-load.md` |

### Дорожка `lane-workflow`

| Подфаза | Роль | Сессия | Начало → конец (UTC) | Строк | МБ | Окна | Субагенты | Компакты | Первая команда |
|---|---|---|---|---|---|---|---|---|---|
| 8.1 | исследование и план | [92fbae33](../sessions/lane-workflow/92fbae33-d4a4-4ebf-b6c1-7805bee40ced.jsonl) | 2026-12-21 16:15 → 16:35 | 718 | 2.0 | 1 | — | — | `/investigate Подфаза 8.1 «Workflow и экспорт сессий» глобального плана payrecon. Суть: раздел ТЗ «Что приложить» о работе с AI-агентами. В публичный репо кладёт` |
| 8.1 | подготовка и финал экспорта | [6325d1f4](../sessions/lane-workflow/6325d1f4-d016-4ada-88f8-9afcdb76467d.jsonl) | 2026-12-21 16:35 → 17:55 | 1164 | 3.9 | 0 | — | — | `/continue .claude/scratchpad-workflow-export.md` |
| 8.1 | подготовка и финал экспорта | [d7e0313e](../sessions/lane-workflow/d7e0313e-7e04-404c-a2b5-0a38a7b325ef.jsonl) | 2026-12-21 20:19 → 21:25 | 476 | 3.9 | 0 | — | 1 | `/continue .claude/scratchpad-workflow-export.md Финал подфазы 8.1 «Workflow и экспорт сессий» — шаг 'final' ([[D-0037]]): подготовка (s1–s6) сделана дорожкой D,` |

### Дорожка `lane-scale`

| Подфаза | Роль | Сессия | Начало → конец (UTC) | Строк | МБ | Окна | Субагенты | Компакты | Первая команда |
|---|---|---|---|---|---|---|---|---|---|
| 6.3 | план и реализация (исправление) | [7fb0d1a3](../sessions/lane-scale/7fb0d1a3-d66d-4853-ac64-deed16051b6e.jsonl) | 2026-12-21 18:55 → 20:17 | 1217 | 2.9 | 1 | docs-scout 1 | 1 | `/plan Исправление 6.3 «Несколько воркеров API и общий ключ подписи demo-входа» глобального плана payrecon ([[D-0043]]). Суть: решение владельца [[D-0043]] — 'sh` |
| 6.4 | план и реализация (исправление) | [bc8026f4](../sessions/lane-scale/bc8026f4-2cc1-4b65-929a-3825d494e06d.jsonl) | 2026-12-21 19:56 → 20:01 | 316 | 1.1 | 0 | — | — | `/plan Исправление 6.4 «57014 → 503 busy» глобального плана payrecon ([[D-0045]]). Суть: решение владельца [[D-0045]], дефект D1 из лесенки 6.2. На горячем счёте` |
| 7.1 | план и реализация (исправление) | [1a42e6fd](../sessions/lane-scale/1a42e6fd-eeae-4046-a61c-f2ab739d60c2.jsonl) | 2026-12-21 20:48 → 20:48 | 110 | 0.6 | 0 | — | — | `Исправление по приёмке 8.2, подфаза-владелец 7.1, только документация, срок — 10 минут (предел сдачи 03:25, D-0038). Дефект (воспроизведён на чистом клоне 3de0b` |

## Субагенты

Файл субагента и строка вызова `Agent` в главной сессии (по `toolUseId` из `.meta.json`).

| Сессия | Тип | Задача | Файл | Вызов |
|---|---|---|---|---|
| 9fc69fb0 (1.2) | Explore | Extract qa.mk stand mechanics | [agent-af6fe3fd851615662.jsonl](../sessions/maddevs/9fc69fb0-5421-4f6a-b937-6c80ae8a0ea6/subagents/agent-af6fe3fd851615662.jsonl) | [строка 214](../sessions/maddevs/9fc69fb0-5421-4f6a-b937-6c80ae8a0ea6.jsonl#L214) |
| a76c79b1 (2.1) | Explore | Canon and orders reference extraction | [agent-a13220e64d42221e9.jsonl](../sessions/maddevs/a76c79b1-6198-49ac-9fbf-36cf4da94dce/subagents/agent-a13220e64d42221e9.jsonl) | [строка 113](../sessions/maddevs/a76c79b1-6198-49ac-9fbf-36cf4da94dce.jsonl#L113) |
| 281150e8 (2.2) | Explore | Trace shop code for ledger subphase | [agent-a990261cdfccf987e.jsonl](../sessions/maddevs/281150e8-ebbd-4595-8ebe-14478b62b1ae/subagents/agent-a990261cdfccf987e.jsonl) | [строка 73](../sessions/maddevs/281150e8-ebbd-4595-8ebe-14478b62b1ae.jsonl#L73) |
| 64093234 (3.1) | Explore | Explore paymock and kit code | [agent-a539baf00292f9860.jsonl](../sessions/maddevs/64093234-17c5-4d4c-941e-09a9145c43f4/subagents/agent-a539baf00292f9860.jsonl) | [строка 74](../sessions/maddevs/64093234-17c5-4d4c-941e-09a9145c43f4.jsonl#L74) |
| 64093234 (3.1) | docs-scout | Stripe PaymentIntents/Events form | [agent-abacf123a6cc19c3f.jsonl](../sessions/maddevs/64093234-17c5-4d4c-941e-09a9145c43f4/subagents/agent-abacf123a6cc19c3f.jsonl) | [строка 75](../sessions/maddevs/64093234-17c5-4d4c-941e-09a9145c43f4.jsonl#L75) |
| a4211377 (3.1) | doc-writer | QA delta doc for shop lists | [agent-a18786f8d0587b09e.jsonl](../sessions/maddevs/a4211377-d66c-41d8-b12d-0012ddd39c5a/subagents/agent-a18786f8d0587b09e.jsonl) | [строка 1234](../sessions/maddevs/a4211377-d66c-41d8-b12d-0012ddd39c5a.jsonl#L1234) |
| a4211377 (3.1) | doc-writer | API delta doc for shop lists | [agent-a85d36f06101afa55.jsonl](../sessions/maddevs/a4211377-d66c-41d8-b12d-0012ddd39c5a/subagents/agent-a85d36f06101afa55.jsonl) | [строка 1203](../sessions/maddevs/a4211377-d66c-41d8-b12d-0012ddd39c5a.jsonl#L1203) |
| 9ef60e3c (3.2) | refs-scout | External best practice outbox/webhooks | [agent-a6c408e8484b14c94.jsonl](../sessions/maddevs/9ef60e3c-b55c-4389-aa2e-b33740ecd92e/subagents/agent-a6c408e8484b14c94.jsonl) | [строка 399](../sessions/maddevs/9ef60e3c-b55c-4389-aa2e-b33740ecd92e.jsonl#L399) |
| 9ef60e3c (3.2) | Explore | Sweep stand, shop roles, deps | [agent-adc22a80661ebd301.jsonl](../sessions/maddevs/9ef60e3c-b55c-4389-aa2e-b33740ecd92e/subagents/agent-adc22a80661ebd301.jsonl) | [строка 118](../sessions/maddevs/9ef60e3c-b55c-4389-aa2e-b33740ecd92e.jsonl#L118) |
| 4f5841f5 (5.1) | docs-scout | Vite/React/TS docs via Context7 | [agent-a372d8795de54f3ab.jsonl](../sessions/lane-spa/4f5841f5-2d63-4cd1-b369-4e9f4c513dc4/subagents/agent-a372d8795de54f3ab.jsonl) | [строка 158](../sessions/lane-spa/4f5841f5-2d63-4cd1-b369-4e9f4c513dc4.jsonl#L158) |
| 4f5841f5 (5.1) | Explore | Backend contract facts for SPA | [agent-acd01347c727c94a7.jsonl](../sessions/lane-spa/4f5841f5-2d63-4cd1-b369-4e9f4c513dc4/subagents/agent-acd01347c727c94a7.jsonl) | [строка 157](../sessions/lane-spa/4f5841f5-2d63-4cd1-b369-4e9f4c513dc4.jsonl#L157) |
| cabbe058 (6.1) | Explore | Map shop/paymock HTTP contracts | [agent-a6b67d083e55a1c46.jsonl](../sessions/lane-acceptance/cabbe058-2115-4935-b395-59d8932a7c9e/subagents/agent-a6b67d083e55a1c46.jsonl) | [строка 122](../sessions/lane-acceptance/cabbe058-2115-4935-b395-59d8932a7c9e.jsonl#L122) |
| 1fa4f61c (3.2) | doc-writer | API-документ панели сбоев | [agent-a738bb87b3651224e.jsonl](../sessions/maddevs/1fa4f61c-1332-4218-99a2-5f5ee4d70515/subagents/agent-a738bb87b3651224e.jsonl) | [строка 1328](../sessions/maddevs/1fa4f61c-1332-4218-99a2-5f5ee4d70515.jsonl#L1328) |
| 1fa4f61c (3.2) | doc-writer | QA-документ панели сбоев | [agent-a959c791584cb1a69.jsonl](../sessions/maddevs/1fa4f61c-1332-4218-99a2-5f5ee4d70515/subagents/agent-a959c791584cb1a69.jsonl) | [строка 1329](../sessions/maddevs/1fa4f61c-1332-4218-99a2-5f5ee4d70515.jsonl#L1329) |
| 307ab0b5 (4.1) | Explore | Explore paymock, kit and stand | [agent-a17b2fb16836196d2.jsonl](../sessions/maddevs/307ab0b5-e81f-45e5-b3ad-65734746d853/subagents/agent-a17b2fb16836196d2.jsonl) | [строка 83](../sessions/maddevs/307ab0b5-e81f-45e5-b3ad-65734746d853.jsonl#L83) |
| 307ab0b5 (4.1) | docs-scout | FastAPI raw-body webhook docs | [agent-a4db54ad1f4b2dc45.jsonl](../sessions/maddevs/307ab0b5-e81f-45e5-b3ad-65734746d853/subagents/agent-a4db54ad1f4b2dc45.jsonl) | [строка 604](../sessions/maddevs/307ab0b5-e81f-45e5-b3ad-65734746d853.jsonl#L604) |
| 307ab0b5 (4.1) | web-fetch | Read Stripe and Standard Webhooks | [agent-a5fcb2c8624a4688d.jsonl](../sessions/maddevs/307ab0b5-e81f-45e5-b3ad-65734746d853/subagents/agent-a5fcb2c8624a4688d.jsonl) | [строка 468](../sessions/maddevs/307ab0b5-e81f-45e5-b3ad-65734746d853.jsonl#L468) |
| 307ab0b5 (4.1) | Explore | Explore shop service for top-up | [agent-a6769c195b0af858b.jsonl](../sessions/maddevs/307ab0b5-e81f-45e5-b3ad-65734746d853/subagents/agent-a6769c195b0af858b.jsonl) | [строка 82](../sessions/maddevs/307ab0b5-e81f-45e5-b3ad-65734746d853.jsonl#L82) |
| 307ab0b5 (4.1) | refs-scout | External refs: webhooks, Idempotency-Key | [agent-afd176f37bac0067f.jsonl](../sessions/maddevs/307ab0b5-e81f-45e5-b3ad-65734746d853/subagents/agent-afd176f37bac0067f.jsonl) | [строка 337](../sessions/maddevs/307ab0b5-e81f-45e5-b3ad-65734746d853.jsonl#L337) |
| 3ad72b00 (4.1) | doc-writer | API doc for shop top-ups | [agent-aa8bd980b899b5dce.jsonl](../sessions/maddevs/3ad72b00-4066-4c68-93d3-7dd226836755/subagents/agent-aa8bd980b899b5dce.jsonl) | [строка 1202](../sessions/maddevs/3ad72b00-4066-4c68-93d3-7dd226836755.jsonl#L1202) |
| 3ad72b00 (4.1) | doc-writer | QA doc for shop top-ups | [agent-ab85ad938231ac5c8.jsonl](../sessions/maddevs/3ad72b00-4066-4c68-93d3-7dd226836755/subagents/agent-ab85ad938231ac5c8.jsonl) | [строка 1226](../sessions/maddevs/3ad72b00-4066-4c68-93d3-7dd226836755.jsonl#L1226) |
| 788ef5f1 (4.2) | docs-scout | Starlette disconnect and timeouts | [agent-a1237ec1e3dca0cd8.jsonl](../sessions/maddevs/788ef5f1-6f43-471f-8ff2-a70dacc589f7/subagents/agent-a1237ec1e3dca0cd8.jsonl) | [строка 502](../sessions/maddevs/788ef5f1-6f43-471f-8ff2-a70dacc589f7.jsonl#L502) |
| 788ef5f1 (4.2) | Explore | QA stand, compose, verify | [agent-a31e71509b4808dd6.jsonl](../sessions/maddevs/788ef5f1-6f43-471f-8ff2-a70dacc589f7/subagents/agent-a31e71509b4808dd6.jsonl) | [строка 139](../sessions/maddevs/788ef5f1-6f43-471f-8ff2-a70dacc589f7.jsonl#L139) |
| 788ef5f1 (4.2) | Explore | QA contract facts for plan | [agent-a57ed7813cbf3d164.jsonl](../sessions/maddevs/788ef5f1-6f43-471f-8ff2-a70dacc589f7/subagents/agent-a57ed7813cbf3d164.jsonl) | [строка 687](../sessions/maddevs/788ef5f1-6f43-471f-8ff2-a70dacc589f7.jsonl#L687) |
| 788ef5f1 (4.2) | Explore | Paymock feed, faults, kit scheduling | [agent-a78dd3958bfe05b1e.jsonl](../sessions/maddevs/788ef5f1-6f43-471f-8ff2-a70dacc589f7/subagents/agent-a78dd3958bfe05b1e.jsonl) | [строка 138](../sessions/maddevs/788ef5f1-6f43-471f-8ff2-a70dacc589f7.jsonl#L138) |
| 788ef5f1 (4.2) | Explore | Shop service state after 4.1 | [agent-afa1c0feaa95f5f23.jsonl](../sessions/maddevs/788ef5f1-6f43-471f-8ff2-a70dacc589f7/subagents/agent-afa1c0feaa95f5f23.jsonl) | [строка 137](../sessions/maddevs/788ef5f1-6f43-471f-8ff2-a70dacc589f7.jsonl#L137) |
| 788ef5f1 (4.2) | refs-scout | External refs for manual run API | [agent-afcc652deb08746a4.jsonl](../sessions/maddevs/788ef5f1-6f43-471f-8ff2-a70dacc589f7/subagents/agent-afcc652deb08746a4.jsonl) | [строка 440](../sessions/maddevs/788ef5f1-6f43-471f-8ff2-a70dacc589f7.jsonl#L440) |
| 9161e00f (4.2) | doc-writer | doc-api панели сверки | [agent-a2264916a72e04f73.jsonl](../sessions/maddevs/9161e00f-c44c-45fb-9cfe-5f1ebe0ea08f/subagents/agent-a2264916a72e04f73.jsonl) | [строка 1552](../sessions/maddevs/9161e00f-c44c-45fb-9cfe-5f1ebe0ea08f.jsonl#L1552) |
| 9161e00f (4.2) | doc-writer | doc-qa панели сверки | [agent-a24a6d1750e9271c9.jsonl](../sessions/maddevs/9161e00f-c44c-45fb-9cfe-5f1ebe0ea08f/subagents/agent-a24a6d1750e9271c9.jsonl) | [строка 1553](../sessions/maddevs/9161e00f-c44c-45fb-9cfe-5f1ebe0ea08f.jsonl#L1553) |
| 272d66de (7.1) | doc-writer | doc-writer B: decisions, assumptions, etc. | [agent-a097f5cc000b9bdba.jsonl](../sessions/maddevs/272d66de-273f-4ad5-b1d9-f8252c562bd0/subagents/agent-a097f5cc000b9bdba.jsonl) | [строка 124](../sessions/maddevs/272d66de-273f-4ad5-b1d9-f8252c562bd0.jsonl#L124) |
| 272d66de (7.1) | doc-writer | doc-writer A: architecture + operations | [agent-a3bafec6d65fc4e21.jsonl](../sessions/maddevs/272d66de-273f-4ad5-b1d9-f8252c562bd0/subagents/agent-a3bafec6d65fc4e21.jsonl) | [строка 123](../sessions/maddevs/272d66de-273f-4ad5-b1d9-f8252c562bd0.jsonl#L123) |
| 272d66de (7.1) | Explore | Fact-check docs against code | [agent-a4051e1ec04a3f632.jsonl](../sessions/maddevs/272d66de-273f-4ad5-b1d9-f8252c562bd0/subagents/agent-a4051e1ec04a3f632.jsonl) | [строка 495](../sessions/maddevs/272d66de-273f-4ad5-b1d9-f8252c562bd0.jsonl#L495) |
| 7fb0d1a3 (6.3) | docs-scout | uvicorn workers/factory docs | [agent-ab0eca44ed992b341.jsonl](../sessions/lane-scale/7fb0d1a3-d66d-4853-ac64-deed16051b6e/subagents/agent-ab0eca44ed992b341.jsonl) | [строка 116](../sessions/lane-scale/7fb0d1a3-d66d-4853-ac64-deed16051b6e.jsonl#L116) |

## Компакты контекста

| Сессия | Строка `compact_boundary` | trigger | Токенов до → после | Сводка (`isCompactSummary`) |
|---|---|---|---|---|
| c48b63f7 | 1547 | manual | 371123 → 27155 | 1549 |
| c48b63f7 | 3339 | manual | 334054 → 29217 | 3341 |
| c48b63f7 | 5616 | auto | 356267 → 28969 | 5618 |
| 636c5a75 | 1143 | auto | 232954 → 22867 | 1145 |
| 272d66de | 1469 | auto | 228652 → 25057 | 1471 |
| 80c80320 | 2803 | auto | 446999 → 24286 | 2805 |
| 7fb0d1a3 | 1189 | auto | 239345 → 26049 | 1191 |
| d7e0313e | 449 | auto | 204747 → 22900 | 451 |
| 860230b1 | 679 | auto | 261611 → 24006 | 681 |

## Пустые строки вместо NUL

Строки из одних NUL-байтов (оборванная запись живого транскрипта) — пустые; номер сохранён.

- `sessions/lane-workflow/6325d1f4-d016-4ada-88f8-9afcdb76467d.jsonl`: 246

## Не опубликовано

Сессии доработки локального центра workflow владельца по заявке проекта вне каталогов проекта — не публикуются ([D-0039](../decisions/D-0039-sessions-export-scope.md), [D-0019](../decisions/D-0019-curated-workflow-publication.md)):

| Сессия | Время (UTC) | Что | Почему не опубликована |
|---|---|---|---|
| 0eae0c42 | 2026-12-21 11:51–12:00 | /hq — доработка локального центра workflow по заявке проекта (переходы через /new-session, D-0021) | работа над центром владельца, не над проектом; D-0019 не публикует снимки центров; D-0039 |
| ed44207e | 2026-12-21 11:57–12:05 | /continue session-transitions — та же доработка центра (правило /new-session) | то же: D-0019, D-0039 |
