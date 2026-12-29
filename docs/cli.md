# Консоль Инжектора 1С (`injector1c`)

Команда `injector1c` выполняет один вызов и завершается. Её можно запускать из терминала, скрипта или ИИ-агента с доступом к командной строке. Локальная служба MCP и открытый входящий порт для CLI не требуются — нужен только доступ к web-публикации HTTP-сервиса Инжектора 1С.

## Установка и первый вызов

Подготовьте Python 3.11+ и `.env` по [инструкции установки](installation.md). При обновлении существующей установки повторите `pip install -e .`, чтобы в виртуальном окружении появилась команда `injector1c`:

```powershell
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\injector1c.exe --help
.\.venv\Scripts\injector1c.exe --version
.\.venv\Scripts\injector1c.exe health --json
.\.venv\Scripts\injector1c.exe readiness --json
```

По умолчанию CLI читает настройки из `.env` в корне репозитория. Чтобы указать другой файл настроек, передайте `--env-file`:

```powershell
.\.venv\Scripts\injector1c.exe readiness --env-file 'C:\Injector\.env' --json
```

Переменные окружения `INJECTOR1C_*` имеют приоритет над файлом `.env`. Если указанный через `--env-file` файл не существует, команда завершится с кодом `2` без скрытого отката к стандартному `.env`.

## Правила сборки проектов и JSON-схемы

Агент или разработчик может получить справочник правил и схему аргументов любой команды без обращения к 1С:

```powershell
.\.venv\Scripts\injector1c.exe --guide
.\.venv\Scripts\injector1c.exe create_project --schema
.\.venv\Scripts\injector1c.exe update_project --schema --json
```

## Передача параметров

Флаги команд формируются в `kebab-case` (`--project-name`, `--connection-name`, `--read-limit`, `--task-id`), а JSON-аргументы и `--schema` используют исходные `camelCase`-ключи контракта:

```powershell
.\.venv\Scripts\injector1c.exe list_metadata --query 'Контрагенты' --kind Catalog --limit 10 --json
.\.venv\Scripts\injector1c.exe describe_object --full-name 'Справочник.Контрагенты' --json
.\.venv\Scripts\injector1c.exe verify_project --project-name 'Контрагенты' --json
.\.venv\Scripts\injector1c.exe preview_project_import --project-name 'Контрагенты' --read-limit 25 --json
```

Для сложных определений (`create_project`, `create_report_project`, `update_project`, `save_import_queue`) удобно передавать JSON-объект аргументов через `--input ФАЙЛ` или `--input -` (`stdin`, UTF-8 с поддержкой BOM):

```json
{
  "definition": {
    "name": "Ночная",
    "projects": ["Контрагенты"],
    "stopOnError": true
  }
}
```

```powershell
.\.venv\Scripts\injector1c.exe save_import_queue --input queue.json --json
Get-Content -Raw -Encoding UTF8 queue.json | .\.venv\Scripts\injector1c.exe save_import_queue --input - --json
```

Неизвестные поля, повторяющиеся флаги, дубликаты ключей в JSON и одновременная передача одного параметра через `--input` и флаг отклоняются до обращения к 1С.

## Запуск и контроль импорта

Перед запуском выполните `verify_project` и `preview_project_import` и получите явное подтверждение пользователя. Короткий псевдоним `--exec` в первой позиции эквивалентен `start_project_import`:

```powershell
$reply = .\.venv\Scripts\injector1c.exe --exec --project-name 'Контрагенты' --json
if ($LASTEXITCODE -eq 0) {
    $taskId = ($reply | ConvertFrom-Json).taskId
    .\.venv\Scripts\injector1c.exe get_project_import_status --project-name 'Контрагенты' --task-id $taskId --json
}
```

## Коды возврата и ошибки

- `0` — команда выполнена, результат в `stdout` (JSON, компактный при `--json`).
- `1` — ошибка выполнения или HTTP API 1С (`stderr` содержит `{"error": "..."}`, `stdout` пуст).
- `2` — ошибка аргументов командной строки, JSON или `--env-file` (`stderr` содержит `{"error": "..."}`, входные значения не выводятся).

## Архитектура двух режимов

```text
ИИ-клиент -> MCP (stdio или Streamable HTTP) --+
                                               +-> общий реестр команд -> InjectorService -> HTTP API 1С
Терминал  -> injector1c (одна команда) --------+
```

При регистрации инструментов в `interface/tools.py` общий реестр сохраняет синхронный обработчик, закрытую Pydantic-модель аргументов (`extra="forbid"`) и признак записи. CLI использует те же обработчики и модели напрямую в своём процессе.
