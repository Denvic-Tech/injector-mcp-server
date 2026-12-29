"""Консольная точка входа injector1c.

При импорте tools регистрирует общие обработчики MCP. Консоль строит из их
Pydantic-моделей подкоманды argparse, проверяет аргументы, вызывает один
обработчик в текущем потоке и завершает процесс без запуска сервера MCP.
"""
import argparse
import inspect
import json
import re
import sys
from pathlib import Path

from mcp.server.fastmcp.exceptions import ToolError
from pydantic import BaseModel, ValidationError

from .. import __version__
from ..infrastructure.settings import override_env_file
from .tools import Command, commands, format_validation_error, project_building_guide


class InputError(Exception):
    """Ошибка параметров команды без утечки содержимого входных данных."""


def _flag_name(field_name: str) -> str:
    """Преобразовать имя параметра (camelCase или snake_case) в --kebab-case."""
    kebab = re.sub(r"(?<!^)(?=[A-Z])", "-", field_name.replace("_", "-")).lower()
    return f"--{kebab}"


def _unique_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """Проверить пары до сборки словаря, пока json.loads ещё видит повторы ключей."""
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise InputError("Повторяющийся ключ в JSON")
        result[key] = value
    return result


def _read_input(source: str) -> dict[str, object]:
    """Прочитать аргументы из файла или stdin (имя «-»).

    Читаем байты, чтобы кодировка консоли Windows не искажала имена полей.
    utf-8-sig принимает файлы с BOM и обычный UTF-8.
    """
    try:
        raw = sys.stdin.buffer.read() if source == "-" else Path(source).read_bytes()
        value = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_keys)
    except (OSError, ValueError, RecursionError):
        raise InputError("Ожидается доступный файл или stdin с JSON в UTF-8") from None
    if not isinstance(value, dict):
        raise InputError("Входной JSON должен содержать объект аргументов")
    return value


class _SingleValue(argparse.Action):
    """Повторный флаг не должен незаметно заменить проект, подключение или задачу."""

    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest, None) is not None:
            raise argparse.ArgumentError(self, "параметр передан дважды")
        setattr(namespace, self.dest, values)


class _SafeArgumentParser(argparse.ArgumentParser):
    """Parser без вывода сырых значений аргументов в stderr."""

    def error(self, message: str):
        _error(2, "Некорректные аргументы командной строки. Проверьте --help")
        self.exit(2)


def _parser() -> argparse.ArgumentParser:
    """Построить подкоманды из реестра и добавить общие параметры консоли.

    Обязательность проверяет Pydantic-модель после объединения флагов с --input.
    SUPPRESS отличает пропущенный флаг от явно переданного значения.
    """
    parser = _SafeArgumentParser(
        prog="injector1c",
        allow_abbrev=False,
        description="Инжектор 1С. Справка по команде: injector1c ИМЯ --help",
        epilog=(
            "Правила сборки проектов: injector1c --guide. "
            "JSON-схема команды: injector1c ИМЯ --schema. "
            "Для запуска импорта используйте start_project_import или --exec."
        ),
    )
    parser.add_argument("--version", action="version", version=__version__)
    group = parser.add_subparsers(dest="command", required=True, metavar="команда")
    for name, command in sorted(commands.items()):
        description = inspect.getdoc(command.handler) or name
        label = "[запись] " if command.write else ""
        sub = group.add_parser(
            name,
            allow_abbrev=False,
            help=label + description.splitlines()[0],
            description=label + description,
        )
        sub.add_argument(
            "--schema",
            action="store_true",
            help="Показать JSON Schema аргументов и выйти",
        )
        sub.add_argument(
            "--json",
            action="store_true",
            help="Компактный JSON для автоматизации",
        )
        sub.add_argument(
            "--input",
            action=_SingleValue,
            metavar="ФАЙЛ",
            help="Объект аргументов JSON, - для stdin",
        )
        sub.add_argument(
            "--env-file",
            action=_SingleValue,
            type=Path,
            help="Файл настроек .env",
        )
        for key, field in command.arguments.model_fields.items():
            option = _flag_name(key)
            hint = "обязательный" if field.is_required() else "необязательный"
            if field.annotation is bool:
                sub.add_argument(
                    option,
                    dest=key,
                    action=argparse.BooleanOptionalAction,
                    default=argparse.SUPPRESS,
                    help=hint,
                )
            else:
                sub.add_argument(
                    option,
                    dest=key,
                    action=_SingleValue,
                    default=argparse.SUPPRESS,
                    help=hint,
                )
    return parser


