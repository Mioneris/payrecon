# Фронтенд: SPA покупателя

Одностраничное приложение магазина в `frontend/`: Vite 8, React 19, TypeScript, React Router (declarative mode).
UI-библиотеки нет, вид — свой CSS. Покупатель входит, покупает товар, оплачивает заказ из баланса, смотрит историю счёта и
пополняет баланс тестовой картой.

## Страницы

| Адрес | Что на ней | Ручки |
|---|---|---|
| `/login` | список demo-покупателей; клик — вход без пароля | `GET /api/shop/v1/demo/customers`, `POST /api/shop/v1/demo/login` |
| `/catalog` | товары с ценой; «Купить» создаёт заказ и сразу оплачивает его с баланса | `GET /products`, `POST /orders`, `POST /orders/{id}/pay` |
| `/orders` | заказы страницами по 20 («назад / вперёд», всего); у неоплаченного — «Оплатить» | `GET /orders?limit&offset`, `POST /orders/{id}/pay` |
| `/history` | остаток «Доступно» и лента движений по счёту страницами по 20, новые сверху: дата, причина, сумма со знаком, остаток после | `GET /api/shop/v1/account`, `GET /account/ledger?limit&offset` |
| `/top-up` | сумма → платёж у оператора → форма тестовой карты → статус «у оператора» | `POST /dev/paymock/payments` (dev), `POST /api/paymock/v1/payments/{id}/confirm` |

Шапка на всех страницах, кроме входа: имя покупателя, баланс (`GET /api/shop/v1/account`, обновляется после
оплаты) и «Выход».

**Исходы оплаты** заказа:

- `200`, заказ `paid` — «Оплачено», баланс в шапке обновлён;
- `422 insufficient_funds` — «Не хватает денег: нужно X, на балансе Y» (суммы из `extra`) и ссылка на пополнение;
- `503 busy` или `overloaded` — «Счёт занят» и кнопка «Повторить». Повтор безопасен: оплата идемпотентна по заказу.

**Статус «у оператора»** после подтверждения картой:

| Ответ `paymock` | Текст |
|---|---|
| `200`, `succeeded` | Оплачено, карта •••• 4242 |
| `200`, `failed` | Отказ: причина по `failure_code` (карта отклонена, недостаточно средств) |
| `409 payment_expired`; `409 payment_status_conflict` со `status: expired` | Срок оплаты истёк |
| `409 payment_status_conflict` | Платёж уже завершён: повторное подтверждение отклонено |
| `422 card_not_supported` | Не тестовая карта •••• last4 — форма остаётся, можно ввести другой номер |

**История.** «Доступно» — `balance` счёта: холдов и резервов в домене нет. Остаток перечитывается при входе на
страницу, чтобы он и лента были из одного момента. Причина строки — по `kind`: `order_debit` — «Оплата заказа
№<последние 8 символов id>» со ссылкой на `/orders`, `topup_credit` — «Пополнение» (статус пополнения и пометка
«восстановлено сверкой» — 5.3). Сумма приходит со знаком (`-80.00` — списание, `100.00` — зачисление) и выводится
как есть, без арифметики на клиенте. Статусы заказов — на `/orders`, история ссылается туда. Название товара в
строке не показывается: оно стоило бы запроса заказа на каждую проводку (N+1).

Строка «на балансе» — «подключается в 5.3»: зачисление пополнения в магазине появится с приёмом вебхука (4.1).

## Запуск в разработке

Нужен Node 22 (`frontend/.nvmrc`, `engines.node >=22.22`) и npm.

```bash
docker compose up -d --build --wait     # shop на :8000, paymock на :8001, контейнер SPA на :8080
cd frontend
npm ci
npm run dev                             # http://localhost:5173
```

Браузер ходит только на origin Vite: `vite.config.ts` проксирует `/api/shop` и `/api/paymock` на API без rewrite.
CORS на бэкенде выключен, и он не нужен. Цели прокси задаются в `frontend/.env.local` (шаблон — `frontend/.env.example`):

| Переменная | По умолчанию | Зачем |
|---|---|---|
| `SHOP_API_URL` | `http://localhost:8000` | цель прокси `/api/shop` и источник `gen:api` |
| `PAYMOCK_API_URL` | `http://localhost:8001` | цель прокси `/api/paymock`, dev-маршрута и `gen:api` |
| `PAYMOCK_MERCHANT_API_KEY` | `sk_test_payrecon_dev` | ключ магазина для dev-маршрута создания платежа |

