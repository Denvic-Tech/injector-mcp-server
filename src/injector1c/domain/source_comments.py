"""Разбор комментариев таблиц и полей источника в подсказки для сопоставления.

Выгрузка из 1С (Экстрактор) пишет в комментарий таблицы полное имя объекта
(``Документ.АвансовыйОтчет.ПрочиеРасходы``), а в комментарий поля — исходный
реквизит или формулу (``АвторГуид = Уникальный идентификатор(Автор)``).
Эти данные точнее технических имён таблиц и колонок, поэтому разбираются
детерминированно и отдаются рядом с исходным комментарием.
"""
import re
from typing import Any

# Виды объектов верхнего уровня: русские и английские имена коллекций метаданных.
METADATA_KINDS = frozenset({
    "Справочник", "Документ", "Перечисление", "ПланВидовХарактеристик", "ПланСчетов",
    "ПланВидовРасчета", "ПланОбмена", "РегистрСведений", "РегистрНакопления",
    "РегистрБухгалтерии", "РегистрРасчета", "БизнесПроцесс", "Задача", "Константа",
    "Catalog", "Document", "Enum", "ChartOfCharacteristicTypes", "ChartOfAccounts",
    "ChartOfCalculationTypes", "ExchangePlan", "InformationRegister", "AccumulationRegister",
    "AccountingRegister", "CalculationRegister", "BusinessProcess", "Task", "Constant",
})

_NAME = r"[^\W\d]\w*"
_TABLE_COMMENT = re.compile(rf"^({_NAME})\.({_NAME})(?:\.({_NAME}))?$")
_ATTRIBUTE = re.compile(rf"^{_NAME}(?:\.{_NAME})*$")
_FORMULA = re.compile(rf"^({_NAME})\s*=\s*(.+)$", re.DOTALL)
_CALL = re.compile(rf"^([^()]+?)\s*\(\s*({_NAME}(?:\.{_NAME})*)?\s*\)$")

# Функции формул выгрузки и смысл получаемого поля.
_FUNCTION_ROLES = {
    "уникальный идентификатор": "guid",
    "полное имя метаданных": "typeName",
    "представление": "presentation",
}
_SERVICE_PREFIXES = ("метаданные.очередь.",)


def table_metadata_hint(comment: Any) -> dict[str, str] | None:
    """``Документ.X`` -> объект; ``Документ.X.ТЧ`` -> объект и табличная часть."""
    if not isinstance(comment, str):
        return None
    match = _TABLE_COMMENT.match(comment.strip())
    if match is None or match.group(1) not in METADATA_KINDS:
        return None
    kind, name, tabular_section = match.groups()
    hint = {"object": f"{kind}.{name}"}
    if tabular_section:
        hint["tabularSection"] = tabular_section
    return hint


def field_comment_hint(comment: Any) -> dict[str, str] | None:
    """Исходный реквизит и роль поля по комментарию колонки."""
    if not isinstance(comment, str):
        return None
    text = comment.strip()
    if not text:
        return None
    if _ATTRIBUTE.match(text):
        return {"sourceAttribute": text, "role": "value"}
    formula = _FORMULA.match(text)
    if formula is None:
        return None
    expression = formula.group(2).strip()
    if expression.casefold().startswith(_SERVICE_PREFIXES):
        return {"role": "service", "expression": expression}
    if _ATTRIBUTE.match(expression):
        return {"sourceAttribute": expression, "role": "value"}
    call = _CALL.match(expression)
    if call is None:
        return {"role": "expression", "expression": expression}
    function, argument = call.group(1).strip(), call.group(2)
    hint = {"role": _FUNCTION_ROLES.get(function.casefold(), "expression"), "expression": expression}
    if argument:
        hint["sourceAttribute"] = argument
    return hint


def enrich_tables(result: Any) -> Any:
    """Добавляет ``metadataHint`` к таблицам, комментарий которых указывает на объект 1С."""
    return _enrich(result, "metadataHint", table_metadata_hint)


def enrich_fields(result: Any) -> Any:
    """Добавляет ``commentHint`` к полям с разобранным комментарием."""
    return _enrich(result, "commentHint", field_comment_hint)


def _enrich(result: Any, key: str, parse) -> Any:
    if not isinstance(result, list):
        return result
    enriched: list[Any] = []
    for item in result:
        if isinstance(item, dict) and key not in item:
            hint = parse(item.get("comment"))
            if hint is not None:
                item = {**item, key: hint}
        enriched.append(item)
    return enriched
