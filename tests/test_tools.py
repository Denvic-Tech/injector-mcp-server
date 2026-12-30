import asyncio

import pytest
from mcp.server.fastmcp.exceptions import ToolError

from injector1c.application.use_cases import InjectorService
from injector1c.infrastructure.http_client import InjectorApiError
from injector1c.interface import tools


class RecordingGateway:
    def __init__(self):
        self.calls = []
        self.result = {"ok": True}

    def call(self, route, body):
        self.calls.append((route, body))
        if route == "metadata/list":
            return {"items": [
                {"fullName": "Справочник.Контрагенты", "kind": "Catalog"},
                {"fullName": "Документ.Заказ", "kind": "Document"},
                {"fullName": "Справочник.Номенклатура", "kind": "Catalog"},
            ]}
        return self.result


@pytest.fixture
def gateway(monkeypatch):
    gateway = RecordingGateway()
    monkeypatch.setattr(tools, "service", lambda: InjectorService(gateway))
    return gateway


def test_health_does_not_create_service(monkeypatch):
    monkeypatch.setattr(tools, "service", lambda: pytest.fail("1C must not be called"))
    assert tools.health()["status"] == "ok"


def test_readiness_uses_fixed_route(gateway):
    assert tools.readiness() == {"ok": True}
    assert gateway.calls == [("service/readiness", {})]


def test_metadata_query_kind_and_limit(gateway):
    result = tools.list_metadata(query="справочник", kind="catalog", limit=1)
    assert result["items"] == [{"fullName": "Справочник.Контрагенты", "kind": "Catalog"}]
    assert gateway.calls == [("metadata/list", {})]


def test_metadata_limit_is_validated_before_call(gateway):
    with pytest.raises(ToolError):
        tools.list_metadata(limit=501)
    assert gateway.calls == []


def test_source_discovery_arguments(gateway):
    tools.list_source_tables("SQL")
    tools.describe_source_fields("SQL", "db", "contractors")
    assert gateway.calls == [
        ("connections/tables", {"connectionName": "SQL"}),
        ("connections/fields", {
            "connectionName": "SQL", "base": "db", "table": "contractors", "schemaName": "",
        }),
    ]


def test_reset_read_mark_arguments(gateway):
    tools.reset_read_mark("ClickHouse", "", "catalog_partnery")
    assert gateway.calls == [("connections/read-mark/reset", {
        "connectionName": "ClickHouse", "base": "", "table": "catalog_partnery", "schemaName": "",
    })]


def test_project_lifecycle_arguments(gateway):
    tools.verify_project("P")
    tools.preview_project_import("P")
    tools.start_project_import("P")
    tools.get_project_import_status("P", "T")
    tools.cancel_project_import("P", "T")
    assert gateway.calls == [
        ("projects/verify", {"projectName": "P"}),
        ("projects/import/preview", {"projectName": "P", "readLimit": 0}),
        ("projects/import/start", {"projectName": "P"}),
        ("projects/import/status", {"projectName": "P", "taskId": "T"}),
        ("projects/import/cancel", {"projectName": "P", "taskId": "T"}),
    ]


def test_preview_limit_does_not_modify_project(gateway):
    tools.preview_project_import("P", 25)
    assert gateway.calls == [("projects/import/preview", {"projectName": "P", "readLimit": 25})]
    with pytest.raises(ToolError):
        tools.preview_project_import("P", -1)
    assert len(gateway.calls) == 1


def test_remaining_read_tools(gateway):
    tools.describe_object("Справочник.Контрагенты")
    tools.list_connections()
    tools.list_projects()
    assert [route for route, _ in gateway.calls] == [
        "metadata/describe", "connections/list", "projects/list",
    ]


def test_create_project_is_validated_by_http_boundary(gateway):
    definition = {"name": "incomplete"}
    assert tools.create_project(definition) == {"ok": True}
    assert tools.create_report_project(definition) == {"ok": True}
    assert gateway.calls == [
        ("projects/create", {"definition": definition}),
        ("projects/reports/create", {"definition": definition}),
    ]


def test_api_error_becomes_safe_tool_error(monkeypatch):
    class FailedService:
        def list_projects(self):
            raise InjectorApiError("safe message")

    monkeypatch.setattr(tools, "service", FailedService)
    with pytest.raises(ToolError, match="safe message"):
        tools.list_projects()


def test_tool_contract_and_annotations():
    registered = {tool.name: tool for tool in asyncio.run(tools.mcp.list_tools())}
    expected = {
        "health", "readiness", "list_metadata", "describe_object", "list_connections",
        "list_source_tables", "describe_source_fields", "list_projects", "verify_project",
        "preview_project_import", "create_project", "create_report_project", "update_project",
        "start_project_import", "get_project_import_status", "cancel_project_import", "list_queues",
        "describe_queue", "save_import_queue", "start_queue_import", "get_queue_import_status",
        "cancel_queue_import", "reset_read_mark",
    }
    assert set(registered) == expected
    writes = {
        "create_project", "create_report_project", "update_project", "start_project_import",
        "cancel_project_import", "save_import_queue", "start_queue_import", "cancel_queue_import", "reset_read_mark",
    }
    non_readonly = writes | {"preview_project_import"}
    for name, tool in registered.items():
        assert tool.annotations.readOnlyHint is (name not in non_readonly)
        assert tool.annotations.destructiveHint is (name in writes)


def test_http_transport_defaults():
    assert tools.mcp.settings.host == "127.0.0.1"
    assert tools.mcp.settings.port == 8002
    assert tools.mcp.settings.streamable_http_path == "/mcp"


def test_definition_tools_expose_typed_json_schemas():
    registered = {tool.name: tool for tool in asyncio.run(tools.mcp.list_tools())}
    for name in ("create_project", "create_report_project", "update_project", "save_import_queue"):
        schema = registered[name].inputSchema
        assert "$defs" in schema, f"{name} must expose Pydantic schema"
        assert "$ref" in schema["properties"]["definition"]
    assert "SourceFilter" in registered["create_project"].inputSchema["$defs"]
    assert "SourceFilter" in registered["update_project"].inputSchema["$defs"]


def test_project_building_guide_resource_is_exposed():
    resources = asyncio.run(tools.mcp.list_resources())
    uris = {str(res.uri) for res in resources}
    assert "injector1c://guide/project-building" in uris
    content = tools.project_building_guide()
    assert "Типичные ошибки API" in content
    assert "Отмечаем в СУБД все прочитанные строки" in content
    assert "набор всех измерений" in content.lower()
    assert "dimensions" in content
    assert "Отмечаем в СУБД все прочитанные строки" in tools.mcp.instructions
    assert "набор всех измерений" in tools.mcp.instructions.lower()