У переменных нет префикса `VITE_`, поэтому в клиентский бандл они не попадают.

**Свой стенд дорожки B** (D-0028) — отдельный compose-проект, не мешает dev-compose основного каталога:
`docker-compose.local.yml` (вне git) задаёт теги `:lane-b` и порты postgres 15491, shop 18491, paymock 18492,
frontend 18490.

```bash
docker compose -p payrecon-lane-b -f docker-compose.yml -f docker-compose.local.yml up -d --build --wait
printf 'SHOP_API_URL=http://localhost:18491\nPAYMOCK_API_URL=http://localhost:18492\n' > frontend/.env.local
```

## Сборка и проверки

```bash
npm run build     # tsc -b (строгий tsconfig.app.json) и vite build в dist/
npm run lint      # Oxlint, правила хуков React — ошибки (.oxlintrc.json)
npm run preview   # prod-сборка с тем же прокси API, без dev-маршрута
```

Тестов фронта нет (D-0006): проверки — сборка, линт и сценарий руками. После сборки ключа магазина в бандле
быть не должно: `grep -r sk_test frontend/dist` пуст.

## Контейнер

`docker compose up` поднимает сервис `frontend` последним: после того как `shop-api` и `paymock-api` стали healthy.
`up --wait` ждёт и его healthcheck (`wget` по `/`). SPA открывается на `http://localhost:8080`.

- **Образ** — `frontend/Dockerfile`: stage `node:22-alpine` (`npm ci`, `npm run build`) и раздача
  `nginxinc/nginx-unprivileged:1.30.5-alpine` от uid 101 на порту 8080. Базы меняются через `--build-arg NODE_IMAGE`,
  `NGINX_IMAGE`. `frontend/.dockerignore` не пускает в контекст `node_modules`, `dist` и `.env*`; корневой
  `.dockerignore` не пускает `frontend/` в контекст образов сервисов.
- **nginx** (`frontend/nginx.conf`) — один origin: `/api/shop/` → `shop-api:8000`, `/api/paymock/` →
  `paymock-api:8000`, путь уходит как есть (сервисы сами слушают свои префиксы). Цели заданы переменными и
  резолвятся через DNS Docker (`resolver 127.0.0.11`): nginx стартует без API и переживает пересоздание
  контейнера API. Со статическим `proxy_pass` он держал бы адрес со старта и отдавал 502. `Authorization`
  проходит как есть, своего nginx не добавляет.
- **Маршруты SPA** — `try_files $uri /index.html`: перезагрузка на `/history` или `/orders?offset=20` отдаёт
  страницу, а не 404. `index.html` — `Cache-Control: no-cache`, `/assets/*` (имена с хешем) — `max-age` год,
  `immutable`.
- **Переменные compose**: `PUBLISH_FRONTEND_PORT` (по умолчанию 8080) — опубликованный порт, `IMAGE_TAG` — тег образа
  `payrecon-frontend`, как у сервисов. Параллельный стенд задаёт свой `PUBLISH_FRONTEND_PORT`, иначе займёт 8080.
- **Пополнение в контейнере.** Это prod-сборка: dev-маршрута `/dev/paymock/payments` нет ни в бандле, ни в nginx.
  На `/top-up` виден шаг «1. Сумма» с выключенной кнопкой «Создать платёж — подключается в 5.3», шагов «Карта» и
  «Статус» нет. Ключ магазина живёт только в окружении `paymock-api`, в образе его нет:
  `docker compose exec frontend grep -r sk_test /usr/share/nginx/html` пуст. Сквозной путь картой — в `npm run dev`.
- Ручки `paymock` открыты на порту фронта целиком. Поверхность та же, что у опубликованного `paymock-api`: ручки
  мерчанта требуют ключ.

## CI

`.github/workflows/frontend.yml` запускается на push в `main`, на pull request и вручную, если менялись `frontend/**`
или сам workflow. Шаги: `npm ci`, `npm run lint`, `npm run build`, проверка «ключа магазина в `dist` нет»
(`grep -r sk_test dist` падает при находке), `docker build` образа без пуша. Node — из `frontend/.nvmrc`. Кэш npm
задан явно (`cache: npm`, `cache-dependency-path: frontend/package-lock.json`): в `package.json` нет
`packageManager`, и автокэш `setup-node` не включается. Локально — те же команды из `frontend/`.

## Типы API

Типы генерирует `openapi-typescript` (devDependency, без runtime) из OpenAPI живых сервисов:

