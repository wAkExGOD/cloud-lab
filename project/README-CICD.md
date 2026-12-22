# Как залить QuantFlow на GitHub и показать CI/CD

На защите удобно показать одну цепочку: **pull request → зелёные тесты → слияние в основную ветку → два образа в GHCR → запуск этих образов локально**.

## 1. Отправить проект на GitHub

Команды выполняй из корня репозитория, где рядом находятся папки «lab9» и «project». Сначала проверь адрес удалённого репозитория и статус файлов.

~~~bash
git remote -v
git status --short
~~~

В текущем репозитории уже есть удалённый репозиторий с именем **origin**. Если его адрес — нужный GitHub-репозиторий и у тебя есть доступ на запись, создай ветку для защиты и отправь только файлы проекта и workflow. Если Git попросит авторизацию, можно выполнить **gh auth login**, затем **gh auth setup-git** для доступа по HTTPS. [Подключение локального репозитория к GitHub](https://docs.github.com/en/migrations/importing-source-code/using-the-command-line-to-import-source-code/adding-locally-hosted-code-to-github)

~~~bash
git switch -c demo/quantflow-cicd
git add project .github/workflows/quantflow-project.yml
git diff --cached --name-only
git commit -m "Add QuantFlow project and CI/CD"
git push -u origin demo/quantflow-cicd
~~~

Перед коммитом проверь список файлов. В нём должны быть Dockerfile приложения и базы, Compose, исходники, тесты, README и **.github/workflows/quantflow-project.yml**. Локальные ключи и пароли из **project/.tls/** и **project/.env** исключены через **project/.gitignore**. GitHub Actions сам выпустит временный сертификат при запуске теста.

### Если нужен новый репозиторий только под проект

Создай на GitHub пустой репозиторий, например **quantflow-final**, без начального README. В предыдущем блоке выполни команды до git commit включительно. Затем экспортируй только проект и workflow в новую папку. Так исходный **origin** останется привязан к репозиторию лабораторных. Папка **project/** и путь **.github/workflows/** должны лежать рядом в корне нового репозитория. [Загрузка существующего кода в новый репозиторий](https://docs.github.com/en/migrations/importing-source-code/using-the-command-line-to-import-source-code/adding-locally-hosted-code-to-github)

~~~bash
new_repo=../quantflow-final
mkdir "$new_repo"
git archive HEAD project .github/workflows/quantflow-project.yml | tar -x -C "$new_repo"
cd "$new_repo"
git init -b main
git add project .github/workflows/quantflow-project.yml
git commit -m "Add QuantFlow project and CI/CD"
git remote add origin https://github.com/OWNER/quantflow-final.git
git push -u origin main
~~~

Замени **OWNER** на свой логин или владельца репозитория. Первый push в основную ветку уже может запустить публикацию. Для демонстрации этапа PR сделай небольшое изменение в README, отправь отдельную ветку и пройди шаги ниже. Ссылки на lab9 в основном README относятся к исходному репозиторию.

## 2. Показать CI на pull request

1. На GitHub открой **Pull requests → New pull request**. Выбери основную ветку как **base** и **demo/quantflow-cicd** как **compare**.
2. Создай PR. В его проверках или во вкладке **Actions → QuantFlow Project** открой задание **test** и разверни вывод **smoke.sh**.
3. Покажи, что CTest прошёл, HTTPS проверяет сертификат, VaR и ES совпали на одном и четырёх потоках, одна конкурентная запись получила **409**, а данные остались после перезапуска PostgreSQL.
4. На запуске для PR задание **delivery** пропущено по условию workflow. Зелёный **test** означает, что изменения прошли CI и готовы к слиянию.

Если в **Actions** пусто, проверь, что Actions разрешены в настройках репозитория, workflow находится в корневой **.github/workflows/** и коммит затронул **project/** или сам workflow. Кнопка **Run workflow** после появления workflow в основной ветке позволяет повторить CI вручную.

## 3. Показать CD после слияния

Слей PR в основную ветку и открой новый запуск **QuantFlow Project** для события **push**. Проверь, что:

- сначала зелёным завершился **test**;
- **delivery** снова собрал и проверил образы перед публикацией;
- в шаге **Publish commit-tagged app and database images** видны успешные **docker push** для приложения и базы и дайджесты образов.

В **Packages** владельца репозитория должны появиться два образа. Оба получают полный SHA коммита, который запустил публикацию. У публикации в GHCR свой job с разрешением **packages: write**. GitHub автоматически выдаёт ему **GITHUB_TOKEN**, отдельный секрет для публикации добавлять не требуется. [Публикация пакетов из GitHub Actions](https://docs.github.com/en/packages/managing-github-packages-using-github-actions-workflows/publishing-and-installing-a-package-with-github-actions)

~~~text
ghcr.io/owner/repository-project:SHA
ghcr.io/owner/repository-project-db:SHA
~~~

Если **delivery** пропущен, проверь тип события и ветку. Он запускается только по **push** в ветку, которая назначена основной в GitHub.

Если в логе есть **Pushed** для слоёв, проверь, появилась ли строка **digest: sha256:…** для каждого из двух тегов. Образ приложения и образ базы публикуются по очереди. Наличие дайджеста приложения подтверждает первую публикацию, даже если следующий push завершился ошибкой. Workflow отправляет только манифест проверенной платформы **linux/amd64**. После изменения workflow нужен новый коммит в основной ветке, повтор старого запуска использует старый коммит. [Публикация одного манифеста в Docker](https://docs.docker.com/reference/cli/docker/image/push/) · [Повтор запуска в GitHub Actions](https://docs.github.com/en/actions/managing-workflow-runs-and-deployments/managing-workflow-runs/re-running-workflows-and-jobs)

Если GHCR снова отвечает **denied**, открой настройки именно того пакета, чей push упал. Для уже существующего пакета в **Package settings → Manage Actions access** у репозитория должен быть доступ **Write**. После исправления доступа можно повторить упавший job. [Доступ GitHub Actions к пакетам](https://docs.github.com/en/packages/learn-github-packages/configuring-a-packages-access-control-and-visibility)

## 4. Показать запуск опубликованных образов

Скопируй полные имена обоих образов из журнала **delivery**. Если пакеты приватные, локально выполни **docker login ghcr.io -u ТВОЙ_ЛОГИН** и введи personal access token **classic** с правом **read:packages** и доступом к пакетам. Публичные образы можно скачать без входа. На Apple Silicon для опубликованных с **ubuntu-latest** образов можно указать **export DOCKER_DEFAULT_PLATFORM=linux/amd64**, чтобы Docker Desktop использовал эмуляцию. [Как скачать образ из GHCR](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry)

Выполни команды из **project/**. Отдельное имя композиции и порт 8444 позволяют оставить локальную сборку на порту 8443.

~~~bash
export APP_IMAGE='ghcr.io/owner/repository-project:SHA'
export DB_IMAGE='ghcr.io/owner/repository-project-db:SHA'
export HTTPS_PORT=8444

bash scripts/tls.sh
docker compose -p quantflow-release pull app db
docker compose -p quantflow-release up -d --wait --no-build
docker compose -p quantflow-release images

curl --cacert .tls/ca.crt https://localhost:8444/health
curl --cacert .tls/ca.crt -H 'Content-Type: application/json'   -d '{}' https://localhost:8444/v1/risk
~~~

Ожидаемый результат — **/health** отвечает **200**, а расчёт возвращает **VaR₉₉ = 90 015,24** и **ES₉₉ = 102 623,47**. Флаг **--no-build** показывает, что запущены скачанные образы. Для остановки этой композиции выполни **docker compose -p quantflow-release down**.

**Что сказать преподавателю.** CI на проверке PR собирает образы и прогоняет тесты. CD после слияния публикует проверенные образы в реестр с тегом коммита. На защите я скачиваю эти образы из GHCR и запускаю их через Compose. Это непрерывная доставка, а запуск окружения в этой схеме выполняется отдельной командой.

[Workflow проекта](../.github/workflows/quantflow-project.yml) · [Реализация и локальная демонстрация](README.md)
