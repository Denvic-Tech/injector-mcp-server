# Примеры загрузки

Имена объектов и источников ниже условные. Сначала получите фактические имена через инструменты чтения.

## Загрузка контрагентов из SQL

Порядок вызовов:

1. `list_connections` → выбрать `ERP_SQL`.
2. `list_source_tables(connectionName="ERP_SQL")`.
3. `describe_source_fields(connectionName="ERP_SQL", base="sales", table="contractors", schemaName="dbo")`.
4. `describe_object(fullName="Справочник.Контрагенты")`.
5. Создать и проверить проект.
6. Выполнить `preview_project_import`, сообщить ключ поиска, количество найденных и создаваемых объектов и ошибки.
7. Запустить импорт только после явного подтверждения пользователя.

Аргумент `definition` для `create_project`:

```json
{
  "name": "Контрагенты из SQL",
  "targetObject": "Справочник.Контрагенты",
  "connectionName": "ERP_SQL",
  "base": "sales",
  "table": "contractors",
  "schemaName": "dbo",
  "keyColumns": ["external_id"],
  "readMark": "",
  "processedMark": "processed_at",
  "readMode": "timestamp",
  "timestampField": "modified_at",
  "segmentColumns": ["region"],
  "filters": [
    {"column": "external_id", "operator": "isNotNull"},
    {"column": "modified_at", "operator": "gte", "value": "2026-01-01"}
  ],
  "excelHeaderRow": null,
  "kafkaConsumerGroup": "",
  "busSubsystem": "",
  "tableParts": [],
  "fieldMappings": [
    {"target": "Код", "source": "external_id"},
    {"target": "Наименование", "source": "name"},
    {"target": "ИНН", "source": "tax_id"}
  ],
  "execution": {
    "createIfNotFound": true,
    "updateExisting": "emptyOnly",
    "multipleMatches": "first",
    "readLimit": 0,
    "logLevel": "normal",
    "historyRetentionDays": 10
  }
}
```

Вызовы после создания:

```text
verify_project(projectName="Контрагенты из SQL")
preview_project_import(projectName="Контрагенты из SQL", readLimit=100)
# Сообщить пользователю searchKey, existingObjects, newObjects, errors и warnings.
# readLimit=100 ограничил только предпросмотр; рабочий execution.readLimit остаётся 0.
# Следующий вызов выполняется только после его подтверждения:
start_project_import(projectName="Контрагенты из SQL")
get_project_import_status(projectName="Контрагенты из SQL", taskId="<taskId из ответа запуска>")
```

При необходимости: `cancel_project_import` с теми же `projectName` и `taskId`.

Чтобы добавить или изменить условия `WHERE` в уже существующем SQL-проекте без изменения режима чтения и сопоставлений, передайте в `update_project` только `reading.filters`:

```json
{
  "projectName": "Контрагенты из SQL",
  "reading": {
    "filters": [
      {"column": "ParametrSsylkaGuid", "operator": "isNotNull"},
      {"column": "Data", "operator": "gte", "value": "2026-01-01"}
    ]
  }
}
```

Для очистки пользовательских условий передайте `"filters": []`.

## Загрузка регистра из SQL с отметкой прочитанных строк

Для регистров при `readMode="readMark"` («Отмечаем в СУБД все прочитанные строки», в том числе
по умолчанию) в `keyColumns` указывается набор **всех измерений** регистра — ресурсы и реквизиты
в ключевые поля не включаются:

```json
{
  "name": "Цены номенклатуры из SQL",
  "targetObject": "РегистрСведений.ЦеныНоменклатуры",
  "connectionName": "ERP_SQL",
  "base": "sales",
  "table": "reg_prices",
  "schemaName": "dbo",
  "keyColumns": ["Period", "NomenklaturaGuid", "TipCenGuid"],
  "readMode": "readMark",
  "readMark": "ReadDate",
  "createReadMark": true,
  "processedMark": "",
  "timestampField": "",
  "segmentColumns": [],
  "excelHeaderRow": null,
  "kafkaConsumerGroup": "",
  "busSubsystem": "",
  "tableParts": [],
  "fieldMappings": [
    {"target": "Период", "source": "Period"},
    {"target": "Номенклатура", "source": "NomenklaturaGuid"},
    {"target": "ТипЦен", "source": "TipCenGuid"},
    {"target": "Цена", "source": "Cena"}
  ]
}
```

