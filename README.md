# Лабораторная №9 — DevSecOps CI/CD на GitHub Actions

[Итоговый отчет](report-lab09.md) · [Gist](https://gist.github.com/Valentin-Igrevsky/4192a5fceecb1947b62c69d4964498e2)

Отдельный учебный репозиторий: `Valentin-Igrevsky/bashlab09`. Основная ветка — `develop`.

Начальное приложение восстановлено из уязвимого состояния lab08 (`18c0af0`), а не из уже исправленной версии. Для проверки собственных правил Semgrep добавлены учебный SECRET_KEY и `/calculate` с eval; requests 2.19.1 добавлен как устаревшая учебная зависимость. В исходниках нет реальных учетных данных. После исправлений используются подписанные сессии, CSRF, безопасные SQL/Jinja, разрешенные арифметические операции и Gunicorn под непривилегированным пользователем; зависимости обновлены и закреплены полностью.

## Конвейер

Пять jobs: `sast` (Semgrep, Checkov), `sca` (Dependency-Check), `build-and-scan` (Docker, Trivy), `dast` (ZAP), `report` (общий HTML/JSON). Отчеты загружаются и при отказе проверки; пропущенный сканер явно помечается MISSING. Действия закреплены по SHA, токен имеет только `contents: read`, создание issues выключено.

Автоматический запуск: push в `develop`/`main`/`quality-gates`, PR в `main`; доступен `workflow_dispatch`. Изменения только отчета, README и сохраненных результатов не запускают сканеры заново.

## Локальный запуск

```bash
docker compose up -d --build
curl -i http://127.0.0.1:8080/
semgrep --config pipeline/sast/semgrep-rules.yml --json --output pipeline/sast/semgrep-report.json app/
checkov --config-file pipeline/sast/checkov-config.yaml > pipeline/sast/checkov-report.json
pipeline/sca/dependency-check.sh
pipeline/dast/zap_scan.sh
docker compose down
```

Semgrep 1.172.0 и Checkov 3.3.18 устанавливаются в Python 3.11. Для Dependency-Check требуется Java 21; локальный CLI — 11.1.1. ZAP закреплен по digest. В baseline нет активных атак; FAIL/WARN в конфигурации являются политикой, а не изменением встроенной оценки риска. Информационные правила IGNORE остаются видимы в JSON ZAP.

## База SCA

Без NVD API key CI использует собственный снимок из lab07: база NVD обновлена 17.12.2026, Dependency-Check 11.1.1. Архив опубликован в релизе `nvd-seed-20261217`, SHA256 и время источника — в `evidence/nvd-seed.json`. CI проверяет SHA256 и сохраняет базу через actions/cache. CLI и база закреплены вместе, чтобы не смешивать несовместимые схемы H2. Sonatype OSS Index, RetireJS и KEV выключены; NVD и экспериментальный pip analyzer включены. Hints сопоставляют имена Python-пакетов с вендорами CPE и не подавляют CVE.

Восстановление для локального запуска:

```bash
mkdir -p .cache/dependency-check
gh release download nvd-seed-20261217 --repo Valentin-Igrevsky/bashlab09 --pattern nvd-seed-11.1.1.tgz --dir /tmp
tar -xzf /tmp/nvd-seed-11.1.1.tgz -C .cache/dependency-check
```

`DC_UPDATE=1 NVD_API_KEY=... pipeline/sca/dependency-check.sh` позволяет обновить локальную базу; секрет следует передавать через защищенное окружение, не сохранять в исходниках. Снимок нужен для воспроизводимости лабораторной и не заменяет регулярное обновление в рабочем CI.

## Сводный отчет

```bash
gh run download RUN_ID --repo Valentin-Igrevsky/bashlab09 --dir pipeline/artifacts
python3 pipeline/merge_reports.py
```

Получаются `pipeline/unified-report.html` и JSON. HTML автономный, значения сканеров экранируются. Уязвимости разных инструментов не складываются в число уникальных CVE.

Итоговый workflow `50238484910` завершился успешно: Semgrep 0, Checkov failed 0, Dependency-Check 0 CVE, Trivy HIGH/CRITICAL 0, ZAP 3 информационных типа. Пройдены 13 тестов. Блокировки Trivy и ZAP подтверждены отдельными прогонами ветки `quality-gates`.
