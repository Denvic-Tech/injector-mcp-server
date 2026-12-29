from injector1c.application.use_cases import InjectorService
from injector1c.domain.source_comments import field_comment_hint, table_metadata_hint


def test_table_comment_with_tabular_section():
    assert table_metadata_hint("Документ.АвансовыйОтчет.ПрочиеРасходы") == {
        "object": "Документ.АвансовыйОтчет",
        "tabularSection": "ПрочиеРасходы",
    }


def test_table_comment_with_object_only():
    assert table_metadata_hint(" Документ.АвансовыйОтчет ") == {"object": "Документ.АвансовыйОтчет"}
    assert table_metadata_hint("Catalog.Products") == {"object": "Catalog.Products"}


def test_table_comment_without_metadata_is_ignored():
    for comment in ("", None, "Авансовые отчёты", "Схема.Таблица", "Документ.А.Б.В", 5):
        assert table_metadata_hint(comment) is None


def test_field_comment_plain_attribute():
    assert field_comment_hint("Автор") == {"sourceAttribute": "Автор", "role": "value"}
    assert field_comment_hint("Data = Дата") == {"sourceAttribute": "Дата", "role": "value"}


def test_field_comment_guid_and_type_formulas():
    assert field_comment_hint("АвторГуид = Уникальный идентификатор(Автор)") == {
        "sourceAttribute": "Автор",
        "role": "guid",
        "expression": "Уникальный идентификатор(Автор)",
    }
    assert field_comment_hint("ДокументОснованиеТип = Полное имя метаданных(ДокументОснование)") == {
        "sourceAttribute": "ДокументОснование",
        "role": "typeName",
        "expression": "Полное имя метаданных(ДокументОснование)",
    }


def test_field_comment_service_and_unknown_formulas():
    assert field_comment_hint("extr_author = Метаданные.Очередь.Пользователь()") == {
        "role": "service",
        "expression": "Метаданные.Очередь.Пользователь()",
    }
    assert field_comment_hint("Сумма = Сумма * 2") == {"role": "expression", "expression": "Сумма * 2"}
    assert field_comment_hint("свободный текст без формулы") is None
    assert field_comment_hint(None) is None


class SourceGateway:
    def call(self, route, body):
        if route == "connections/tables":
            return [
                {"base": "public", "table": "doc_advance_report_other_expenses", "type": "table",
                 "comment": "Документ.АвансовыйОтчет.ПрочиеРасходы"},
                {"base": "public", "table": "misc", "type": "table", "comment": ""},
            ]
        return [
            {"name": "AvtorGuid", "type": "UUID", "nullable": True,
             "comment": "АвторГуид = Уникальный идентификатор(Автор)"},
            {"name": "id", "type": "Int", "nullable": False, "comment": ""},
        ]


def test_list_source_tables_adds_metadata_hint_and_keeps_comment():
    tables = InjectorService(SourceGateway()).list_source_tables("pg")
    assert tables[0]["comment"] == "Документ.АвансовыйОтчет.ПрочиеРасходы"
    assert tables[0]["metadataHint"] == {
        "object": "Документ.АвансовыйОтчет",
        "tabularSection": "ПрочиеРасходы",
    }
    assert "metadataHint" not in tables[1]


def test_describe_source_fields_adds_comment_hint():
    fields = InjectorService(SourceGateway()).describe_source_fields("pg", "public", "t")
    assert fields[0]["commentHint"]["sourceAttribute"] == "Автор"
    assert fields[0]["commentHint"]["role"] == "guid"
    assert "commentHint" not in fields[1]