```bash
SHOP_API_URL=http://localhost:18491 PAYMOCK_API_URL=http://localhost:18492 npm run gen:api
```

Результат — `src/api/generated/{shop,paymock}.d.ts`. Файлы коммитятся: сборке не нужен живой бэкенд. После правки
ручек бэкенда типы перегенерируются, расхождение ловит `tsc -b`.

Слои: страницы → API-функции (`src/api/shop.ts`, `src/api/paymock.ts`) → транспорт `src/api/client.ts`. Страницы
`fetch` не вызывают. Клиент разбирает `ErrorBody` в `ApiError {status, code, message, extra, retryAfter}`, тексты
ошибок берутся по `code` из `src/api/errors.ts`, `message` сервера — запасной вариант.

## Сессия

Demo-JWT хранится в `sessionStorage` как `{token, expiresAt, customer}`: переживает перезагрузку, у каждой вкладки
своя сессия. Сессия кончается при истечении `expires_in`, по «Выходу» (локально: ручки logout нет) и на любой 401
запроса с токеном. Ключ подписи живёт в памяти `shop-api`, поэтому после его рестарта следующий запрос вернёт 401 и
приведёт на вход с текстом «Сессия истекла».

## Пополнение до 5.3: dev-путь платежа

Платёж в `paymock` создаёт сервер магазина своим ключом; браузер этого ключа знать не должен. Пополнение в `shop`
есть с 4.1, но SPA переходит на него в 5.3; до того платёж создаёт dev-маршрут прокси Vite:

- SPA шлёт `POST /dev/paymock/payments` с `Idempotency-Key: <uuid>` и `merchant_reference: spa-dev-<uuid>`;
- прокси переписывает путь в `/api/paymock/v1/payments` и ставит `Authorization: Bearer <PAYMOCK_MERCHANT_API_KEY>`;
- ответ несёт `client_secret`, им форма подтверждает платёж в публичной ручке `paymock`.

Маршрут есть только у `npm run dev`. В prod-сборке кнопка «Создать платёж» выключена с текстом «подключается в 5.3»
(`import.meta.env.DEV`), и путь создания платежа в бандл не попадает. В 5.3 dev-маршрут заменяется созданием
пополнения в `shop`.

Платежи dev-пути остаются в ленте событий `paymock` стенда с `merchant_reference spa-dev-*`, которых магазин не знает.

## Тестовые карты

| Номер | Исход |
|---|---|
| `4242 4242 4242 4242` | `succeeded` — оплачено |
| `4000 0000 0000 0002` | `failed`, `card_declined` — карта отклонена |
| `4000 0000 0000 9995` | `failed`, `insufficient_funds` — на карте недостаточно средств |
| любой другой | `422 card_not_supported` |

Срок — любой месяц 1–12 и год 2000–2100, CVC — 3–4 цифры. Номера с кнопкой подстановки — в подсказке формы.

## Ограничения

- **Карта (PCI).** Номер карты вводится в форму SPA магазина и уходит прямо в мок (D-0010). Номер живёт только в
  состоянии формы: не логируется, не сохраняется и стирается после ответа оператора. В проде поле карты — iframe
  оператора.
- **«На балансе» — в 5.3.** Страница показывает только статус «у оператора». С 4.1 в `shop` есть пополнение
  (`POST/GET /top-ups`) и приём вебхука — зачисление на баланс работает на сервере (`docs/web/web-shop-top-ups.md`);
  страница переходит на него в 5.3 (D-0029).
- **Платёж dev-пути баланс не меняет.** Его `merchant_reference` — `spa-dev-*`, пополнения с такой ссылкой нет: вебхук
  `paymock` магазин принимает с исходом `rejected`.
- **Успешная оплата заказа вживую — после пополнения через `shop`** (D-0027). У demo-счетов баланс 0.00; до 5.3 SPA
  пополняет только dev-путём, который баланс не меняет, поэтому из интерфейса оплата заканчивается
  `insufficient_funds`. Исходы «оплачено» и `busy` — ветки интерфейса по кодам контракта.
- **Служебный покупатель `Fuzz`** из сида виден на экране входа: его отдаёт `GET /demo/customers`. Фронт его не прячет:
  фильтр по имени был бы magic string.
- **Проводки в истории вживую — с пополнением через `shop`** (D-0029; из интерфейса — 5.3). Без зачислений лента
  demo-счетов пуста. Строки `order_debit` и
  `topup_credit` — ветки интерфейса по контракту `LedgerEntryOut`; вживую они появятся вместе с успешной оплатой.
