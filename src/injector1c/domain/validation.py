"""Проверка параметров фиксированных маршрутов."""
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, StrictStr

from .models import (
    validate_definition,
    validate_project_update,
    validate_queue_definition,
    validate_report_definition,
)

IDENTIFIER = Field(min_length=1, max_length=200)
QUERY_LIMIT = 500


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class EmptyRequest(InputModel):
    pass


class FullNameRequest(InputModel):
    fullName: StrictStr = IDENTIFIER


class ConnectionRequest(InputModel):
    connectionName: StrictStr = IDENTIFIER


class TableRequest(ConnectionRequest):
    base: StrictStr = Field(default="", max_length=200)
    table: StrictStr = IDENTIFIER
    schemaName: StrictStr = Field(default="", max_length=200)


class ProjectRequest(InputModel):
    projectName: StrictStr = IDENTIFIER


class PreviewRequest(ProjectRequest):
    readLimit: int = Field(default=0, ge=0, le=9_999_999_999)


class QueueRequest(InputModel):
    queueName: StrictStr = IDENTIFIER


class QueueTaskRequest(QueueRequest):
    taskId: StrictStr = IDENTIFIER


class QueueLastTaskRequest(QueueRequest):
    taskId: StrictStr = Field(default="", max_length=200)


class TaskRequest(ProjectRequest):
    taskId: StrictStr = IDENTIFIER


class LastTaskRequest(ProjectRequest):
    taskId: StrictStr = Field(default="", max_length=200)


class CreateRequest(InputModel):
    definition: dict[str, Any]


class MetadataQuery(InputModel):
    query: StrictStr = Field(default="", max_length=200)
    kind: StrictStr = Field(default="", max_length=100)
    limit: int = Field(default=100, ge=1, le=QUERY_LIMIT)


BODY_MODELS = {
    "service/readiness": EmptyRequest,
    "metadata/list": EmptyRequest,
    "metadata/describe": FullNameRequest,
    "connections/list": EmptyRequest,
    "connections/tables": ConnectionRequest,
    "connections/fields": TableRequest,
    "connections/read-mark/reset": TableRequest,
    "projects/list": EmptyRequest,
    "projects/verify": ProjectRequest,
    "projects/import/preview": PreviewRequest,
    "projects/create": CreateRequest,
    "projects/reports/create": CreateRequest,
    "projects/update": CreateRequest,
    "projects/import/start": ProjectRequest,
    "projects/import/status": LastTaskRequest,
    "projects/import/cancel": TaskRequest,
    "queues/list": EmptyRequest,
    "queues/describe": QueueRequest,
    "queues/create": CreateRequest,
    "queues/import/start": QueueRequest,
    "queues/import/status": QueueLastTaskRequest,
    "queues/import/cancel": QueueTaskRequest,
}


def validate_body(route: str, body: dict[str, Any]) -> dict[str, Any]:
    if route not in BODY_MODELS:
        raise ValueError("Unsupported Injector API route")
    if not isinstance(body, dict):
        raise ValueError("Request body must be a JSON object")
    result = BODY_MODELS[route].model_validate(body).model_dump(exclude_none=True)
    if route == "projects/create":
        result["definition"] = validate_definition(body["definition"])
    elif route == "projects/reports/create":
        result["definition"] = validate_report_definition(body["definition"])
    elif route == "projects/update":
        result["definition"] = validate_project_update(body["definition"])
    elif route == "queues/create":
        result["definition"] = validate_queue_definition(body["definition"])
    return result
