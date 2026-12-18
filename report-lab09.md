# Лабораторная работа 09. DevSecOps CI/CD на GitHub Actions

| Параметр          | Значение                                                                      |
|-------------------|-------------------------------------------------------------------------------|
| Автор             | Valentin Igrevsky                                                             |
| Электронная почта | valentin.igrevsky@gmail.com                                                   |
| ОС                | Kali Linux                                                                    |
| Репозиторий       | [Valentin-Igrevsky/bashlab09](https://github.com/Valentin-Igrevsky/bashlab09) |
| Приложение        | Python / Flask, SQLite, Docker                                                |
| Платформа CI      | GitHub Actions, ubuntu-latest                                                 |

## Задание 1: Создание структуры и подготовка приложения

Создан отдельный репозиторий `bashlab09`, основная ветка - `develop`

```bash
mkdir -p lab09/{app,pipeline/{sast,sca,dast},.github/workflows}
cd lab09
git init -b develop
git -C ../lab08 show 18c0af0:vulnerable-app/app.py > app/app.py
```

Скопированы также Dockerfile, зависимости и учебный `secret.txt`. Для проверки трех собственных правил добавлены
демонстрационный SECRET_KEY, маршрут `/calculate` с `eval` и устаревшая зависимость `requests==2.19.1`. Это учебные
примеры; реальных ключей в исходниках нет. Исходное задание сохранено в `ASSIGNMENT.md`.

```text
.github/workflows/devsecops.yml
app/{app.py,Dockerfile,requirements.txt,files/secret.txt}
docker-compose.yml
pipeline/sast/{semgrep-rules.yml,checkov-config.yaml}
pipeline/sca/{dependency-check.sh,hints.xml}
pipeline/dast/{zap_scan.sh,zap-baseline.conf}
pipeline/merge_reports.py
```

---

## Задание 2: Локальный запуск и проверка доступности

Исходный стенд собран и запущен локально:

```bash
docker compose up -d --build
curl -i http://127.0.0.1:8080/
```

Сохраненные заголовки ответа:

```http
HTTP/1.1 200 OK
Server: Werkzeug/2.2.3 Python/3.11.18
Date: Fri, 18 Dec 2026 05:53:55 GMT
Content-Type: text/html; charset=utf-8
Content-Length: 625
Set-Cookie: session=guest-session-id; Path=/
Connection: close
```

Главная страница возвращала HTTP 200 и ссылки на `/echo`, `/search`, `/login`, `/profile`, `/admin`, `/files/`. Порт
опубликован только на `127.0.0.1:8080`. Docker Compose создал контейнер `lab09-app-1` и сеть `lab09_default`.

---

## Задание 3: Настройка GitHub Actions

Создан workflow `DevSecOps Pipeline` с пятью jobs. `sast` и `sca` выполняются независимо; `build-and-scan` ожидает оба,
`dast` - сборку, `report` запускается с `if: always()`.

Все внешние actions закреплены по SHA коммита. Токен имеет только `contents: read`, сохранение checkout-учетных данных и
создание ZAP issues отключены. Для готовности стенда используется HTTP-проверка с ограниченным числом повторов;
остановка выполняется всегда.

Ниже итоговый workflow в режиме аудита:

```yaml
name: DevSecOps Pipeline
on:
  push:
    branches: [ develop, main, quality-gates ]
    paths-ignore: [ 'report-lab09.md', 'evidence/**', 'README.md' ]
  pull_request:
    branches: [ main ]
  workflow_dispatch:
    inputs:
      isolate_dast:
        description: Bypass the Trivy gate to test the DAST gate independently
        type: boolean
        default: false
permissions:
  contents: read
env:
  IMAGE_NAME: lab09-app
  APP_PORT: '8080'
jobs:
  sast:
    name: SAST - Semgrep + Checkov
    runs-on: ubuntu-latest
    timeout-minutes: 15
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0 # v7.1.0
        with:
          python-version: '3.11'
      - name: Install tools
        run: pip install semgrep==1.172.0 checkov==3.3.18
      - name: Semgrep scan
        run: semgrep --config pipeline/sast/semgrep-rules.yml --json --output pipeline/sast/semgrep-report.json app/
      - name: Checkov scan
        run: checkov --config-file pipeline/sast/checkov-config.yaml > pipeline/sast/checkov-report.json
      - name: Application security and report tests
        run: |
          python -m venv /tmp/app-tests
          /tmp/app-tests/bin/pip install -r app/requirements.txt
          /tmp/app-tests/bin/python -m unittest discover -s tests -v
      - uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9 # v7.0.2
        if: always()
        with:
          name: sast-reports
          path: pipeline/sast/*-report.json
          if-no-files-found: error
  sca:
    name: SCA - Dependency-Check
    runs-on: ubuntu-latest
    timeout-minutes: 15
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1
        with:
          persist-credentials: false
      - uses: actions/setup-java@d1374f8ac74474200d16ef8ecee22c7ae7a51880 # v6.3.0
        with:
          distribution: temurin
          java-version: '21'
      - name: Restore NVD snapshot
        id: nvd-cache
        uses: actions/cache@55cc8345863c7cc4c66a329aec7e433d2d1c52a9 # v6.1.0
        with:
          path: .cache/dependency-check
          key: nvd-11.1.1-seed-20261217-v1
      - name: Download verified NVD seed on cache miss
        if: steps.nvd-cache.outputs.cache-hit != 'true'
        run: |
          mkdir -p .cache/dependency-check
          curl --fail --location --retry 3 https://github.com/Valentin-Igrevsky/bashlab09/releases/download/nvd-seed-20261217/nvd-seed-11.1.1.tgz -o /tmp/nvd.tgz
          echo "cd91f994b10d93af82719c3c7f456dde898e7f889abbacde3393c494fc586d5e  /tmp/nvd.tgz" | sha256sum --check
          tar -xzf /tmp/nvd.tgz -C .cache/dependency-check
      - name: Install pinned Dependency-Check CLI
        run: |
          curl --fail --location --retry 3 https://github.com/dependency-check/DependencyCheck/releases/download/v11.1.1/dependency-check-11.1.1-release.zip -o /tmp/dc.zip
          echo '16f1c9de836a4e7353646d839cce36f0cfaf8db8d834b9eff9976b0854c9c423  /tmp/dc.zip' | sha256sum --check
          unzip -q /tmp/dc.zip -d /tmp/dc
          echo /tmp/dc/dependency-check/bin >> "$GITHUB_PATH"
      - name: Dependency-Check scan in audit mode
        env:
          DC_BIN: /tmp/dc/dependency-check/bin/dependency-check.sh
        run: pipeline/sca/dependency-check.sh
      - uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9
        if: always()
        with:
          name: sca-reports
          path: pipeline/sca/reports/
          if-no-files-found: error
  build-and-scan:
    name: Build + Trivy Image Scan
    runs-on: ubuntu-latest
    timeout-minutes: 20
    needs: [ sast, sca ]
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1
        with:
          persist-credentials: false
      - name: Build Docker image
        run: docker build -t "${IMAGE_NAME}:${GITHUB_SHA}" app/
      - name: Trivy image scan
        uses: aquasecurity/trivy-action@ed142fd0673e97e23eac54620cfb913e5ce36c25 # v0.36.0
        with:
          version: v0.77.0
          image-ref: ${{ env.IMAGE_NAME }}:${{ github.sha }}
          format: json
          output: pipeline/trivy-report.json
          severity: HIGH,CRITICAL
          scanners: vuln
          exit-code: '0'
          cache: 'true'
      - uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9
        if: always()
        with:
          name: trivy-report
          path: pipeline/trivy-report.json
          if-no-files-found: error
  dast:
    name: DAST - OWASP ZAP
    runs-on: ubuntu-latest
    timeout-minutes: 15
    needs: build-and-scan
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1
        with:
          persist-credentials: false
      - name: Start application
        run: docker compose up -d --build
      - name: Wait for app readiness
        run: |
          for i in $(seq 1 30); do
            if curl --fail --silent "http://127.0.0.1:${APP_PORT}/" >/dev/null; then exit 0; fi
            sleep 2
          done
          docker compose logs
          exit 1
      - name: ZAP baseline scan
        uses: zaproxy/action-baseline@de8ad967d3548d44ef623df22cf95c3b0baf8b25 # v0.15.0
        with:
          target: http://127.0.0.1:${{ env.APP_PORT }}
          docker_name: zaproxy/zap-stable@sha256:d0fa70b1d435b883ed66ab97f8b50a5406dc75e9fbaeef80a8884293c8f9437c
          rules_file_name: pipeline/dast/zap-baseline.conf
          cmd_options: -z "-silent"
          allow_issue_writing: false
          fail_action: false
          artifact_name: zap-raw-reports
      - name: Collect ZAP reports
        if: always()
        run: |
          mkdir -p pipeline/dast/reports
          test ! -f report_json.json || cp report_json.json pipeline/dast/reports/zap-report.json
          test ! -f report_html.html || cp report_html.html pipeline/dast/reports/zap-report.html
          test ! -f report_xml.xml || cp report_xml.xml pipeline/dast/reports/zap-report.xml
      - name: Stop application
        if: always()
        run: docker compose down
      - uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9
        if: always()
        with:
          name: dast-reports
          path: pipeline/dast/reports/
          if-no-files-found: error
  report:
    name: Unified Report
    runs-on: ubuntu-latest
    timeout-minutes: 5
    needs: [ sast, sca, build-and-scan, dast ]
    if: always()
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1
        with:
          persist-credentials: false
      - uses: actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333 # v8.0.2
        with:
          path: pipeline/artifacts/
      - uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0
        with:
          python-version: '3.11'
      - name: Merge reports
        run: python pipeline/merge_reports.py
      - uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9
        with:
          name: unified-report
          path: |
            pipeline/unified-report.html
            pipeline/unified-report.json
          if-no-files-found: error
```

---

## Задание 4: Собственные правила Semgrep

Добавлены три правила: интерполяция SQL, строковый SECRET_KEY и `eval`. Команда без `--error` сохраняет находки, не
блокируя аудит; ошибки конфигурации остаются ошибками job.

```yaml
rules:
  - id: python-sql-injection
    languages: [ python ]
    severity: ERROR
    message: User input is interpolated into SQL; use placeholders and parameters.
    metadata:
      cwe: CWE-89
    patterns:
      - pattern-either:
          - pattern: |
              $QUERY = f"..."
              ...
              $CUR.execute($QUERY, ...)
          - pattern: $CUR.execute(f"...", ...)
      - pattern-regex: (?is)\b(SELECT|INSERT|UPDATE|DELETE)\b
  - id: python-hardcoded-secret
    languages: [ python ]
    severity: ERROR
    message: A secret is embedded in source; obtain a secret value at runtime.
    metadata:
      cwe: CWE-798
    patterns:
      - pattern: $APP.config["SECRET_KEY"] = "..."
  - id: python-unsafe-eval
    languages: [ python ]
    severity: ERROR
    message: eval can execute arbitrary Python; use explicitly allowed operations.
    metadata:
      cwe: CWE-95
    pattern: eval(...)
```

---

## Задание 5: Конфигурация Checkov

Проверяется `app/Dockerfile` в рамках `dockerfile`. Docker Compose этим framework не анализируется. `soft-fail` включает
аудит, `skip-download` исключает загрузку дополнительных проверок.

```yaml
framework:
  - dockerfile
file:
  - app/Dockerfile
quiet: true
soft-fail: true
skip-download: true
output:
  - json
```

```bash
checkov --config-file pipeline/sast/checkov-config.yaml > pipeline/sast/checkov-report.json
```

---

## Задание 6: Локальный скрипт OWASP Dependency-Check

Использован Dependency-Check 11.1.1 с совместимой базой H2 из lab07. Время последнего изменения NVD в снимке -
`2026-12-17T20:37:16Z`. Без ключа NVD CI восстанавливает этот снимок из релиза и кэширует его; SHA256 проверяется перед
распаковкой. Версия 11.1.1 выбрана для совместимости со снимком, а не как заявление об актуальности движка.

Экспериментальный pip analyzer включен. Для Flask, Werkzeug и Requests добавлены hints с вендорами CPE: без них исходное
сопоставление пропускало CVE этих пакетов. Hints добавляют сведения о компонентах и не подавляют уязвимости. Sonatype
OSS Index, RetireJS и KEV отключены; результаты относятся к базе NVD указанной даты.

```bash
#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
DATA_DIR=${DC_DATA_DIR:-$ROOT/.cache/dependency-check}
OUT_DIR=${SCA_OUT_DIR:-$ROOT/pipeline/sca/reports}
DC_BIN=${DC_BIN:-dependency-check}
mkdir -p "$DATA_DIR" "$OUT_DIR"
args=(--project lab09 --scan "$ROOT/app" --out "$OUT_DIR" --data "$DATA_DIR"
      --hints "$ROOT/pipeline/sca/hints.xml" --format JSON --format HTML --enableExperimental --disableOssIndex
      --disableRetireJS --disableKnownExploited --failOnCVSS 9)
if [[ ${DC_UPDATE:-0} == 1 ]]; then
  if [[ -n ${NVD_API_KEY:-} ]]; then args+=(--nvdApiKey "$NVD_API_KEY"); fi
else
  test -s "$DATA_DIR/odc.mv.db" || { echo 'Missing NVD database; restore the documented seed or use DC_UPDATE=1.' >&2; exit 3; }
  args+=(--noupdate)
fi
set +e
"$DC_BIN" "${args[@]}" 2>&1 | tee "$OUT_DIR/scan.log"
status=${PIPESTATUS[0]}
set -e
printf '%s\n' "$status" > "$OUT_DIR/exit-code.txt"
test -s "$OUT_DIR/dependency-check-report.json" || exit 3
if (( status != 0 && status != 1 )); then exit "$status"; fi
if [[ ${SCA_GATE:-audit} == block ]]; then exit "$status"; fi
```

В CI используется Java 21 и официальный ZIP CLI с проверкой SHA256. В локальном окружении анализ выполнен установленным
CLI; данные скопированы в каталог лабораторной. Порог SCA - CVSS 9; максимальный CVSS исходных находок равен 7.5,
поэтому этот порог не срабатывал. `SCA_GATE=block` позволяет применять код возврата сканера; штатный режим
лабораторной - аудит. Для обновления базы предусмотрен `DC_UPDATE=1`, ключ передается через окружение.

Метаданные использованного снимка:

```json
{
  "engineVersion": "11.1.1",
  "sha256": "cd91f994b10d93af82719c3c7f456dde898e7f889abbacde3393c494fc586d5e",
  "dataSource": [
    {
      "name": "NVD API Last Checked",
      "timestamp": "2026-12-17T15:37:23-05"
    },
    {
      "name": "NVD API Last Modified",
      "timestamp": "2026-12-17T20:37:16Z"
    }
  ]
}
```

---

## Задание 7: Локальный скрипт OWASP ZAP

ZAP 2.17.1 закреплен по digest. Скрипт проверен локально до исправлений и после исправления логики приложения. Baseline
обходит страницы и выполняет пассивные проверки, не посылая активные SQLi/XSS payload.

```bash
#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
ZAP_IMAGE=${ZAP_IMAGE:-zaproxy/zap-stable@sha256:d0fa70b1d435b883ed66ab97f8b50a5406dc75e9fbaeef80a8884293c8f9437c}
TARGET_URL=${TARGET_URL:-http://127.0.0.1:8080}
OUT_DIR="$ROOT/pipeline/dast/reports"
mkdir -p "$OUT_DIR"
set +e
docker run --rm --network host --user "$(id -u):$(id -g)" -e HOME=/tmp \
  -v "$ROOT/pipeline/dast:/zap/wrk:rw" "$ZAP_IMAGE" \
  zap-baseline.py -t "$TARGET_URL" -c zap-baseline.conf \
  -J reports/zap-report.json -r reports/zap-report.html -x reports/zap-report.xml \
  -z '-silent' 2>&1 | tee "$OUT_DIR/scan.log"
status=${PIPESTATUS[0]}
set -e
printf '%s\n' "$status" > "$OUT_DIR/exit-code.txt"
test -s "$OUT_DIR/zap-report.json" || exit 3
if (( status > 2 )); then exit "$status"; fi
if [[ ${DAST_GATE:-audit} == block ]]; then exit "$status"; fi
```

Коды ZAP 1/2 принимаются в аудите при наличии JSON; технические ошибки не маскируются. `DAST_GATE=block` передает код
сканера вызывающему процессу. Файлы разных прогонов дополнительно сохранены раздельно в `evidence/`.

---

## Задание 8: Политика FAIL, WARN и IGNORE для ZAP

В конфигурации поля разделены табуляцией. FAIL/WARN - решения политики конвейера, встроенный Risk alert при этом не
меняется. По условию лабораторной отсутствие CSP, anti-clickjacking и раскрытие Server включены в FAIL, хотя их оценки
ZAP - Medium/Low.

```text
# Rule ID<TAB>Action<TAB>Description. Actions are policy, not ZAP severity.
10017	WARN	(Cross-Domain JavaScript Source File Inclusion)
10019	WARN	(Content-Type Header Missing)
10020	FAIL	(Missing Anti-clickjacking Header)
10021	WARN	(X-Content-Type-Options Header Missing)
10023	WARN	(Debug Error Messages)
10036	FAIL	(Server Version Disclosure)
10038	FAIL	(Content Security Policy Header Not Set)
10040	FAIL	(Secure Pages Include Mixed Content)
10010	WARN	(Cookie No HttpOnly Flag)
10054	WARN	(Cookie without SameSite Attribute)
10024	IGNORE	(Public username in this demo search URL)
10111	IGNORE	(Authentication Request Identified)
10112	IGNORE	(Session Management Response Identified)
40012	FAIL	(Active-only reflected XSS; not executed by baseline)
40014	FAIL	(Active-only persistent XSS; not executed by baseline)
40018	FAIL	(Active-only SQL Injection; not executed by baseline)
40019	FAIL	(Active-only MySQL Injection; not executed by baseline)
```

Информационные наблюдения о форме входа и сессии игнорируются при блокировке. Username в URL поиска - публичное значение
учебного справочника, контекстная утечка секрета не подтверждена. Эти три alert остаются в JSON и сводном отчете.
Правила 40012–40019 относятся к active scan и в baseline не выполняются.

---

## Задание 9: Агрегация отчетов в HTML

`pipeline/merge_reports.py` читает JSON Semgrep, Checkov, Dependency-Check, Trivy и ZAP из скачанных артефактов.
Результаты приводятся к общей структуре: источник, ID, уровень, цель, описание, исправление, CVSS и происхождение.
Выводятся HTML и нормализованный JSON.

Отсутствующий отчет помечается MISSING с `count: null`, а не нулем уязвимостей. Поврежденный JSON и неоднозначные
дубликаты вызывают ошибку. Фрагмент обработки наличия отчетов:

```python
def merge(input_dir):
    findings, scans = [], []
    for source, name in NAMES.items():
        matches = sorted(input_dir.rglob(name))
        if not matches:
            scans.append(dict(source=source, status='MISSING', count=None))
            continue
        if len(matches) != 1:
            raise ValueError(f'Ambiguous {source} reports: {matches}')
        data = json.loads(matches[0].read_text())
        rows = normalize(source, data)
        findings.extend(rows)
        scans.append(dict(source=source, status='PRESENT', count=len(rows)))
    return dict(scans=scans, findings=findings)
```

Все строки сканеров экранируются перед включением в HTML:

```python
esc = lambda value: html.escape(str(value), quote=True)
```

HTML автономный, внешние скрипты не подключаются. Три проверки подтверждают экранирование HTML-инъекций, явное
обозначение отсутствующих отчетов и отказ на поврежденном JSON. Находки разных инструментов не считаются уникальными
CVE; ZAP учитывается по экземплярам.

---

## Задание 10: Первый коммит и запуск пайплайна

Подписанный коммит структуры - `a7d87db`. Для подготовки релиза базы он сначала отправлен в `bootstrap`, затем создана
`develop`. Первый запуск инициирован через `workflow_dispatch`; после этого изменения кода запускали workflow по push.

```bash
git commit -S -m "feat(lab09): add reproducible DevSecOps pipeline skeleton"
git push -u origin develop
gh workflow run devsecops.yml --repo Valentin-Igrevsky/bashlab09 --ref develop
```

Первый технический запуск `50236707270` выявил неверное имя CLI в PATH:

```text
dependency-check: command not found
Process completed with exit code 127.
```

В коммите `ed90295` задан `DC_BIN=/tmp/dc/dependency-check/bin/dependency-check.sh`. Повторный запуск `50236856075` по
push завершил все пять jobs успешно и стал исходным прогоном для сравнения:

```json
{
  "run": 50236856075,
  "commit": "ed90295",
  "conclusion": "success",
  "jobs": {
    "SCA - Dependency-Check": "success",
    "SAST - Semgrep + Checkov": "success",
    "Build + Trivy Image Scan": "success",
    "DAST - OWASP ZAP": "success",
    "Unified Report": "success"
  }
}
```

---

## Задание 11: Анализ результатов SAST

Semgrep нашел **3** срабатывания уровня ERROR:

| Правило                   | Строка исходного app.py | CWE     | Причина                                           |
|---------------------------|------------------------:|---------|---------------------------------------------------|
| `python-hardcoded-secret` |                      13 | CWE-798 | SECRET_KEY записан строкой в коде                 |
| `python-sql-injection`    |                     131 | CWE-89  | Ввод логина и пароля включен в SQL через f-string |
| `python-unsafe-eval`      |                     218 | CWE-95  | Параметр expr передается в eval                   |

Строковый секрет доступен любому читателю исходников. SQLi позволяет изменять условие входа и обходить пароль. `eval`
интерпретирует Python-код клиента. Эти места исправлены в приложении.

Простое структурное SQL-правило обнаружило `/login`, но пропустило запрос `/search`, исполняемый внутри цикла. Поэтому
три срабатывания не являются полным перечнем ошибок приложения. Поиск также параметризован и проверяется регрессионным
тестом; для более полного SAST-покрытия требуется развитие taint-анализа.

Checkov обнаружил две проблемы:

| Проверка     | Причина                       | Исправление                                  |
|--------------|-------------------------------|----------------------------------------------|
| CKV_DOCKER_3 | Контейнер запускался без USER | Добавлен appuser, UID 10001                  |
| CKV_DOCKER_2 | Отсутствовал HEALTHCHECK      | Добавлена HTTP-проверка через urllib.request |

Исходная сводка Checkov:

```json
{
  "passed": 33,
  "failed": 2,
  "skipped": 0,
  "parsing_errors": 0,
  "resource_count": 1,
  "checkov_version": "3.3.18"
}
```

Отсутствие HEALTHCHECK влияет на наблюдаемость и обнаружение отказа; само по себе оно не доказывает отдельную
эксплуатацию. После исправлений Checkov не имеет failed/parsing errors.

---

## Задание 12: Анализ результатов SCA

Dependency-Check выявил **11 CVE** в трех прямых зависимостях. CVSS ниже взят из сохраненного JSON NVD, а рекомендуемые
версии соответствуют фактически установленным после исправлений:

| Пакет / версия  | CVE            | CVSS | Описание                                                                                         | Обновление |
|-----------------|----------------|-----:|--------------------------------------------------------------------------------------------------|------------|
| flask:2.2.5     | CVE-2026-27205 |  4.3 | Неполная установка Vary: Cookie при обращении к сессии; возможна утечка через кэширующий прокси. | 3.1.3      |
| requests:2.19.1 | CVE-2018-18074 |  7.5 | Authorization сохраняется при переходе HTTPS → HTTP на том же хосте.                             | 2.34.2     |
| requests:2.19.1 | CVE-2023-32681 |  6.1 | Proxy-Authorization может уйти конечному серверу при перенаправлении.                            | 2.34.2     |
| requests:2.19.1 | CVE-2026-25645 |  5.5 | Предсказуемый временный путь в extract_zipped_paths; возможна локальная подмена файла.           | 2.34.2     |
| werkzeug:2.2.3  | CVE-2023-46136 |  7.5 | Обработка специально сформированного multipart может исчерпать CPU.                              | 3.1.9      |
| werkzeug:2.2.3  | CVE-2024-34069 |  7.5 | При дополнительных условиях атакующий может получить доступ к отладчику и выполнению кода.       | 3.1.9      |
| werkzeug:2.2.3  | CVE-2024-49767 |  7.5 | MultipartParser допускает чрезмерное потребление памяти.                                         | 3.1.9      |
| werkzeug:2.2.3  | CVE-2024-49766 |  5.3 | На Windows и Python < 3.11 safe_join ошибочно обрабатывает UNC-путь.                             | 3.1.9      |
| werkzeug:2.2.3  | CVE-2025-66221 |  5.3 | Windows device names в safe_join могут привести к зависанию чтения.                              | 3.1.9      |
| werkzeug:2.2.3  | CVE-2026-21860 |  5.3 | Обход фильтра device names на Windows через расширения и пробелы.                                | 3.1.9      |
| werkzeug:2.2.3  | CVE-2026-27199 |  5.3 | Обход фильтра Windows device names через несколько сегментов пути.                               | 3.1.9      |

Условия эксплуатации проверяются отдельно от наличия уязвимого компонента. CVE-2024-49766 неприменима к этому
Linux/Python 3.11 стенду; три другие Windows-находки safe_join также не означают подтвержденную эксплуатацию в Linux.
Подавления этих CVE не вводились - пакет обновлен.

CVE Flask требует подходящего кэширующего прокси и определенного обращения к сессии; такой сценарий здесь не
воспроизводился. Requests добавлен как учебная зависимость, уязвимые перенаправления и extract_zipped_paths в приложении
не вызываются. SCA сообщает о версиях компонентов, а не доказывает достижимость каждой CVE.

В итоговом сканировании прямые и закрепленные транзитивные Python-зависимости не имеют CVE, обнаруженных этой
конфигурацией Dependency-Check. Это результат по конкретному снимку NVD, а не гарантия отсутствия всех уязвимостей.

---

## Задание 13: Анализ Trivy и происхождения уязвимостей

Trivy 0.77.0 сканирует только уязвимости с фильтром HIGH,CRITICAL; `ignore-unfixed` не используется. Исходный
результат - **70 записей HIGH**, CRITICAL - **0**. Это **28 различных CVE**: одна CVE может затрагивать несколько
пакетов.

| Класс                 | Записей |
|-----------------------|--------:|
| OS-пакеты Debian 13.8 |      60 |
| Python-пакеты         |      10 |

Для определения слоев сопоставлены `Vulnerabilities[].Layer.DiffID`, `Metadata.DiffIDs` и непустые инструкции
`ImageConfig.history`:

| Слой DiffID, начало        | Происхождение          | Находок |
|----------------------------|------------------------|--------:|
| `sha256:54ae9782e24f4abb…` | Базовый образ          |      57 |
| `sha256:87580868fddd35ea…` | Базовый образ          |       2 |
| `sha256:091c101662453e73…` | Базовый образ          |       3 |
| `sha256:982f743bba14f642…` | pip install приложения |       8 |

**62 из 70 записей (88.6%) приходят из базового образа**, включая две Python-находки во встроенном setuptools/wheel. В
слое установки зависимостей приложения - 8 записей. Поэтому класс `lang-pkgs` сам по себе не означает слой приложения.

Для сокращения поверхности образ Debian slim заменен на закрепленный Python 3.11 Alpine. Обновлены Python-пакеты,
pip/setuptools удалены из итогового runtime. Промежуточный образ имел 4 HIGH-записи: CVE-2026-124747 для busybox,
busybox-binsh, ssl_client и CVE-2026-119586 для sqlite-libs.

Минимальный фикс BusyBox в Trivy - `1.38.0-r12`, но текущий APKINDEX уже содержит `1.38.0-r13`. Закреплены доступные
исправленные версии, а не исчезнувшая минимальная ревизия:

```json
{
  "index": "https://dl-cdn.alpinelinux.org/alpine/v3.25/main/x86_64/APKINDEX.tar.gz",
  "versions": {
    "busybox": "1.38.0-r13",
    "busybox-binsh": "1.38.0-r13",
    "sqlite-libs": "3.54.1-r1",
    "ssl_client": "1.38.0-r13"
  }
}
```

Итоговый результат Trivy по HIGH/CRITICAL: **0**. Пакеты не исключались из сканирования; снижение связано со сменой
базового образа, обновлением и удалением лишних runtime-компонентов. Средние и низкие уровни этим фильтром не
оценивались.

---

## Задание 14: Анализ DAST и сопоставление с lab08

В исходном CI-прогоне ZAP сохранил **9 типов alert и 29 экземпляров**: Medium - 2, Low - 4, Informational - 3; High - 0.
В скобках поля riskdesc находится Confidence, а не дополнительная оценка риска.

| Alert / ID                                                                       | Risk          | CWE       | URL / параметр                                                                                                                                                                                      |
|----------------------------------------------------------------------------------|---------------|-----------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Content Security Policy (CSP) Header Not Set / 10038                             | Medium        | 693       | `/` (-); `/echo?msg=Hello` (-); `/robots.txt` (-); `/search?username=admin` (-); `/sitemap.xml` (-)                                                                                                 |
| Missing Anti-clickjacking Header / 10020                                         | Medium        | 1021      | `/` (x-frame-options); `/echo?msg=Hello` (x-frame-options); `/login` (x-frame-options); `/profile` (x-frame-options); `/search?username=admin` (x-frame-options)                                    |
| Cookie No HttpOnly Flag / 10010                                                  | Low           | 1004      | `/` (session)                                                                                                                                                                                       |
| Cookie without SameSite Attribute / 10054                                        | Low           | 1275      | `/` (session)                                                                                                                                                                                       |
| Server Leaks Version Information via "Server" HTTP Response Header Field / 10036 | Low           | 497       | `/` (-); `/echo?msg=Hello` (-); `/robots.txt` (-); `/search?username=admin` (-); `/sitemap.xml` (-)                                                                                                 |
| X-Content-Type-Options Header Missing / 10021                                    | Low           | 693       | `/` (x-content-type-options); `/echo?msg=Hello` (x-content-type-options); `/login` (x-content-type-options); `/profile` (x-content-type-options); `/search?username=admin` (x-content-type-options) |
| Authentication Request Identified / 10111                                        | Informational | Не указан | `/login` (username)                                                                                                                                                                                 |
| Information Disclosure - Sensitive Information in URL / 10024                    | Informational | 598       | `/search?username=admin` (username)                                                                                                                                                                 |
| Session Management Response Identified / 10112                                   | Informational | Не указан | `/` (session)                                                                                                                                                                                       |

Как и в lab08, подтверждены отсутствие CSP, anti-clickjacking, nosniff, HttpOnly/SameSite и раскрытие версий. Это
создает условия для clickjacking, MIME sniffing, чтения cookie через JavaScript и упрощает разведку. Меры -
экранирование вывода, защитные заголовки, корректные сессии и обновление компонентов.

XSS, SQLi, SSTI, подделка роли и path traversal известны по исходникам и проверкам lab08, но baseline их не
эксплуатирует. Он не моделирует права пользователей и не выполняет active rules. PASS Directory Browsing также не
доказывает отсутствия открытого листинга. Нулевой High исходного прогона не означает безопасное приложение.

Information Disclosure - Sensitive Information in URL оценена как контекстное ложное срабатывание на публичном username.
Authentication Request Identified и Session Management Response Identified - достоверные информационные наблюдения, не
отдельные уязвимости.

После исправлений остаются три информационных типа; Medium/Low отсутствуют. Изменение числа экземпляров относительно
lab08 связано с обходом URL и ответами конкретного CI-прогона, поэтому сравниваются прежде всего уникальные типы.

---

## Задание 15: Исправления приложения, Dockerfile и Compose

В `760e44f` исправлены инъекции, авторизация, сессии и заголовки; последующие коммиты обновили оставшиеся системные
пакеты.

- `/echo`: фиксированный Jinja-шаблон и autoescape вместо включения ввода в шаблон.
- `/search` и `/login`: параметризованные SQLite-запросы вместо f-string.
- Пароли: хеширование и проверка через Werkzeug.
- Сессии: подписанный cookie с uid, роль читается из БД; клиентские user/role игнорируются.
- POST входа: обязательный CSRF-токен, старая сессия очищается при успехе.
- `/calculate`: разрешенные add/sub/mul вместо eval; expr и неверные значения дают HTTP 400.
- `/files/`: публичный доступ закрыт с HTTP 403; debug отключен.
- Добавлены CSP, DENY, nosniff, no-referrer, Permissions-Policy, COOP/CORP и no-store.

Итоговый Dockerfile:

```dockerfile
FROM python:3.11-alpine@sha256:66efe2080936ef8bc36355278e0df15159d1287a020af34176d0079e9b8d4586
WORKDIR /app
COPY requirements.txt .
RUN apk add --no-cache --upgrade busybox=1.38.0-r13 busybox-binsh=1.38.0-r13 ssl_client=1.38.0-r13 sqlite-libs=3.54.1-r1 && pip install --no-cache-dir -r requirements.txt && pip uninstall -y pip setuptools && adduser -D -u 10001 appuser
COPY --chown=appuser:appuser app.py wsgi.py ./
ENV APP_DB_PATH=/tmp/lab09.db
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1
USER appuser
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/', timeout=2)"
CMD ["gunicorn", "--bind", "0.0.0.0:8080", "--workers", "1", "--threads", "2", "--worker-tmp-dir", "/tmp", "--access-logfile", "-", "--error-logfile", "-", "wsgi:app"]
```

Итоговый Compose:

```yaml
services:
  app:
    build:
      context: ./app
    image: lab09-app:local
    ports:
      - "127.0.0.1:8080:8080"
    environment:
      APP_DB_PATH: /tmp/lab09.db
    read_only: true
    tmpfs:
      - /tmp:rw,noexec,nosuid,size=32m
    cap_drop:
      - ALL
    security_opt:
      - no-new-privileges:true
    restart: "no"
```

Gunicorn работает с одним worker: учебная SQLite-БД создается при импорте WSGI и пересоздается при старте. В production
такая инициализация данных не подходит. Учебные аккаунты `admin/admin123` и `user/user123` сохранены только для
локального стенда. Непривилегированный процесс пишет БД и рабочие файлы в ограниченный tmpfs. Остальная файловая система
контейнера доступна только для чтения.

Подписанная Flask-сессия не зашифрована; секреты в нее не помещаются. Ключ получается из APP_SECRET_KEY или генерируется
случайно при запуске, срок сессии - 30 минут. HTTP-стенд использует HttpOnly/SameSite=Lax; Secure/HSTS включаются через
APP_HTTPS=1 только при HTTPS. TLS в лабораторной не разворачивался.

Выполнены 13 проверок: 10 проверок поведения приложения, включая SQLi с валидным CSRF, поддельные cookies, роли,
XSS/SSTI, файлы и арифметику; 3 проверки безопасности и корректности агрегации. Сохраненный локальный вывод:

```text
test_absent_reports_are_missing (test_merge_reports.ReportTests.test_absent_reports_are_missing) ... ok
test_corrupt_json_is_not_a_clean_scan (test_merge_reports.ReportTests.test_corrupt_json_is_not_a_clean_scan) ... ok
test_scanner_text_is_escaped (test_merge_reports.ReportTests.test_scanner_text_is_escaped) ... ok
test_authentication_and_roles (test_security.SecurityTests.test_authentication_and_roles) ... ok
test_calculator_rejects_code (test_security.SecurityTests.test_calculator_rejects_code) ... ok
test_csrf_and_cookie_flags (test_security.SecurityTests.test_csrf_and_cookie_flags) ... ok
test_echo_is_data (test_security.SecurityTests.test_echo_is_data) ... ok
test_file_disclosure (test_security.SecurityTests.test_file_disclosure) ... ok
test_forged_cookies (test_security.SecurityTests.test_forged_cookies) ... ok
test_headers_on_errors (test_security.SecurityTests.test_headers_on_errors) ... ok
test_login_sqli_with_valid_csrf (test_security.SecurityTests.test_login_sqli_with_valid_csrf) ... ok
test_password_hashes (test_security.SecurityTests.test_password_hashes) ... ok
test_sqli_search (test_security.SecurityTests.test_sqli_search) ... ok

----------------------------------------------------------------------
Ran 13 tests in 0.860s

OK
```

Эти проверки повторяются в job SAST в отдельном Python 3.11 venv. Локально они выполнены на первой исправленной сборке
Debian; итоговая Alpine-сборка, запуск Gunicorn и DAST проверены на GitHub. Локальная загрузка Alpine зависла и была
остановлена, этот запуск не выдается за успешную локальную проверку итогового образа.

---

## Задание 16: Проверка реальной блокировки quality gates

Для проверки отказа создана отдельная ветка `quality-gates` от уязвимого состояния `ed90295`, коммит `375abc0`.
Исправленный `develop` не откатывался. В этой ветке Trivy по умолчанию возвращает 1 при HIGH/CRITICAL, а ZAP имеет
fail_action: true:

```yaml
# Без isolate_dast применяется строгий порог Trivy.
exit-code: ${{ inputs.isolate_dast && '0' || '1' }}

# ZAP
fail_action: true
```

**Порог Trivy, запуск 50237508307:** шаг Trivy завершился с кодом 1; job сборки failed, DAST skipped. Сводный отчет
собран, отсутствие DAST явно обозначено MISSING.

```text
exit-code: 1
Process completed with exit code 1.
```

```json
{
  "run": 50237508307,
  "commit": "375abc0",
  "conclusion": "failure",
  "jobs": {
    "SAST - Semgrep + Checkov": "success",
    "SCA - Dependency-Check": "success",
    "Build + Trivy Image Scan": "failure",
    "Unified Report": "success",
    "DAST - OWASP ZAP": "skipped"
  }
}
```

**Порог ZAP, запуск 50237551828:** выполнен workflow_dispatch с isolate_dast=true. Trivy остался в аудите для
изолированной проверки следующего порога; ZAP действительно просканировал уязвимый сервис и завершился кодом 1.

```text
FAIL-NEW: 3  FAIL-INPROG: 0  WARN-NEW: 3  WARN-INPROG: 0  INFO: 0  IGNORE: 3  PASS: 53
The process '/usr/bin/docker' failed with exit code 1
```

```json
{
  "run": 50237551828,
  "commit": "375abc0",
  "conclusion": "failure",
  "jobs": {
    "SCA - Dependency-Check": "success",
    "SAST - Semgrep + Checkov": "success",
    "Build + Trivy Image Scan": "success",
    "DAST - OWASP ZAP": "failure",
    "Unified Report": "success"
  }
}
```

Оба отказа вызваны находками сканеров; это не ошибки установки или недоступный порт. FAIL-правила ZAP здесь являются
политикой конфигурации и не означают встроенный риск High. Отчеты доступны и при failed job.

Quality gate останавливает зависимые jobs и делает check красным. Запрет слияния требует отдельного правила защиты ветки
с обязательным check; branch protection в этой лабораторной не настраивался.

---

## Задание 17: Финальный прогон в режиме аудита и единый отчет

В `develop` используются `exit-code: '0'` для Trivy и `fail_action: false` для ZAP. Строгие пороги сохранены отдельно в
учебной ветке. Финальный полный workflow на исправленном коде завершился успешно:

```json
{
  "run": 50238484910,
  "commit": "16dba59",
  "conclusion": "success",
  "jobs": {
    "SAST - Semgrep + Checkov": "success",
    "SCA - Dependency-Check": "success",
    "Build + Trivy Image Scan": "success",
    "DAST - OWASP ZAP": "success",
    "Unified Report": "success"
  }
}
```

Сравнение реальных отчетов:

| Показатель               | До | Промежуточный | После |
|--------------------------|---:|--------------:|------:|
| Semgrep                  |  3 |             0 |     0 |
| Checkov failed           |  2 |             0 |     0 |
| CVE Dependency-Check     | 11 |             0 |     0 |
| Trivy HIGH/CRITICAL      | 70 |             4 |     0 |
| ZAP High (типы)          |  0 |             0 |     0 |
| ZAP Medium (типы)        |  2 |             0 |     0 |
| ZAP Low (типы)           |  4 |             0 |     0 |
| ZAP Informational (типы) |  3 |             2 |     3 |

Числа считают разные сущности: срабатывания Semgrep, провалы политик Checkov, записи CVE Dependency-Check, пары
пакет/CVE Trivy и уникальные типы ZAP. Складывать их как уникальные уязвимости нельзя.

Артефакт unified-report скачан, HTML и JSON прочитаны. Все пять источников присутствуют:

```json
[
  {
    "source": "Semgrep",
    "status": "PRESENT",
    "count": 0
  },
  {
    "source": "Checkov",
    "status": "PRESENT",
    "count": 0
  },
  {
    "source": "Dependency-Check",
    "status": "PRESENT",
    "count": 0
  },
  {
    "source": "Trivy",
    "status": "PRESENT",
    "count": 0
  },
  {
    "source": "ZAP",
    "status": "PRESENT",
    "count": 3
  }
]
```

```bash
gh run download 50238484910 --repo Valentin-Igrevsky/bashlab09 --name unified-report --dir evidence/after/unified
python3 pipeline/merge_reports.py --input evidence/after --output /tmp/lab09-unified-check.html
```

Три оставшихся alert ZAP информационные и сохранены в JSON даже при IGNORE в политике. Итоговая нулевая выборка Trivy
относится к HIGH/CRITICAL; это не оценка всех уровней риска. Локальный стенд остановлен, контейнер/сеть лабораторной
удалены; глобальная очистка Docker не выполнялась.

---

# Сводная таблица файлов

| До исправлений / общий файл                                                                                      | После исправлений                                                                                  | Содержимое                    |
|------------------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------|-------------------------------|
| [evidence/before/dast/zap-report.html](evidence/before/dast/zap-report.html)                                     | [evidence/after/dast/zap-report.html](evidence/after/dast/zap-report.html)                         | ZAP HTML                      |
| [evidence/before/dast/zap-report.json](evidence/before/dast/zap-report.json)                                     | [evidence/after/dast/zap-report.json](evidence/after/dast/zap-report.json)                         | ZAP JSON                      |
| [evidence/before/run.json](evidence/before/run.json)                                                             | [evidence/after/run.json](evidence/after/run.json)                                                 | Данные запуска                |
| [evidence/before/sast/checkov-report.json](evidence/before/sast/checkov-report.json)                             | [evidence/after/sast/checkov-report.json](evidence/after/sast/checkov-report.json)                 | Checkov JSON                  |
| [evidence/before/sast/semgrep-report.json](evidence/before/sast/semgrep-report.json)                             | [evidence/after/sast/semgrep-report.json](evidence/after/sast/semgrep-report.json)                 | Semgrep JSON                  |
| [evidence/before/sca/dependency-check-report.html](evidence/before/sca/dependency-check-report.html)             | [evidence/after/sca/dependency-check-report.html](evidence/after/sca/dependency-check-report.html) | SCA HTML                      |
| [evidence/before/sca/dependency-check-report.json](evidence/before/sca/dependency-check-report.json)             | [evidence/after/sca/dependency-check-report.json](evidence/after/sca/dependency-check-report.json) | SCA JSON                      |
| [evidence/before/sca/exit-code.txt](evidence/before/sca/exit-code.txt)                                           | [evidence/after/sca/exit-code.txt](evidence/after/sca/exit-code.txt)                               | Код возврата                  |
| [evidence/before/sca/scan.log](evidence/before/sca/scan.log)                                                     | [evidence/after/sca/scan.log](evidence/after/sca/scan.log)                                         | Журнал сканера                |
| [evidence/before/trivy/trivy-report.json](evidence/before/trivy/trivy-report.json)                               | [evidence/after/trivy/trivy-report.json](evidence/after/trivy/trivy-report.json)                   | Trivy JSON                    |
| [evidence/before/unified/unified-report.html](evidence/before/unified/unified-report.html)                       | [evidence/after/unified/unified-report.html](evidence/after/unified/unified-report.html)           | Сводный HTML                  |
| [evidence/before/unified/unified-report.json](evidence/before/unified/unified-report.json)                       | [evidence/after/unified/unified-report.json](evidence/after/unified/unified-report.json)           | Сводный JSON                  |
| [evidence/alpine-patches.json](evidence/alpine-patches.json)                                                     | -                                                                                                  | Версии APK                    |
| [evidence/diagnostics/apk-pins-failed.log](evidence/diagnostics/apk-pins-failed.log)                             | -                                                                                                  | Ошибка APK                    |
| [evidence/diagnostics/apk-pins-run.json](evidence/diagnostics/apk-pins-run.json)                                 | -                                                                                                  | Диагностика APK               |
| [evidence/diagnostics/cli-launcher-failed.log](evidence/diagnostics/cli-launcher-failed.log)                     | -                                                                                                  | Ошибка CLI                    |
| [evidence/diagnostics/cli-launcher-run.json](evidence/diagnostics/cli-launcher-run.json)                         | -                                                                                                  | Диагностика CLI               |
| [evidence/gates/trivy-failed.log](evidence/gates/trivy-failed.log)                                               | -                                                                                                  | Отказ Trivy                   |
| [evidence/gates/trivy-run.json](evidence/gates/trivy-run.json)                                                   | -                                                                                                  | Trivy gate                    |
| [evidence/gates/trivy-unified/unified-report.html](evidence/gates/trivy-unified/unified-report.html)             | -                                                                                                  | Сводный HTML                  |
| [evidence/gates/trivy-unified/unified-report.json](evidence/gates/trivy-unified/unified-report.json)             | -                                                                                                  | Сводный JSON                  |
| [evidence/gates/zap-failed.log](evidence/gates/zap-failed.log)                                                   | -                                                                                                  | Отказ ZAP                     |
| [evidence/gates/zap-run.json](evidence/gates/zap-run.json)                                                       | -                                                                                                  | ZAP gate                      |
| [evidence/gates/zap-unified/unified-report.html](evidence/gates/zap-unified/unified-report.html)                 | -                                                                                                  | Сводный HTML                  |
| [evidence/gates/zap-unified/unified-report.json](evidence/gates/zap-unified/unified-report.json)                 | -                                                                                                  | Сводный JSON                  |
| [evidence/gist.json](evidence/gist.json)                                                                         | -                                                                                                  | Публикация Gist               |
| [evidence/image-layers.json](evidence/image-layers.json)                                                         | -                                                                                                  | Слои образа                   |
| [evidence/intermediate/dast/zap-report.html](evidence/intermediate/dast/zap-report.html)                         | -                                                                                                  | Промежуточный: ZAP HTML       |
| [evidence/intermediate/dast/zap-report.json](evidence/intermediate/dast/zap-report.json)                         | -                                                                                                  | Промежуточный: ZAP JSON       |
| [evidence/intermediate/run.json](evidence/intermediate/run.json)                                                 | -                                                                                                  | Промежуточный: Данные запуска |
| [evidence/intermediate/sast/checkov-report.json](evidence/intermediate/sast/checkov-report.json)                 | -                                                                                                  | Промежуточный: Checkov JSON   |
| [evidence/intermediate/sast/semgrep-report.json](evidence/intermediate/sast/semgrep-report.json)                 | -                                                                                                  | Промежуточный: Semgrep JSON   |
| [evidence/intermediate/sca/dependency-check-report.html](evidence/intermediate/sca/dependency-check-report.html) | -                                                                                                  | Промежуточный: SCA HTML       |
| [evidence/intermediate/sca/dependency-check-report.json](evidence/intermediate/sca/dependency-check-report.json) | -                                                                                                  | Промежуточный: SCA JSON       |
| [evidence/intermediate/sca/exit-code.txt](evidence/intermediate/sca/exit-code.txt)                               | -                                                                                                  | Промежуточный: Код возврата   |
| [evidence/intermediate/sca/scan.log](evidence/intermediate/sca/scan.log)                                         | -                                                                                                  | Промежуточный: Журнал сканера |
| [evidence/intermediate/trivy/trivy-report.json](evidence/intermediate/trivy/trivy-report.json)                   | -                                                                                                  | Промежуточный: Trivy JSON     |
| [evidence/intermediate/unified/unified-report.html](evidence/intermediate/unified/unified-report.html)           | -                                                                                                  | Промежуточный: Сводный HTML   |
| [evidence/intermediate/unified/unified-report.json](evidence/intermediate/unified/unified-report.json)           | -                                                                                                  | Промежуточный: Сводный JSON   |
| [evidence/local/cleanup.txt](evidence/local/cleanup.txt)                                                         | -                                                                                                  | Локально: Очистка             |
| [evidence/local/dast-after/exit-code.txt](evidence/local/dast-after/exit-code.txt)                               | -                                                                                                  | Локально: Код возврата        |
| [evidence/local/dast-after/scan.log](evidence/local/dast-after/scan.log)                                         | -                                                                                                  | Локально: Журнал сканера      |
| [evidence/local/dast-after/zap-report.html](evidence/local/dast-after/zap-report.html)                           | -                                                                                                  | Локально: ZAP HTML            |
| [evidence/local/dast-after/zap-report.json](evidence/local/dast-after/zap-report.json)                           | -                                                                                                  | Локально: ZAP JSON            |
| [evidence/local/dast-after/zap-report.xml](evidence/local/dast-after/zap-report.xml)                             | -                                                                                                  | Локально: ZAP XML             |
| [evidence/local/dast-before/exit-code.txt](evidence/local/dast-before/exit-code.txt)                             | -                                                                                                  | Локально: Код возврата        |
| [evidence/local/dast-before/scan.log](evidence/local/dast-before/scan.log)                                       | -                                                                                                  | Локально: Журнал сканера      |
| [evidence/local/dast-before/zap-report.html](evidence/local/dast-before/zap-report.html)                         | -                                                                                                  | Локально: ZAP HTML            |
| [evidence/local/dast-before/zap-report.json](evidence/local/dast-before/zap-report.json)                         | -                                                                                                  | Локально: ZAP JSON            |
| [evidence/local/dast-before/zap-report.xml](evidence/local/dast-before/zap-report.xml)                           | -                                                                                                  | Локально: ZAP XML             |
| [evidence/local/index-after.http](evidence/local/index-after.http)                                               | -                                                                                                  | Локально: HTTP после          |
| [evidence/local/index-before.http](evidence/local/index-before.http)                                             | -                                                                                                  | Локально: HTTP до             |
| [evidence/local/sca-after/dependency-check-report.html](evidence/local/sca-after/dependency-check-report.html)   | -                                                                                                  | Локально: SCA HTML            |
| [evidence/local/sca-after/dependency-check-report.json](evidence/local/sca-after/dependency-check-report.json)   | -                                                                                                  | Локально: SCA JSON            |
| [evidence/local/sca-after/exit-code.txt](evidence/local/sca-after/exit-code.txt)                                 | -                                                                                                  | Локально: Код возврата        |
| [evidence/local/sca-after/scan.log](evidence/local/sca-after/scan.log)                                           | -                                                                                                  | Локально: Журнал сканера      |
| [evidence/local/sca-before/dependency-check-report.html](evidence/local/sca-before/dependency-check-report.html) | -                                                                                                  | Локально: SCA HTML            |
| [evidence/local/sca-before/dependency-check-report.json](evidence/local/sca-before/dependency-check-report.json) | -                                                                                                  | Локально: SCA JSON            |
| [evidence/local/sca-before/exit-code.txt](evidence/local/sca-before/exit-code.txt)                               | -                                                                                                  | Локально: Код возврата        |
| [evidence/local/sca-before/scan.log](evidence/local/sca-before/scan.log)                                         | -                                                                                                  | Локально: Журнал сканера      |
| [evidence/local/tests-after.txt](evidence/local/tests-after.txt)                                                 | -                                                                                                  | Локально: 13 тестов           |
| [evidence/nvd-seed.json](evidence/nvd-seed.json)                                                                 | -                                                                                                  | Снимок NVD                    |
| [evidence/summary.json](evidence/summary.json)                                                                   | -                                                                                                  | Счетчики                      |
| [.github/workflows/devsecops.yml](.github/workflows/devsecops.yml)                                               | -                                                                                                  | Workflow                      |
| [app/app.py](app/app.py)                                                                                         | -                                                                                                  | Приложение                    |
| [app/Dockerfile](app/Dockerfile)                                                                                 | -                                                                                                  | Dockerfile                    |
| [app/requirements.txt](app/requirements.txt)                                                                     | -                                                                                                  | Python-зависимости            |
| [app/wsgi.py](app/wsgi.py)                                                                                       | -                                                                                                  | WSGI                          |
| [docker-compose.yml](docker-compose.yml)                                                                         | -                                                                                                  | Compose                       |
| [pipeline/sast/semgrep-rules.yml](pipeline/sast/semgrep-rules.yml)                                               | -                                                                                                  | Правила Semgrep               |
| [pipeline/sast/checkov-config.yaml](pipeline/sast/checkov-config.yaml)                                           | -                                                                                                  | Checkov                       |
| [pipeline/sca/dependency-check.sh](pipeline/sca/dependency-check.sh)                                             | -                                                                                                  | SCA CLI                       |
| [pipeline/sca/hints.xml](pipeline/sca/hints.xml)                                                                 | -                                                                                                  | CPE hints                     |
| [pipeline/dast/zap_scan.sh](pipeline/dast/zap_scan.sh)                                                           | -                                                                                                  | ZAP CLI                       |
| [pipeline/dast/zap-baseline.conf](pipeline/dast/zap-baseline.conf)                                               | -                                                                                                  | Пороги ZAP                    |
| [pipeline/merge_reports.py](pipeline/merge_reports.py)                                                           | -                                                                                                  | Агрегация                     |
| [tests/test_security.py](tests/test_security.py)                                                                 | -                                                                                                  | Проверки приложения           |
| [tests/test_merge_reports.py](tests/test_merge_reports.py)                                                       | -                                                                                                  | Проверки HTML                 |
| [ASSIGNMENT.md](ASSIGNMENT.md)                                                                                   | -                                                                                                  | Задание                       |
| [Run 50236856075](https://github.com/Valentin-Igrevsky/bashlab09/actions/runs/50236856075)                       | -                                                                                                  | Исходный workflow             |
| [Run 50237626523](https://github.com/Valentin-Igrevsky/bashlab09/actions/runs/50237626523)                       | -                                                                                                  | Промежуточный workflow        |
| [Run 50238484910](https://github.com/Valentin-Igrevsky/bashlab09/actions/runs/50238484910)                       | -                                                                                                  | Итоговый workflow             |
| [Run 50237508307](https://github.com/Valentin-Igrevsky/bashlab09/actions/runs/50237508307)                       | -                                                                                                  | Trivy gate                    |
| [Run 50237551828](https://github.com/Valentin-Igrevsky/bashlab09/actions/runs/50237551828)                       | -                                                                                                  | ZAP gate                      |
| [Снимок NVD](https://github.com/Valentin-Igrevsky/bashlab09/releases/tag/nvd-seed-20261217)                      | -                                                                                                  | Архив базы                    |
| [Dependency-Check hints](https://dependency-check.github.io/DependencyCheck/general/hints.html)                  | -                                                                                                  | CPE-сопоставления             |
| [Pip analyzer](https://dependency-check.github.io/DependencyCheck/analyzers/pip.html)                            | -                                                                                                  | Покрытие SCA                  |
| [Trivy vulnerability scan](https://www.trivy.dev/docs/dev/guide/scanner/vulnerability/)                          | -                                                                                                  | Покрытие Trivy                |
| [APKINDEX](https://dl-cdn.alpinelinux.org/alpine/v3.25/main/x86_64/APKINDEX.tar.gz)                              | -                                                                                                  | Версии Alpine                 |
| [GitHub Gist](https://gist.github.com/Valentin-Igrevsky/4192a5fceecb1947b62c69d4964498e2)                        | -                                                                                                  | Опубликованный отчет          |
