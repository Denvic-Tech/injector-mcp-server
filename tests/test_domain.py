import pytest
from pydantic import ValidationError

from injector1c.domain.models import (
    FieldMapping,
    ProjectDefinition,
    validate_definition,
    validate_project_update,
    validate_report_definition,
)
from injector1c.domain.validation import validate_body


def definition(**changes):
    value = {
        "name": "Загрузка контрагентов",
        "targetObject": "Справочник.Контрагенты",
        "connectionName": "SQL",
        "base": "sales",
        "table": "contractors",
        "schemaName": "dbo",
        "keyColumns": ["id"],
        "readMark": "read_at",
        "processedMark": "processed_at",
        "timestampField": "",
        "readMode": "readMark",
        "segmentColumns": ["region"],
        "excelHeaderRow": 1,
        "kafkaConsumerGroup": "",
        "busSubsystem": "",
        "tableParts": [{
            "name": "Контакты",
            "base": "sales",
            "table": "contacts",
            "schemaName": "dbo",
            "main": False,
            "joins": [{"mainColumn": "id", "partColumn": "contractor_id"}],
            "mode": "byKey",
            "keyColumns": ["id"],
        }],
        "fieldMappings": [{"target": "Наименование", "source": "name"}],
    }
    value.update(changes)
    return value


def test_complete_definition_is_normalized():
    result = validate_definition(definition())
    assert result["tableParts"][0]["mode"] == "byKey"
    assert result["tableParts"][0]["joins"][0]["partColumn"] == "contractor_id"
    assert result["fieldMappings"][0]["tabularSection"] == ""


def test_optional_excel_row_is_omitted():
    result = validate_definition(definition(excelHeaderRow=None))
    assert "excelHeaderRow" not in result


def test_read_mode_requires_its_source_column():
    with pytest.raises(ValidationError, match="readMark"):
        validate_definition(definition(readMode="readMark", readMark=""))
    with pytest.raises(ValidationError, match="timestampField"):
        validate_definition(definition(
            readMode="timestamp", readMark="", timestampField="",
        ))


def test_read_mode_cannot_be_inferred_from_columns():
    with pytest.raises(ValidationError, match="readMode"):
        validate_definition(definition(readMode=None))
    with pytest.raises(ValidationError, match="corresponding read mode"):
        validate_definition(definition(readMode="full"))


def test_timestamp_read_mode_excludes_read_mark():
    result = validate_definition(definition(
        readMode="timestamp", readMark="", timestampField="modified_at",
    ))
    assert result["readMode"] == "timestamp"
    with pytest.raises(ValidationError, match="mutually exclusive"):
        validate_definition(definition(readMode="timestamp", timestampField="modified_at"))


def test_read_mark_creation_is_explicit_and_restricted():
    assert validate_definition(definition())["createReadMark"] is False
    result = validate_definition(definition(readMark="ReadDate", createReadMark=True))
    assert result["readMode"] == "readMark"
    assert result["createReadMark"] is True
    for changes in (
        {"readMode": "full", "readMark": "", "createReadMark": True},
        {"readMark": "custom", "createReadMark": True},
    ):
        with pytest.raises(ValidationError, match="createReadMark|ReadDate"):
            validate_definition(definition(**changes))


def test_project_update_accepts_complete_reading_settings():
    result = validate_project_update({
        "projectName": "P",
        "fieldMappings": [{"target": "Наименование", "source": "name"}],
        "reading": {
            "readMode": "readMark",
            "readMark": "ReadDate",
            "processedMark": "",
            "timestampField": "",
            "createReadMark": True,
            "keyColumns": ["ParametrSsylkaGuid"],
        },
    })
    assert result["reading"]["readMode"] == "readMark"
    assert result["reading"]["createReadMark"] is True
    assert result["reading"]["keyColumns"] == ["ParametrSsylkaGuid"]
    for keys in ([], ["id", "ID"]):
        with pytest.raises(ValidationError):
            validate_project_update({
                "projectName": "P",
                "fieldMappings": [{"target": "Наименование", "source": "name"}],
                "reading": {
                    "readMode": "readMark", "readMark": "ReadDate", "keyColumns": keys,
                },
            })
    with pytest.raises(ValidationError, match="readMark"):
        validate_project_update({
            "projectName": "P",
            "fieldMappings": [{"target": "Наименование", "source": "name"}],
            "reading": {"readMode": "readMark", "readMark": ""},
        })