def _parse_flag_value(name: str, annotation: object, value: object) -> object:
    """Преобразовать строковое значение флага в тип, ожидаемый Pydantic-моделью."""
    if not isinstance(value, str) or annotation in (str, str | None):
        return value
    if annotation in (int, int | None):
        if not re.fullmatch(r"[+-]?\d+", value.strip()):
            raise InputError(f"Параметр {name} требует целое число. Проверьте --schema")
        return int(value)
    try:
        parsed = json.loads(value, object_pairs_hook=_unique_keys)
    except (ValueError, RecursionError):
        raise InputError(f"Параметр {name} требует значение JSON. Проверьте --schema") from None
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        if not isinstance(parsed, dict):
            raise InputError(f"Параметр {name} требует объект JSON. Проверьте --schema")
    return parsed


def _arguments(command: Command, args: argparse.Namespace) -> dict[str, object]:
    """Объединить JSON из --input и флаги без переопределения и проверить модель."""
    payload = _read_input(args.input) if args.input is not None else {}
    fields = command.arguments.model_fields
    if payload.keys() - fields.keys():
        raise InputError("Неизвестный параметр в JSON. Проверьте --schema")
    for name, field in fields.items():
        if not hasattr(args, name):
            continue
        if name in payload:
            raise InputError(f"Параметр {name} передан дважды")
        payload[name] = _parse_flag_value(name, field.annotation, getattr(args, name))
    try:
        validated = command.arguments.model_validate(payload)
    except ValidationError as exc:
        raise InputError(format_validation_error(exc)) from None
    # Сохраняем вложенные Pydantic-модели без рекурсивного model_dump, чтобы
    # _as_dict() в tools.py работал идентично вызову через FastMCP.
    return {name: getattr(validated, name) for name in fields}


def _error(code: int, message: str) -> int:
    """Отправить диагностическое сообщение в stderr, оставив stdout для результата."""
    print(json.dumps({"error": message}, ensure_ascii=False), file=sys.stderr)
    return code


def main(argv: list[str] | None = None) -> int:
    """Выполнить один вызов CLI или вывести схему/справочник без обращения к 1С.

    Коды возврата: 0 — успех, 1 — ошибка выполнения/API, 2 — ошибка ввода.
    """
    if argv is None:
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8")
    args = list(sys.argv[1:] if argv is None else argv)
    if args == ["--guide"]:
        try:
            print(project_building_guide())
        except OSError:
            return _error(1, "Не удалось прочитать справочник сборки проектов")
        return 0
    if args[:1] == ["--exec"]:
        args[0] = "start_project_import"
    options = _parser().parse_args(args)
    command = commands[options.command]
    if options.schema:
        result: object = {
            **command.arguments.model_json_schema(by_alias=True),
            "additionalProperties": False,
        }
    else:
        try:
            arguments = _arguments(command, options)
            env_file = options.env_file
            if env_file is not None:
                if not env_file.is_file():
                    raise InputError("Файл настроек не найден")
                env_file = env_file.resolve()
            with override_env_file(env_file):
                result = command.handler(**arguments)
        except InputError as exc:
            return _error(2, str(exc))
        except ToolError as exc:
            return _error(1, str(exc))
        except (ValueError, OSError):
            return _error(1, "Проверьте параметры и настройки подключения")
    print(json.dumps(result, ensure_ascii=False, indent=None if options.json else 2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
