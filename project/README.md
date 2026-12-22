# QuantFlow · итоговый проект

Сервис расчёта VaR и ES для варианта 7 (GOLF) на базе Monte Carlo из [lab9](../lab9/README.md). C++ считает риск, FastAPI принимает HTTPS-запросы, PostgreSQL хранит результаты и версии позиций. В проект также перенесён опыт с [консистентным хешированием](tools/consistent_hashing.py).

[Как залить проект на GitHub и показать CI/CD](README-CICD.md)

### 1. Образ приложения

- **Сборка C++ и тесты.** Первый этап Dockerfile выполняет CMake и CTest. Во второй этап копируется готовый mc-var. `USER quant` запускает сервер от UID 10001, а `CMD` указывает точку входа FastAPI. [Dockerfile, строки 1–22](Dockerfile#L1-L22)
- **Как API вызывает C++.** Функция `calculate()` запускает mc-var с параметрами запроса и читает VaR и ES из вывода. Ядро задаёт зерно по индексу сценария, поэтому можно менять число потоков и получать тот же результат. [api/main.py, строки 42–55](api/main.py#L42-L55) · [mc-var/main.cpp, строки 37–56](engine/apps/mc-var/main.cpp#L37-L56)

### 2. Образ PostgreSQL

- **Образ и инициализация.** `FROM postgres:17-alpine` задаёт базовый образ, `COPY` помещает SQL в каталог инициализации PostgreSQL. Скрипт создаёт таблицы `risk_runs` и `positions` и записывает начальную позицию GOLF. [db/Dockerfile, строки 1–2](db/Dockerfile#L1-L2) · [db/schema.sql, строки 3–25](db/schema.sql#L3-L25)
- **Хранение результатов.** Compose монтирует именованный том `pgdata` в каталог базы. Обработчик `create_risk()` сохраняет расчёт через `INSERT`. Условие `ON CONFLICT` вместе с ограничением `UNIQUE` позволяет сохранить один результат для одинаковых параметров. [compose.yaml, строки 4–17](compose.yaml#L4-L17) · [api/main.py, строки 68–90](api/main.py#L68-L90) · [db/schema.sql, строка 15](db/schema.sql#L15)
- **Условная запись из lab9.** `UPDATE` проверяет версию в `WHERE` и одновременно меняет количество и версию. Если другой запрос успел обновить строку, API возвращает 409 и текущее состояние. [api/main.py, строки 110–124](api/main.py#L110-L124)

### 3. OpenSSL и HTTPS

- **Выпуск сертификата.** В `subjectAltName` заданы localhost и 127.0.0.1. Команды `openssl req` и `openssl x509` создают учебный CA и подписывают серверный сертификат, `openssl verify` проверяет цепочку. [scripts/tls.sh, строки 34–56](scripts/tls.sh#L34-L56)
- **Использование сертификата.** `tls-init` копирует сертификат и ключ в том с правами для пользователя приложения. Uvicorn получает их через параметры командной строки. Проба Compose обращается к `/health` по HTTPS. [Копирование в Compose](compose.yaml#L19-L39) · [Подключение тома и пробы](compose.yaml#L50-L58) · [Dockerfile, строка 22](Dockerfile#L22) · [HTTPS-проба](api/healthcheck.py#L8-L12)

### 4. CI/CD и тесты

- **CI.** Workflow запускает `smoke.sh` на PR, push по указанным путям и вручную. Скрипт собирает оба образа, запускает отдельную композицию, тестирует API и перепроверяет данные после перезапуска БД и API. [Workflow, строки 3–22](../.github/workflows/quantflow-project.yml#L3-L22) · [tests/smoke.sh, строки 26–38](tests/smoke.sh#L26-L38)
- **Что проверяют тесты.** Имя хоста и доверие к CA, совпадение VaR и ES на 1 и 4 потоках, ответы 200 и 409 при двух конкурентных обновлениях и чтение сохранённых данных после перезапуска. [HTTPS](tests/smoke.py#L12-L28) · [Monte Carlo](tests/smoke.py#L48-L59) · [Конфликт версий](tests/smoke.py#L73-L88) · [Сохранность данных](tests/smoke.py#L101-L105)
- **CD.** `needs: test` ставит публикацию в зависимость от успешной проверки. Задание `delivery` запускается при push в основную ветку, повторно проверяет публикуемые образы и отправляет оба в GHCR с тегом SHA коммита. [Workflow, строки 24–45](../.github/workflows/quantflow-project.yml#L24-L45)

Workflow находится в корневой папке `.github/workflows/`, где его подхватывает GitHub Actions.

## 1. Запустить оба контейнера

Понадобятся Docker с Compose v2, OpenSSL, curl и Python 3 для тестов. Команды выполнять из `project`.

```bash
bash scripts/tls.sh
docker compose up -d --build --wait
docker compose ps -a
curl --cacert .tls/ca.crt https://localhost:8443/health
```

Если macOS выбирает системный LibreSSL, можно указать Homebrew OpenSSL командой `OPENSSL=/opt/homebrew/bin/openssl bash scripts/tls.sh`. Успешный ответ `/health` — `{"status":"ok","database":"postgresql"}`. Контейнер `tls-init` после копирования сертификата и ключа штатно завершится с кодом 0. Закрытый ключ CA остаётся на хосте в `.tls/`. Приложение получает только серверный сертификат и его ключ через том для чтения.

Compose публикует только `127.0.0.1:8443`. Это локальная конфигурация для демонстрации, с учебным CA и без пользовательской аутентификации. Для своего первого запуска можно задать `POSTGRES_PASSWORD` через переменную окружения или в локальном `.env`. Пароль PostgreSQL задаётся при создании базы. Для существующего тома смена переменной сама по себе пароль пользователя в БД не меняет.

## 2. Показать Monte Carlo и PostgreSQL

Пустой JSON использует настройки lab9: GOLF, 2 000 000 сценариев, seed 1259, горизонт 12 дней, σ = 0,012 и 4 потока.

```bash
api() { curl --cacert .tls/ca.crt -sS "$@"; }

api -i -H 'Content-Type: application/json' -d '{}' https://localhost:8443/v1/risk
api -i -H 'Content-Type: application/json' -d '{"threads":1}' https://localhost:8443/v1/risk
```

Ожидаемые значения **VaR₉₉ = 90 015,24**, **ES₉₉ = 102 623,47** при обоих числах потоков. Каждому сценарию соответствует своё зерно по индексу, поэтому распределение работы по потокам сохраняет результат. При первом наборе параметров сервер возвращает **201** и ID. Повтор с тем же набором возвращает сохранённую строку с **200**. Ограничение уникальности в PostgreSQL сохраняет один результат, даже если два одинаковых запроса пришли одновременно.

```bash
# Прочитать запись по ID из первого ответа
api https://localhost:8443/v1/risk/1

# Показать данные напрямую в PostgreSQL
docker compose exec -T db psql -U quantflow -d quantflow -c \
  'SELECT id, symbol, seed, threads, var99, es99 FROM risk_runs ORDER BY id;'

# Перезапустить контейнеры и показать, что данные остались на томе
docker compose restart db app
docker compose up -d --wait --no-build
api https://localhost:8443/v1/risk/1
```

Если нужен исходный вывод или график времени для защиты, запусти ядро напрямую с теми же параметрами и меняй `--threads`. Так каждый вызов пересчитывает сценарии и выводит `parallel_ms`, `serial_ms`, `total_ms`. Исходные [21 замер из lab9](../lab9/docs/measurements.md) измерялись этим способом.

```bash
docker compose exec -T app mc-var \
  --paths 2000000 --horizon 12 --sigma 0.012 --seed 1259 --threads 4
python3 tools/consistent_hashing.py 5 140000 1 10 100
```

## 3. Показать условную запись из lab9

В новом томе у позиции GOLF количество 100 и версия 0. Имитируем двух клиентов, которые прочитали одну версию. Первый добавляет 10, второй пытается вычесть 30 по прежней версии. SQL в `adjust_position` проверяет версию и обновляет её одной командой `UPDATE … WHERE version = … RETURNING …`.

```bash
position=https://localhost:8443/v1/positions/GOLF
api "$position"
api -i -H 'Content-Type: application/json' \
  -d '{"delta":10,"expected_version":0}' "$position/adjustments"
api -i -H 'Content-Type: application/json' \
  -d '{"delta":-30,"expected_version":0}' "$position/adjustments"
api -i -H 'Content-Type: application/json' \
  -d '{"delta":-30,"expected_version":1}' "$position/adjustments"
api "$position"
```

Первое изменение даёт 110 и версию 1. Второе отвечает **409 Conflict** с текущим состоянием. После чтения новой версии повтор сохраняет **80, версия 2**. Если позицию уже меняли, возьми актуальную версию из GET и увеличь её на единицу для последнего запроса. Интеграционный тест проводит такой же опыт с двумя параллельными запросами на свежей базе.

## 4. Показать сертификат и CI/CD

```bash
openssl verify -CAfile .tls/ca.crt .tls/server.crt
openssl x509 -in .tls/server.crt -noout -subject -issuer -dates
openssl s_client -connect 127.0.0.1:8443 -servername localhost \
  -verify_hostname localhost -verify_return_error -CAfile .tls/ca.crt -brief </dev/null

bash tests/smoke.sh
```

Проверка создаёт отдельную базу и сертификаты, выбирает свободный порт и удаляет свои тестовые тома после завершения. Она проверяет доверенный HTTPS, отказ при неверном имени или неизвестном CA, одинаковые VaR/ES на 1 и 4 потоках, отсутствие дублей в БД, конфликт версий и чтение после перезапуска. Основная демонстрационная база при этом остаётся доступной.

На **GitHub → Actions → QuantFlow Project** видно состояние конвейера. CI запускается для PR, push по затронутым путям и вручную. CD при push в основную ветку повторяет проверку образов перед публикацией. Оба получают тег SHA проверенного коммита: `ghcr.io/<owner>/<repo>-project:<sha>` и `ghcr.io/<owner>/<repo>-project-db:<sha>`. Выпуск заканчивается публикацией образов. Для демонстрации готового выпуска можно задать `APP_IMAGE` и `DB_IMAGE` этими именами, выполнить `docker compose pull app db`, затем `docker compose up -d --wait --no-build`. Сертификаты создаются отдельно для окружения.

`docker compose down` останавливает проект и сохраняет том базы. При следующем запуске можно снова прочитать те же записи.