@pytest.mark.parametrize("mode", ["replace", "byKey"])
def test_supported_table_part_modes(mode):
    value = definition()
    value["tableParts"][0]["mode"] = mode
    value["tableParts"][0]["keyColumns"] = ["id"] if mode == "byKey" else []
    assert ProjectDefinition.model_validate(value).tableParts[0].mode == mode


def test_by_key_table_part_requires_key_columns():
    value = definition()
    value["tableParts"][0]["mode"] = "replace"
    with pytest.raises(ValidationError, match="keyColumns"):
        validate_definition(value)


@pytest.mark.parametrize("mode", ["append", "upsert", "merge", "delete", "", "APPEND"])
def test_unknown_table_part_mode_is_rejected(mode):
    value = definition()
    value["tableParts"][0]["mode"] = mode
    with pytest.raises(ValidationError):
        validate_definition(value)


def test_unknown_definition_field_is_rejected():
    with pytest.raises(ValidationError, match="extra_forbidden"):
        validate_definition(definition(url="https://not-allowed.example"))


def test_strings_are_trimmed_and_empty_names_rejected():
    value = definition(name="  Проект  ")
    assert validate_definition(value)["name"] == "Проект"
    with pytest.raises(ValidationError):
        validate_definition(definition(name="   "))


def test_key_columns_are_required_unique_and_bounded():
    with pytest.raises(ValidationError):
        validate_definition(definition(keyColumns=[]))
    with pytest.raises(ValidationError, match="unique"):
        validate_definition(definition(keyColumns=["ID", "id"]))
    with pytest.raises(ValidationError):
        validate_definition(definition(keyColumns=["x" * 201]))


def test_mapping_and_array_limits_are_enforced():
    with pytest.raises(ValidationError):
        validate_definition(definition(fieldMappings=[]))
    with pytest.raises(ValidationError):
        validate_definition(definition(segmentColumns=[f"c{i}" for i in range(101)]))


def test_excel_header_row_must_be_positive():
    with pytest.raises(ValidationError):
        validate_definition(definition(excelHeaderRow=0))


@pytest.mark.parametrize("route", [
    "service/readiness", "metadata/list", "connections/list", "projects/list",
])
def test_empty_routes_accept_only_empty_body(route):
    assert validate_body(route, {}) == {}
    with pytest.raises(ValidationError):
        validate_body(route, {"unexpected": True})


def test_mapping_modes_and_update_request():
    before_write = FieldMapping(
        target="ГоловнойКонтрагент", mode="expression", expression="Объект.Ссылка",
        evaluateBeforeWrite=True,
    )
    assert before_write.evaluateBeforeWrite
    result = validate_project_update({
        "projectName": "P", "fieldMappings": [before_write.model_dump()],
        "beforeWrite": "Объект.Комментарий = 'Импорт';",
    })
    assert result["fieldMappings"][0]["mode"] == "expression"
    for data in (
        {"target": "ИНН", "mode": "search"},
        {"target": "ИНН", "mode": "default", "expression": ""},
        {"target": "ИНН", "source": "x", "expression": "x"},
        {"target": "Значение", "mode": "default", "expression": "1", "typeColumn": "ZnachenieTip"},
        {
            "target": "Значение", "mode": "expression",
            "expression": "Результат = 1;", "typeColumn": "ZnachenieTip",
        },
        {
            "target": "Значение", "mode": "default",
            "expression": "1", "primitiveValueColumn": "Znachenie",
        },
        {
            "target": "Значение", "mode": "expression",
            "expression": "Результат = 1;", "primitiveValueColumn": "Znachenie",
        },
    ):
        with pytest.raises(ValidationError):
            FieldMapping.model_validate(data)


def test_mapping_type_column_for_composite_attributes():
    created = validate_definition(definition(fieldMappings=[
        {"target": "Наименование", "source": "name"},
        {
            "target": "Значение", "source": "ZnachenieGuid",
            "typeColumn": "ZnachenieTip", "primitiveValueColumn": "Znachenie",
            "tabularSection": "Реквизиты",
        },
    ]))
    assert "typeColumn" not in created["fieldMappings"][0]
    assert "primitiveValueColumn" not in created["fieldMappings"][0]
    assert created["fieldMappings"][1]["typeColumn"] == "ZnachenieTip"
    assert created["fieldMappings"][1]["primitiveValueColumn"] == "Znachenie"
    updated = validate_project_update({
        "projectName": "P",
        "fieldMappings": [
            {
                "target": "Регистратор", "source": "RegistratorGuid",
                "typeColumn": "RegistratorTip", "primitiveValueColumn": "Registrator",
            },
        ],
    })
    assert updated["fieldMappings"][0]["typeColumn"] == "RegistratorTip"
    assert updated["fieldMappings"][0]["primitiveValueColumn"] == "Registrator"


