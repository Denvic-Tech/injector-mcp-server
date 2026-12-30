"""FastMCP-инструменты и общий реестр команд Инжектора 1С."""
from collections.abc import Callable
from dataclasses import dataclass
from functools import wraps
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, ValidationError

from .. import __version__
from ..application.use_cases import InjectorService
from ..domain.models import (
    ProjectDefinition,
    ProjectUpdate,
    QueueDefinition,
    ReportDefinition,
)
from ..infrastructure.http_client import InjectorApiError, InjectorHttpClient
from ..infrastructure.settings import load_settings

Json = dict[str, Any] | list[Any]
READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True)
PREVIEW = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True)
WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False)

GUIDE_PATH = Path(__file__).resolve().parents[3] / "docs" / "project-settings.md"

mcp = FastMCP(
    "injector1c",
    instructions=(
        "Инжектор 1С загружает данные в 1С из подключений Инжектора. Подробные правила "
        "сборки проектов — в ресурсе injector1c://guide/project-building, структура полей — "
        "в JSON-схемах инструментов. Обязательный порядок: "
        "1) проверь readiness, изучи источник, метаданные и list_projects (имя нового проекта должно быть свободно); "
        "сопоставляй таблицы и табличные части сначала по comment/metadataHint, поля — по comment/commentHint.sourceAttribute, "
        "и только потом по имени; при расхождении комментария и имени сообщи об этом; "
        "2) до create_project согласуй ключи поиска, режим чтения для SQL-источников "
        "(full / readMark с ReadDate и createReadMark=true / timestamp — не выбирай молча и не подменяй readMark на full), "
        "сегментацию и execution (useTransactions, dataExchangeMode и loadViaXml не назначай сам; в execution нет флага проведения документов — API только записывает объекты); "
        "3) для Ссылка выбирай в keyColumns *SsylkaGuid/*СсылкаГуид; для регистров "
        "(РегистрСведений, РегистрНакопления, РегистрБухгалтерии, РегистрРасчета) при readMode=\"readMark\" "
        "(«Отмечаем в СУБД все прочитанные строки», в том числе по умолчанию) ключевыми полями (keyColumns) "
        "могут быть только Измерения — в keyColumns включай набор всех измерений регистра (без ресурсов и реквизитов); "
        "для перечислений выбирай прямое значение поля (не *Guid); "
        "для дополнительных условий отбора в SQL-запросах (WHERE) используй массив filters (column, operator, value/values, необязательный tabularSection); "
        "4) в update_project передавай только изменяемые блоки (отсутствующие сохраняются, в reading можно передать только filters или keyColumns); "
        "5) перед импортом выполни verify_project и preview_project_import, сообщи ключ поиска, найденные/новые/неоднозначные/emptyRows и ошибки, и получи явное подтверждение (для очереди — по каждому проекту); "
        "6) reset_read_mark вызывай только по явному подтверждению для конкретной таблицы; "
        "7) create_report_project только создаёт отчёт (лимит 100), не запускай его и не возвращай строки результата."
    ),
    host="127.0.0.1",
    port=8002,
    streamable_http_path="/mcp",
    stateless_http=True,
    json_response=True,
)
mcp._mcp_server.version = __version__


@mcp.resource("injector1c://guide/project-building")
def project_building_guide() -> str:
    """Единый справочник правил сборки проектов и параметров Инжектора 1С."""
    return GUIDE_PATH.read_text(encoding="utf-8")


def service() -> InjectorService:
    """Создавать подключение лениво: health не требует настроек и доступа к 1С."""
    return InjectorService(InjectorHttpClient(load_settings()))


def format_validation_error(exc: ValidationError) -> str:
    """Сформировать безопасное описание ошибки валидации без значений и чужих ключей."""
    issues = exc.errors(include_input=False, include_context=False)
    messages = []
    for issue in issues[:8]:
        loc = issue["loc"]
        if issue["type"] == "extra_forbidden" and loc:
            loc = loc[:-1]
        prefix = ".".join(map(str, loc))
        messages.append(f"{prefix}: {issue['type']}" if prefix else issue["type"])
    return ", ".join(messages) or "validation_error"


