"""Ограниченная модель проекта загрузки и входных параметров API."""
import math
from datetime import date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictFloat,
    StrictInt,
    StrictStr,
    field_validator,
    model_validator,
)

Name = Annotated[StrictStr, Field(min_length=1, max_length=200)]
OptionalName = Annotated[StrictStr, Field(default="", max_length=200)]
Mode = Literal["replace", "byKey"]
ALLOWED_MODES = frozenset({"replace", "byKey"})
FilterOperator = Literal[
    "isNull",
    "isNotNull",
    "eq",
    "ne",
    "gt",
    "gte",
    "lt",
    "lte",
    "like",
    "notLike",
    "in",
    "notIn",
]
FilterScalar = (
    StrictBool
    | StrictInt
    | StrictFloat
    | Annotated[StrictStr, Field(max_length=2000)]
)


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ProjectExecutionOptions(ContractModel):
    createIfNotFound: bool = True
    updateExisting: Literal["always", "emptyOnly", "never"] = "always"
    multipleMatches: Literal["first", "all"] = "first"
    readLimit: int = Field(default=0, ge=0, le=9_999_999_999)
    logLevel: Literal["error", "normal", "max"] = "normal"
    historyRetentionDays: int = Field(default=10, ge=0, le=36500)
    useTransactions: bool | None = None
    dataExchangeMode: bool | None = None
    loadViaXml: bool | None = None
    snapshotVersionField: StrictStr | None = Field(default=None, max_length=200)
    snapshotVersionMode: Literal["max", "last"] | None = None
    clearTabularSectionsOnUpdate: StrictStr | None = Field(default=None, max_length=1000)
    kafkaNoCommitOnError: bool | None = None
    kafkaGroupByMessageKey: bool | None = None
    kafkaMessageFilter: StrictStr | None = Field(default=None, max_length=10000)


class ProjectExecutionPatch(ContractModel):
    createIfNotFound: bool | None = None
    updateExisting: Literal["always", "emptyOnly", "never"] | None = None
    multipleMatches: Literal["first", "all"] | None = None
    readLimit: int | None = Field(default=None, ge=0, le=9_999_999_999)
    logLevel: Literal["error", "normal", "max"] | None = None
    historyRetentionDays: int | None = Field(default=None, ge=0, le=36500)
    useTransactions: bool | None = None
    dataExchangeMode: bool | None = None
    loadViaXml: bool | None = None
    snapshotVersionField: StrictStr | None = Field(default=None, max_length=200)
    snapshotVersionMode: Literal["max", "last"] | None = None
    clearTabularSectionsOnUpdate: StrictStr | None = Field(default=None, max_length=1000)
    kafkaNoCommitOnError: bool | None = None
    kafkaGroupByMessageKey: bool | None = None
    kafkaMessageFilter: StrictStr | None = Field(default=None, max_length=10000)


class TablePartJoin(ContractModel):
    mainColumn: Name
    partColumn: Name


class TablePart(ContractModel):
    name: Name
    base: OptionalName
    table: Name
    schemaName: OptionalName
    main: bool | None = None
    joins: list[TablePartJoin] = Field(default_factory=list, max_length=100)
    mode: Mode = "replace"
    keyColumns: list[Name] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def require_keys_for_by_key_mode(self):
        if self.mode == "byKey" and not self.keyColumns:
            raise ValueError("keyColumns are required for byKey mode")
        if self.mode == "replace" and self.keyColumns:
            raise ValueError("keyColumns are supported only for byKey mode")
        return self


class FieldMapping(ContractModel):
    target: Name
    source: StrictStr = Field(default="", max_length=200)
    typeColumn: StrictStr | None = Field(default=None, max_length=200)
    primitiveValueColumn: StrictStr | None = Field(default=None, max_length=200)
    tabularSection: OptionalName
    mode: Literal["search", "default", "expression"] = "search"
    expression: StrictStr = Field(default="", max_length=10000)
    evaluateBeforeWrite: bool = False
    onNotFound: Literal["none", "create", "skip", "defaultIfNotFound"] | None = None

    @model_validator(mode="after")
    def validate_mode(self):
        if self.mode == "search" and not self.source:
            raise ValueError("source is required for search mode")
        if self.mode != "search" and self.typeColumn:
            raise ValueError("typeColumn is supported only for search mode")
        if self.mode != "search" and self.primitiveValueColumn:
            raise ValueError("primitiveValueColumn is supported only for search mode")
        if self.mode != "search" and self.onNotFound is not None:
            raise ValueError("onNotFound is supported only for search mode")
        if self.mode != "search" and not self.expression:
            raise ValueError("expression is required for default/expression mode")
        if self.mode == "search" and self.expression:
            raise ValueError("expression is supported only for default/expression mode")
        if self.mode != "expression" and self.evaluateBeforeWrite:
            raise ValueError("evaluateBeforeWrite is supported only for expression mode")
        return self