def test_execution_options_are_explicit_and_normalized():
    execution = {
        "createIfNotFound": False,
        "updateExisting": "emptyOnly",
        "multipleMatches": "all",
        "readLimit": 1000,
        "logLevel": "max",
        "historyRetentionDays": 30,
        "useTransactions": True,
        "dataExchangeMode": False,
        "loadViaXml": True,
    }
    assert validate_definition(definition(execution=execution))["execution"] == execution
    result = validate_project_update({"projectName": "P", "fieldMappings": [
        {"target": "Наименование", "source": "name"},
    ], "execution": execution})
    assert result["execution"]["multipleMatches"] == "all"


def test_update_only_load_via_xml_preserves_other_options():
    result = validate_project_update({
        "projectName": "P",
        "execution": {"loadViaXml": False},
    })
    assert result == {
        "projectName": "P",
        "execution": {"loadViaXml": False},
    }


def test_kafka_snapshot_and_on_not_found_options():
    execution = {
        "snapshotVersionField": "doc_version_ms",
        "snapshotVersionMode": "max",
        "clearTabularSectionsOnUpdate": "Товары, Оплата",
        "kafkaNoCommitOnError": True,
        "kafkaGroupByMessageKey": True,
        "kafkaMessageFilter": 'source_base = Srvr="BSO";Ref="BP_Test";',
    }
    dumped = validate_definition(definition(
        execution=execution,
        fieldMappings=[
            {"target": "Номенклатура", "source": "nomenclature_id", "onNotFound": "defaultIfNotFound"},
        ],
    ))
    for key, value in execution.items():
        assert dumped["execution"][key] == value
    assert dumped["fieldMappings"][0]["onNotFound"] == "defaultIfNotFound"

    patch = validate_project_update({
        "projectName": "P",
        "execution": {"kafkaNoCommitOnError": True, "snapshotVersionMode": "last"},
    })
    assert patch["execution"] == {"kafkaNoCommitOnError": True, "snapshotVersionMode": "last"}

    with pytest.raises(ValidationError):
        validate_definition(definition(execution={"snapshotVersionMode": "newest"}))
    with pytest.raises(ValidationError):
        validate_definition(definition(fieldMappings=[
            {"target": "Наименование", "mode": "default", "expression": "X", "onNotFound": "defaultIfNotFound"},
        ]))


def test_execution_defaults_and_invalid_values():
    execution = validate_definition(definition())["execution"]
    assert execution["multipleMatches"] == "first"
    assert execution["readLimit"] == 0
    assert execution["historyRetentionDays"] == 10
    assert "useTransactions" not in execution
    assert "dataExchangeMode" not in execution
    assert "loadViaXml" not in execution
    for changes in ({"updateExisting": "overwrite"}, {"multipleMatches": "ignore"},
                    {"multipleMatches": "error"}, {"logLevel": "debug"},
                    {"readLimit": -1}, {"historyRetentionDays": -1}):
        with pytest.raises(ValidationError):
            validate_definition(definition(execution=changes))


def test_import_preview_uses_project_name_for_any_connection():
    assert validate_body("projects/import/preview", {"projectName": "SQL project"}) == {
        "projectName": "SQL project", "readLimit": 0,
    }
    assert validate_body("projects/import/preview", {
        "projectName": "P", "readLimit": 100,
    })["readLimit"] == 100
    with pytest.raises(ValidationError):
        validate_body("projects/import/preview", {"projectName": "P", "readLimit": -1})
    with pytest.raises(ValidationError):
        validate_body("projects/import/preview", {"projectName": "P", "connectionType": "Excel"})


def test_read_mark_reset_request():
    request = {"connectionName": "ClickHouse", "base": "", "table": "catalog_partnery", "schemaName": ""}
    assert validate_body("connections/read-mark/reset", request) == request
    with pytest.raises(ValidationError):
        validate_body("connections/read-mark/reset", {**request, "column": "Other"})


