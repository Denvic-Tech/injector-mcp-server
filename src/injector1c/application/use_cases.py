"""Сценарии MCP: проверка входа, фильтрация чтения и вызов фиксированного API."""
from typing import Any

from ..domain.source_comments import enrich_fields, enrich_tables
from ..domain.validation import MetadataQuery, PreviewRequest
from .ports import InjectorGateway

Json = dict[str, Any] | list[Any]
EXPECTED_METHODS_VERSION = "1.5.4"


class InjectorService:
    def __init__(self, gateway: InjectorGateway):
        self.gateway = gateway

    def readiness(self) -> Json:
        result = self.gateway.call("service/readiness", {})
        if isinstance(result, dict) and "methodsVersion" in result:
            version = result.get("methodsVersion")
            return {
                **result,
                "expectedMethodsVersion": EXPECTED_METHODS_VERSION,
                "compatible": version == EXPECTED_METHODS_VERSION,
            }
        return result

    def list_metadata(self, query: str = "", kind: str = "", limit: int = 100) -> Json:
        request = MetadataQuery(query=query, kind=kind, limit=limit)
        result = self.gateway.call("metadata/list", {})
        if not isinstance(result, dict):
            raise ValueError("Unexpected metadata/list response")
        # Ключ items используется и для уже отфильтрованного ответа.
        for key in ("items", "metadata", "objects"):
            items = result.get(key)
            if isinstance(items, list):
                filtered = self._filter_metadata(items, request)
                return {**result, key: filtered}
        return result

    @staticmethod
    def _filter_metadata(items: list[Any], request: MetadataQuery) -> list[Any]:
        needle = request.query.casefold()
        kind = request.kind.casefold()
        selected: list[Any] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            if kind and not any(
                isinstance(item.get(key), str) and item[key].casefold() == kind
                for key in ("kind", "type", "objectKind")
            ):
                continue
            if needle and not any(
                isinstance(item.get(key), str) and needle in item[key].casefold()
                for key in ("fullName", "name", "presentation", "description")
            ):
                continue
            selected.append(item)
            if len(selected) >= request.limit:
                break
        return selected

    def describe_object(self, full_name: str) -> Json:
        return self.gateway.call("metadata/describe", {"fullName": full_name})

    def list_connections(self) -> Json:
        return self.gateway.call("connections/list", {})

    def list_source_tables(self, connection_name: str) -> Json:
        return enrich_tables(
            self.gateway.call("connections/tables", {"connectionName": connection_name})
        )

    def describe_source_fields(
        self, connection_name: str, base: str, table: str, schema_name: str = ""
    ) -> Json:
        return enrich_fields(self.gateway.call("connections/fields", {
            "connectionName": connection_name,
            "base": base,
            "table": table,
            "schemaName": schema_name,
        }))

    def reset_read_mark(self, connection_name: str, base: str, table: str, schema_name: str = "") -> Json:
        return self.gateway.call("connections/read-mark/reset", {
            "connectionName": connection_name,
            "base": base,
            "table": table,
            "schemaName": schema_name,
        })

    def list_projects(self) -> Json:
        return self.gateway.call("projects/list", {})

    def verify_project(self, project_name: str) -> Json:
        return self.gateway.call("projects/verify", {"projectName": project_name})

    def create_project(self, definition: dict[str, Any]) -> Json:
        return self.gateway.call("projects/create", {"definition": definition})

    def create_report_project(self, definition: dict[str, Any]) -> Json:
        return self.gateway.call("projects/reports/create", {"definition": definition})

    def update_project(self, definition: dict[str, Any]) -> Json:
        return self.gateway.call("projects/update", {"definition": definition})

    def preview_project_import(self, project_name: str, read_limit: int = 0) -> Json:
        request = PreviewRequest(projectName=project_name, readLimit=read_limit)
        return self.gateway.call("projects/import/preview", request.model_dump())

    def start_project_import(self, project_name: str) -> Json:
        return self.gateway.call("projects/import/start", {"projectName": project_name})

    def get_project_import_status(self, project_name: str, task_id: str) -> Json:
        return self.gateway.call("projects/import/status", {
            "projectName": project_name, "taskId": task_id,
        })

    def cancel_project_import(self, project_name: str, task_id: str) -> Json:
        return self.gateway.call("projects/import/cancel", {
            "projectName": project_name, "taskId": task_id,
        })

    def list_queues(self) -> Json:
        return self.gateway.call("queues/list", {})

    def describe_queue(self, queue_name: str) -> Json:
        return self.gateway.call("queues/describe", {"queueName": queue_name})

    def save_queue(self, definition: dict[str, Any]) -> Json:
        return self.gateway.call("queues/create", {"definition": definition})

    def start_queue_import(self, queue_name: str) -> Json:
        return self.gateway.call("queues/import/start", {"queueName": queue_name})

    def get_queue_import_status(self, queue_name: str, task_id: str = "") -> Json:
        return self.gateway.call("queues/import/status", {
            "queueName": queue_name, "taskId": task_id,
        })

    def cancel_queue_import(self, queue_name: str, task_id: str) -> Json:
        return self.gateway.call("queues/import/cancel", {
            "queueName": queue_name, "taskId": task_id,
        })