class SourceFilter(BaseModel):
    model_config = ConfigDict(extra="forbid")

    column: Name
    operator: FilterOperator
    tabularSection: StrictStr | None = Field(default=None, max_length=200)
    value: FilterScalar | None = None
    values: list[FilterScalar] | None = Field(default=None, min_length=1, max_length=500)

    @field_validator("column", mode="before")
    @classmethod
    def strip_column(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value

    @field_validator("tabularSection", mode="before")
    @classmethod
    def normalize_tabular_section(cls, value: Any) -> Any:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value

    @staticmethod
    def _ensure_finite(item: FilterScalar) -> None:
        if isinstance(item, float) and not math.isfinite(item):
            raise ValueError("filter numeric value must be finite")

    @model_validator(mode="after")
    def validate_operator_payload(self):
        if self.value is not None:
            self._ensure_finite(self.value)
        if self.values is not None:
            for item in self.values:
                self._ensure_finite(item)

        if self.operator in {"isNull", "isNotNull"}:
            if self.value is not None or self.values is not None:
                raise ValueError("isNull/isNotNull do not accept value or values")
        elif self.operator in {"in", "notIn"}:
            if self.value is not None:
                raise ValueError("in/notIn require values list, not value")
            if not self.values:
                raise ValueError("values list is required for in/notIn")
        else:
            if self.values is not None:
                raise ValueError("comparison operators accept value, not values")
            if self.value is None:
                raise ValueError("value is required for comparison operator")
            if self.operator in {"like", "notLike"} and not isinstance(self.value, str):
                raise ValueError("like/notLike require a string value")
        return self


class ProjectDefinition(ContractModel):
    name: Name
    targetObject: Name
    connectionName: Name
    base: OptionalName
    table: Name
    schemaName: OptionalName
    keyColumns: list[Name] = Field(min_length=1, max_length=100)
    readMark: OptionalName
    processedMark: OptionalName
    timestampField: OptionalName
    readMode: Literal["full", "readMark", "timestamp"] | None = None
    createReadMark: bool = False
    segmentColumns: list[Name] = Field(default_factory=list, max_length=100)
    filters: list[SourceFilter] = Field(default_factory=list, max_length=100)
    excelHeaderRow: int | None = Field(default=None, ge=1, le=100_000)
    kafkaConsumerGroup: OptionalName
    busSubsystem: OptionalName
    tableParts: list[TablePart] = Field(default_factory=list, max_length=100)
    fieldMappings: list[FieldMapping] = Field(min_length=1, max_length=1000)
    beforeWrite: StrictStr = Field(default="", max_length=50000)
    execution: ProjectExecutionOptions = Field(default_factory=ProjectExecutionOptions)

    @field_validator("keyColumns", "segmentColumns")
    @classmethod
    def unique_columns(cls, value: list[str]) -> list[str]:
        if len({item.casefold() for item in value}) != len(value):
            raise ValueError("column names must be unique")
        return value

    @model_validator(mode="after")
    def validate_read_mode(self):
        if self.readMode == "readMark" and not self.readMark:
            raise ValueError("readMark is required for readMark read mode")
        if self.readMode == "timestamp" and not self.timestampField:
            raise ValueError("timestampField is required for timestamp read mode")
        if self.readMode == "full" and (self.readMark or self.timestampField):
            raise ValueError("readMark/timestampField require the corresponding read mode")
        if self.readMark and self.timestampField:
            raise ValueError("readMark and timestampField are mutually exclusive")
        if self.readMode is None and (self.readMark or self.timestampField):
            raise ValueError("readMode is required when readMark/timestampField is specified")
        if self.createReadMark and self.readMode != "readMark":
            raise ValueError("createReadMark requires readMark read mode")
        if self.createReadMark and self.readMark != "ReadDate":
            raise ValueError("only ReadDate can be created automatically")
        return self

    @model_validator(mode="after")
    def normalize_table_parts(self):
        separate = [
            part
            for part in self.tableParts
            if part.table != self.table or (part.base or "") != (self.base or "")
        ]
        if sum(1 for part in separate if part.main is True) > 1:
            raise ValueError("only one tabular section can be marked as main")
        if separate and all(part.main is None for part in self.tableParts):
            separate[0].main = True
        for part in self.tableParts:
            if part.main is None:
                part.main = False
        return self


def validate_definition(definition: dict[str, Any]) -> dict[str, Any]:
    """Принять только JSON-объявление известного контракта, без лишних полей."""
    if not isinstance(definition, dict):
        raise ValueError("definition must be a JSON object")
    return ProjectDefinition.model_validate(definition).model_dump(exclude_none=True)


class ReportSource(ContractModel):
    base: OptionalName
    table: Name
    schemaName: OptionalName
    alias: Name
    columns: list[Name] = Field(default_factory=list, max_length=1000)
    sql: StrictStr = Field(default="", max_length=50000)

    @field_validator("alias")
    @classmethod
    def valid_alias(cls, value: str) -> str:
        if len(value) > 10 or value[0].isdigit() or not value.replace("_", "").isalnum():
            raise ValueError("alias must be a valid 1C identifier")
        return value

    @field_validator("columns")
    @classmethod
    def unique_columns(cls, value: list[str]) -> list[str]:
        if len({item.casefold() for item in value}) != len(value):
            raise ValueError("column names must be unique")
        return value


class ReportParameter(ContractModel):
    name: Name
    type: Literal["string", "number", "boolean", "date", "datetime", "uuid"] | None = None
    value: Any = None

    @model_validator(mode="after")
    def validate_value_type(self):
        if self.value is None or self.type is None:
            return self
        if self.type == "string" and not isinstance(self.value, str):
            raise ValueError("string parameter value must be a string")
        if self.type == "number" and (
            isinstance(self.value, bool) or not isinstance(self.value, (int, float))
        ):
            raise ValueError("number parameter value must be numeric")
        if self.type == "boolean" and not isinstance(self.value, bool):
            raise ValueError("boolean parameter value must be boolean")
        if self.type in {"date", "datetime", "uuid"}:
            if not isinstance(self.value, str):
                raise ValueError(f"{self.type} parameter value must be a string")
            try:
                if self.type == "date":
                    date.fromisoformat(self.value)
                elif self.type == "datetime":
                    datetime.fromisoformat(self.value)
                else:
                    UUID(self.value)
            except ValueError as exc:
                raise ValueError(f"invalid {self.type} parameter value") from exc
        return self


class ReportDefinition(ContractModel):
    name: Name
    connectionName: Name
    query: StrictStr = Field(min_length=1, max_length=50000)
    sources: list[ReportSource] = Field(min_length=1, max_length=100)
    parameters: list[ReportParameter] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def unique_names(self):
        aliases = [source.alias.casefold() for source in self.sources]
        if len(set(aliases)) != len(aliases):
            raise ValueError("source aliases must be unique")
        names = [parameter.name.casefold() for parameter in self.parameters]
        if len(set(names)) != len(names):
            raise ValueError("parameter names must be unique")
        return self


def validate_report_definition(definition: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(definition, dict):
        raise ValueError("definition must be a JSON object")
    return ReportDefinition.model_validate(definition).model_dump(exclude_none=True)


class ProjectReadSettings(ContractModel):
    readMode: Literal["full", "readMark", "timestamp"] | None = None
    readMark: StrictStr | None = Field(default=None, max_length=200)
    processedMark: StrictStr | None = Field(default=None, max_length=200)
    timestampField: StrictStr | None = Field(default=None, max_length=200)
    createReadMark: bool | None = None
    keyColumns: list[Name] | None = Field(default=None, min_length=1, max_length=100)
    filters: list[SourceFilter] | None = Field(default=None, max_length=100)

    @field_validator("keyColumns")
    @classmethod
    def unique_columns(cls, value: list[str] | None) -> list[str] | None:
        if value is not None and len({item.casefold() for item in value}) != len(value):
            raise ValueError("column names must be unique")
        return value

    @model_validator(mode="after")
    def validate_read_mode(self):
        if self.readMode is None:
            if (
                self.readMark is not None
                or self.processedMark is not None
                or self.timestampField is not None
                or self.createReadMark is not None
            ):
                raise ValueError(
                    "readMode is required when readMark/processedMark/timestampField/createReadMark is specified"
                )
            if self.keyColumns is None and self.filters is None:
                raise ValueError("reading requires readMode, keyColumns or filters")
            return self

        self.readMark = self.readMark or ""
        self.processedMark = self.processedMark or ""
        self.timestampField = self.timestampField or ""
        if self.createReadMark is None:
            self.createReadMark = False
        if self.readMode == "readMark" and not self.readMark:
            raise ValueError("readMark is required for readMark read mode")
        if self.readMode == "timestamp" and not self.timestampField:
            raise ValueError("timestampField is required for timestamp read mode")
        if self.readMode == "full" and (self.readMark or self.timestampField):
            raise ValueError("readMark/timestampField require the corresponding read mode")
        if self.readMark and self.timestampField:
            raise ValueError("readMark and timestampField are mutually exclusive")
        if self.createReadMark and self.readMode != "readMark":
            raise ValueError("createReadMark requires readMark read mode")
        if self.createReadMark and self.readMark != "ReadDate":
            raise ValueError("only ReadDate can be created automatically")
        return self


class ProjectUpdate(ContractModel):
    projectName: Name
    fieldMappings: list[FieldMapping] | None = Field(default=None, min_length=1, max_length=1000)
    beforeWrite: StrictStr | None = Field(default=None, max_length=50000)
    execution: ProjectExecutionPatch | None = None
    reading: ProjectReadSettings | None = None


def validate_project_update(definition: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(definition, dict):
        raise ValueError("definition must be a JSON object")
    return ProjectUpdate.model_validate(definition).model_dump(exclude_none=True)


class QueueDefinition(ContractModel):
    name: Annotated[StrictStr, Field(min_length=1, max_length=100)]
    projects: list[Name] = Field(min_length=1, max_length=1000)
    stopOnError: bool = Field(strict=True, default=True)


def validate_queue_definition(definition: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(definition, dict):
        raise ValueError("definition must be a JSON object")
    return QueueDefinition.model_validate(definition).model_dump(exclude_none=True)