def test_fixed_route_and_task_body_validation():
    assert validate_body("connections/fields", {
        "connectionName": "SQL", "base": "db", "table": "t",
    })["schemaName"] == ""
    with pytest.raises(ValidationError):
        validate_body("projects/import/cancel", {"projectName": "P"})
    assert validate_body("projects/import/status", {"projectName": "P"})["taskId"] == ""
    with pytest.raises(ValueError, match="Unsupported"): 
        validate_body("projects/delete", {})


def report_definition(**changes):
    value = {
        "name": "Отчёт по контрагентам",
        "connectionName": "SQL",
        "query": "ВЫБРАТЬ T.id, T.name ИЗ &sales_contr КАК T",
        "sources": [{
            "base": "sales",
            "table": "contractors",
            "schemaName": "dbo",
            "alias": "contr",
            "columns": ["id", "name"],
        }],
        "parameters": [
            {"name": "Name", "type": "string", "value": "ООО Ромашка"},
            {"name": "Limit", "type": "number", "value": 100},
            {"name": "Active", "type": "boolean", "value": True},
            {"name": "DateFrom", "type": "date", "value": "2026-01-01"},
            {"name": "ModifiedAt", "type": "datetime", "value": "2026-01-01T12:30:00"},
            {"name": "ExternalId", "type": "uuid", "value": "082fddf4-87fc-4b28-8e6b-29c0b74036d2"},
        ],
    }
    value.update(changes)
    return value


def test_report_definition_is_normalized():
    result = validate_report_definition(report_definition())
    assert result["sources"][0]["sql"] == ""
    assert result["sources"][0]["columns"] == ["id", "name"]
    assert result["parameters"][2]["value"] is True
    assert "readLimit" not in result


def test_report_definition_validates_routes_and_types():
    result = validate_body("projects/reports/create", {"definition": report_definition()})
    assert result["definition"]["name"] == "Отчёт по контрагентам"
    for changes in (
        {"readLimit": 100},
        {"query": ""},
        {"sources": []},
        {"sources": [{"base": "sales", "table": "contractors", "alias": "1bad"}]},
        {"sources": [
            {"base": "sales", "table": "contractors", "alias": "same"},
            {"base": "sales", "table": "customers", "alias": "SAME"},
        ]},
        {"parameters": [{"name": "DateFrom", "type": "date", "value": "01.01.2026"}]},
        {"parameters": [{"name": "Active", "type": "boolean", "value": "true"}]},
        {"parameters": [{"name": "Limit", "type": "number", "value": True}]},
        {"parameters": [{"name": "Same"}, {"name": "SAME"}]},
    ):
        with pytest.raises(ValidationError):
            validate_report_definition(report_definition(**changes))


def test_clickhouse_empty_base_is_supported():
    value = definition(base="")
    value["tableParts"][0]["base"] = ""
    result = validate_definition(value)
    assert result["base"] == ""
    assert result["tableParts"][0]["base"] == ""
    request = {"connectionName": "ClickHouse", "base": "", "table": "contractors", "schemaName": ""}
    assert validate_body("connections/fields", request) == request


def test_table_parts_main_defaults_to_first_separate_table():
    value = definition(
        tableParts=[
            {
                "name": "КонтактнаяИнформация",
                "base": "sales",
                "table": "contacts",
                "joins": [{"mainColumn": "id", "partColumn": "contractor_id"}],
            },
            {
                "name": "ДополнительныеРеквизиты",
                "base": "sales",
                "table": "extra_props",
                "joins": [{"mainColumn": "id", "partColumn": "contractor_id"}],
            },
        ]
    )
    result = validate_definition(value)
    assert [part["main"] for part in result["tableParts"]] == [True, False]