def safe_tool(function):
    @wraps(function)
    def guarded(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except ValidationError as exc:
            raise ToolError(format_validation_error(exc)) from None
        except (InjectorApiError, ValueError) as exc:
            raise ToolError(str(exc)) from None

    return guarded


@dataclass(frozen=True)
class Command:
    """Описание команды для CLI, полученное при регистрации инструмента MCP."""

    handler: Callable[..., Any]
    arguments: type[BaseModel]
    write: bool


commands: dict[str, Command] = {}


def _forbid_unknown_arguments(registered) -> None:
    """Закрыть схему аргументов инструмента до обращения к 1С."""
    argument_model = registered.fn_metadata.arg_model
    argument_model.model_config = {**argument_model.model_config, "extra": "forbid"}
    argument_model.model_rebuild(force=True)
    registered.parameters = argument_model.model_json_schema(by_alias=True)


def register_tool(*, annotations: ToolAnnotations):
    """Зарегистрировать инструмент в FastMCP и в общем реестре команд CLI."""

    def register(function: Callable[..., Any]) -> Callable[..., Any]:
        mcp.tool(annotations=annotations)(function)
        registered = mcp._tool_manager.get_tool(function.__name__)
        assert registered is not None
        _forbid_unknown_arguments(registered)
        commands[function.__name__] = Command(
            handler=function,
            arguments=registered.fn_metadata.arg_model,
            write=annotations.destructiveHint is True,
        )
        return function

    return register


@register_tool(annotations=READ)
def health() -> dict[str, Any]:
    """Проверить процесс MCP без подключения к 1С."""
    return {"status": "ok", "server": "injector1c", "version": __version__}


@register_tool(annotations=READ)
@safe_tool
def readiness() -> Json:
    """Проверить доступность и совместимость HTTP-сервиса Инжектора 1С."""
    return service().readiness()


@register_tool(annotations=READ)
@safe_tool
def list_metadata(query: str = "", kind: str = "", limit: int = 100) -> Json:
    """Найти объекты метаданных 1С; limit не больше 500."""
    return service().list_metadata(query, kind, limit)


@register_tool(annotations=READ)
@safe_tool
def describe_object(fullName: str) -> Json:
    """Описать объект метаданных по полному имени: реквизиты с kind и синонимами, ТЧ, а для регистров — dimensions."""
    return service().describe_object(fullName)


@register_tool(annotations=READ)
@safe_tool
def list_connections() -> Json:
    """Получить доступные подключения к внешним источникам."""
    return service().list_connections()


@register_tool(annotations=READ)
@safe_tool
def list_source_tables(connectionName: str) -> Json:
    """Получить таблицы или файлы подключения с комментариями (comment).

    metadataHint — объект 1С и табличная часть, разобранные из комментария таблицы.
    """
    return service().list_source_tables(connectionName)


@register_tool(annotations=READ)
@safe_tool
def describe_source_fields(
    connectionName: str, base: str, table: str, schemaName: str = ""
) -> Json:
    """Получить поля источника с комментариями; schemaName необязательна.

    commentHint — исходный реквизит (sourceAttribute) и роль поля
    (value / guid / typeName / presentation / service / expression) из комментария.
    """
    return service().describe_source_fields(connectionName, base, table, schemaName)


@register_tool(annotations=WRITE)
@safe_tool
def reset_read_mark(connectionName: str, base: str, table: str, schemaName: str = "") -> Json:
    """Сбросить ReadDate в таблице ClickHouse, PostgreSQL или MS SQL; только по явному подтверждению."""
    return service().reset_read_mark(connectionName, base, table, schemaName)


@register_tool(annotations=READ)
@safe_tool
def list_projects() -> Json:
    """Получить проекты загрузки Инжектора 1С."""
    return service().list_projects()


@register_tool(annotations=READ)
@safe_tool
def verify_project(projectName: str) -> Json:
    """Проверить проект загрузки без запуска импорта (включая filters и собранный SQL-запрос)."""
    return service().verify_project(projectName)


@register_tool(annotations=PREVIEW)
@safe_tool
def preview_project_import(projectName: str, readLimit: int = 0) -> Json:
    """Проверить проект без импорта; readLimit ограничивает только это чтение, 0 — лимит проекта."""
    return service().preview_project_import(projectName, readLimit)


def _as_dict(definition: BaseModel | dict[str, Any]) -> dict[str, Any]:
    if isinstance(definition, BaseModel):
        return definition.model_dump(exclude_none=True)
    return definition


@register_tool(annotations=WRITE)
@safe_tool
def create_project(definition: ProjectDefinition) -> Json:
    """Создать проект загрузки из полного определения."""
    return service().create_project(_as_dict(definition))


@register_tool(annotations=WRITE)
@safe_tool
def create_report_project(definition: ReportDefinition) -> Json:
    """Создать проект отчёта; формирование выполняется штатно в 1С, результат не возвращается."""
    return service().create_report_project(_as_dict(definition))


@register_tool(annotations=WRITE)
@safe_tool
def update_project(definition: ProjectUpdate) -> Json:
    """Обновить сопоставления и, при наличии, блоки execution и reading (включая filters) проекта."""
    return service().update_project(_as_dict(definition))


@register_tool(annotations=WRITE)
@safe_tool
def start_project_import(projectName: str) -> Json:
    """Запустить импорт и получить идентификатор задачи."""
    return service().start_project_import(projectName)


@register_tool(annotations=READ)
@safe_tool
def get_project_import_status(projectName: str, taskId: str = "") -> Json:
    """Получить состояние задачи; пустой taskId означает последний запуск."""
    return service().get_project_import_status(projectName, taskId)


@register_tool(annotations=WRITE)
@safe_tool
def cancel_project_import(projectName: str, taskId: str) -> Json:
    """Отменить ранее запущенную задачу импорта."""
    return service().cancel_project_import(projectName, taskId)


@register_tool(annotations=READ)
@safe_tool
def list_queues() -> Json:
    """Список очередей загрузки и их проектов в порядке выполнения."""
    return service().list_queues()


@register_tool(annotations=READ)
@safe_tool
def describe_queue(queueName: str) -> Json:
    """Настройки и состав очереди загрузки."""
    return service().describe_queue(queueName)


@register_tool(annotations=WRITE)
@safe_tool
def save_import_queue(definition: QueueDefinition) -> Json:
    """Создать или изменить очередь по имени: projects, stopOnError."""
    return service().save_queue(_as_dict(definition))


@register_tool(annotations=WRITE)
@safe_tool
def start_queue_import(queueName: str) -> Json:
    """Запустить проекты очереди последовательно штатным механизмом Инжектора."""
    return service().start_queue_import(queueName)


@register_tool(annotations=READ)
@safe_tool
def get_queue_import_status(queueName: str, taskId: str = "") -> Json:
    """Статус очереди; без taskId — последнего запуска."""
    return service().get_queue_import_status(queueName, taskId)


@register_tool(annotations=WRITE)
@safe_tool
def cancel_queue_import(queueName: str, taskId: str) -> Json:
    """Отменить выполняющееся фоновое задание очереди."""
    return service().cancel_queue_import(queueName, taskId)