## Excel с табличной частью

Для Excel `base` и `table` заполняются именами листа/области по правилам выбранного подключения; `schemaName` можно оставить пустой. `excelHeaderRow` задаёт номер строки заголовков.

```json
{
  "name": "Заказы из Excel",
  "targetObject": "Документ.ЗаказПокупателя",
  "connectionName": "OrdersExcel",
  "base": "orders.xlsx",
  "table": "Orders",
  "schemaName": "",
  "keyColumns": ["order_id"],
  "readMark": "",
  "processedMark": "",
  "timestampField": "",
  "readMode": "full",
  "segmentColumns": [],
  "excelHeaderRow": 1,
  "kafkaConsumerGroup": "",
  "busSubsystem": "",
  "tableParts": [
    {
      "name": "Товары",
      "base": "orders.xlsx",
      "table": "Orders",
      "schemaName": "",
      "main": true,
      "joins": [],
      "mode": "replace",
      "keyColumns": []
    }
  ],
  "fieldMappings": [
    {"target": "Номер", "source": "order_id"},
    {"target": "Номенклатура", "source": "sku", "tabularSection": "Товары"},
    {"target": "Количество", "source": "quantity", "tabularSection": "Товары"}
  ]
}
```

`mode="replace"` заменяет строки табличной части. Режим `byKey` обновляет строки по `keyColumns`, которые обязательны в этом режиме. Для Excel табличная часть читается с того же листа, что и шапка: `base` и `table` должны совпадать, `main=true`, `joins=[]`. Перед записью убедитесь, что ключи однозначно идентифицируют данные.

## Kafka или шина данных

Для Kafka заполните `kafkaConsumerGroup`. `schemaName` верхнего уровня задаёт схему шапки, `tableParts[].schemaName` — независимую схему табличной части. Пустая схема заполняется как `<имя топика>-value`. При загрузке через подсистему шины укажите `busSubsystem`. Сопоставления и ключи строятся по фактическим полям, возвращённым `describe_source_fields`.

`list_metadata` поддерживает локальную фильтрацию результата: `query` ищет подстроку без учёта регистра, `kind` сравнивает вид объекта, `limit` ограничивает выдачу значением от 1 до 500. Фильтры не передаются в API `metadata/list`.

## Очередь загрузки

Сохраните очередь, указав существующие проекты в требуемом порядке. Повторный вызов с тем же `name` обновляет её состав.

```json
{
  "name": "Ежедневная загрузка",
  "projects": ["Контрагенты из SQL", "Заказы из Excel"],
  "stopOnError": true
}
```

Перед запуском очереди выполните `preview_project_import` для каждого проекта и получите подтверждение пользователя. Предпросмотр использует драйвер сохранённого проекта и одинаково применим к SQL, Excel, Kafka и другим подключениям Инжектора. В ответе `complete=false` означает, что проект с сегментацией проверен по правилам штатной проверки не для всех сегментов; такой результат не является полным прогнозом импорта.

Вызов `start_queue_import(queueName="Ежедневная загрузка")` запускает проекты последовательно. При `stopOnError=true` ошибка проекта останавливает следующие проекты; при `false` очередь продолжится. `get_queue_import_status` без `taskId` читает последний итог. Если возвращён непустой `taskId`, его можно использовать для статуса и отмены. В файловой базе запуск синхронный и сразу возвращает `succeeded` или `failed`; `taskId` тогда пустой.


## Создание отчёта

```json
{
  "name": "Контрагенты для проверки",
  "connectionName": "SQL",
  "query": "ВЫБРАТЬ T.id, T.name ИЗ &sales_contr КАК T ГДЕ T.ModifiedAt >= &DateFrom",
  "sources": [
    {
      "base": "sales",
      "table": "contractors",
      "schemaName": "dbo",
      "alias": "contr",
      "columns": ["id", "name", "ModifiedAt"]
    }
  ],
  "parameters": [
    {"name": "DateFrom", "type": "date", "value": "2026-01-01"}
  ]
}
```

Вызов `create_report_project` создаёт проект с лимитом 100 строк. Ответ содержит только
конфигурацию проекта и имена параметров-таблиц. Сформируйте отчёт затем в 1С вручную:
запуск и получение результата через MCP не поддерживаются.