def test_table_parts_main_respects_explicit_flags_and_rejects_duplicates():
    explicit_second = definition(
        tableParts=[
            {
                "name": "КонтактнаяИнформация",
                "base": "sales",
                "table": "contacts",
                "joins": [{"mainColumn": "id", "partColumn": "contractor_id"}],
            },
            {
                "name": "ДополнительныеРеквизиты",
                "base": "sales",
                "table": "extra_props",
                "main": True,
                "joins": [{"mainColumn": "id", "partColumn": "contractor_id"}],
            },
        ]
    )
    assert [p["main"] for p in validate_definition(explicit_second)["tableParts"]] == [False, True]

    explicit_none_main = definition(
        tableParts=[
            {
                "name": "КонтактнаяИнформация",
                "base": "sales",
                "table": "contacts",
                "main": False,
                "joins": [{"mainColumn": "id", "partColumn": "contractor_id"}],
            },
            {
                "name": "ДополнительныеРеквизиты",
                "base": "sales",
                "table": "extra_props",
                "joins": [{"mainColumn": "id", "partColumn": "contractor_id"}],
            },
        ]
    )
    assert [p["main"] for p in validate_definition(explicit_none_main)["tableParts"]] == [False, False]

    same_and_separate = definition(
        tableParts=[
            {
                "name": "ШапочнаяТЧ",
                "base": "sales",
                "table": "contractors",
            },
            {
                "name": "Контакты",
                "base": "sales",
                "table": "contacts",
                "joins": [{"mainColumn": "id", "partColumn": "contractor_id"}],
            },
        ]
    )
    assert [p["main"] for p in validate_definition(same_and_separate)["tableParts"]] == [False, True]

    duplicate_main = definition(
        tableParts=[
            {
                "name": "КонтактнаяИнформация",
                "base": "sales",
                "table": "contacts",
                "main": True,
                "joins": [{"mainColumn": "id", "partColumn": "contractor_id"}],
            },
            {
                "name": "ДополнительныеРеквизиты",
                "base": "sales",
                "table": "extra_props",
                "main": True,
                "joins": [{"mainColumn": "id", "partColumn": "contractor_id"}],
            },
        ]
    )
    with pytest.raises(ValidationError, match="only one tabular section can be marked as main"):
        validate_definition(duplicate_main)


def test_source_filters_in_definition_and_partial_reading_update():
    created = validate_definition(definition(filters=[
        {"column": "  ParametrSsylkaGuid  ", "operator": "isNotNull"},
        {"column": "Data", "operator": "gte", "value": "2026-01-01"},
        {"column": "Proveden", "operator": "eq", "value": True},
        {"column": "Summa", "operator": "gt", "value": 0},
        {"column": "Region", "operator": "in", "values": ["MSK", "SPB"]},
        {"column": "Phone", "operator": "like", "value": " +7% ", "tabularSection": " Контакты "},
    ]))
    assert created["filters"] == [
        {"column": "ParametrSsylkaGuid", "operator": "isNotNull"},
        {"column": "Data", "operator": "gte", "value": "2026-01-01"},
        {"column": "Proveden", "operator": "eq", "value": True},
        {"column": "Summa", "operator": "gt", "value": 0},
        {"column": "Region", "operator": "in", "values": ["MSK", "SPB"]},
        {"column": "Phone", "operator": "like", "value": " +7% ", "tabularSection": "Контакты"},
    ]

    patch_only_filters = validate_project_update({
        "projectName": "P",
        "reading": {
            "filters": [
                {"column": "ParametrSsylkaGuid", "operator": "isNotNull", "tabularSection": "  "},
                {"column": "Data", "operator": "gte", "value": "2026.01.01"},
            ],
        },
    })
    assert patch_only_filters == {
        "projectName": "P",
        "reading": {
            "filters": [
                {"column": "ParametrSsylkaGuid", "operator": "isNotNull"},
                {"column": "Data", "operator": "gte", "value": "2026.01.01"},
            ],
        },
    }

    clear_filters = validate_project_update({
        "projectName": "P",
        "reading": {"filters": []},
    })
    assert clear_filters == {"projectName": "P", "reading": {"filters": []}}


def test_source_filters_reject_invalid_combinations():
    for bad_filter in (
        {"column": "", "operator": "isNotNull"},
        {"column": "id", "operator": "rawSql", "value": "1=1"},
        {"column": "id", "operator": "isNotNull", "value": "x"},
        {"column": "id", "operator": "isNull", "values": ["x"]},
        {"column": "id", "operator": "eq"},
        {"column": "id", "operator": "eq", "values": ["x"]},
        {"column": "id", "operator": "in", "value": "x"},
        {"column": "id", "operator": "in", "values": []},
        {"column": "id", "operator": "like", "value": 123},
        {"column": "id", "operator": "gt", "value": float("nan")},
        {"column": "id", "operator": "isNotNull", "extra": True},
    ):
        with pytest.raises(ValidationError):
            validate_definition(definition(filters=[bad_filter]))

    for bad_reading in (
        {},
        {"readMark": "ReadDate"},
        {"createReadMark": True, "filters": []},
        {"timestampField": "ts", "keyColumns": ["id"]},
    ):
        with pytest.raises(ValidationError):
            validate_project_update({"projectName": "P", "reading": bad_reading})
