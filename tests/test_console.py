"""Проверки CLI injector1c без запуска MCP-сервера и обращения к 1С."""
import asyncio
import io
import json

import pytest

from injector1c import __version__
from injector1c.application.use_cases import InjectorService
from injector1c.infrastructure import settings as settings_module
from injector1c.infrastructure.http_client import InjectorApiError
from injector1c.interface import console, tools


class RecordingGateway:
    def __init__(self, result=None):
        self.calls = []
        self.result = {"ok": True} if result is None else result

    def call(self, route, body):
        self.calls.append((route, body))
        return self.result


def test_cli_exposes_public_tools_and_schema(capsys):
    registered = asyncio.run(tools.mcp.list_tools())
    assert set(console.commands) == {tool.name for tool in registered}
    for tool in registered:
        command = console.commands[tool.name]
        assert set(command.arguments.model_fields) == set(tool.inputSchema["properties"])
        assert command.write == (tool.annotations.destructiveHint is True)
    assert console.main(["--exec", "--schema"]) == 0
    schema = json.loads(capsys.readouterr().out)
    assert schema["required"] == ["projectName"]
    assert schema["additionalProperties"] is False


def test_cli_offline_health_version_and_guide(monkeypatch, capsys):
    monkeypatch.setattr(tools, "service", lambda: pytest.fail("1C must not be called"))

    assert console.main(["health", "--json"]) == 0
    health = json.loads(capsys.readouterr().out)
    assert health == {"status": "ok", "server": "injector1c", "version": __version__}

    assert console.main(["--guide"]) == 0
    guide = capsys.readouterr().out
    assert "Типичные ошибки API" in guide
    assert "Отмечаем в СУБД все прочитанные строки" in guide
    assert "набор всех измерений" in guide.lower()

    with pytest.raises(SystemExit) as exc:
        console.main(["--version"])
    assert exc.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_cli_kebab_flags_and_exec_alias(monkeypatch, capsys):
    gateway = RecordingGateway({"taskId": "task-42"})
    monkeypatch.setattr(tools, "service", lambda: InjectorService(gateway))

    assert console.main(["preview_project_import", "--project-name", "Контрагенты", "--read-limit", "25", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"taskId": "task-42"}

    assert console.main(["--exec", "--project-name", "Контрагенты", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"taskId": "task-42"}

    assert gateway.calls == [
        ("projects/import/preview", {"projectName": "Контрагенты", "readLimit": 25}),
        ("projects/import/start", {"projectName": "Контрагенты"}),
    ]


def test_cli_definition_from_stdin_and_flag_preserves_partial_update(monkeypatch, capsys):
    gateway = RecordingGateway({"updated": True})
    monkeypatch.setattr(tools, "service", lambda: InjectorService(gateway))

    stdin_payload = {
        "definition": {
            "projectName": "Контрагенты",
            "reading": {"readMode": "readMark", "readMark": "ReadDate", "createReadMark": True},
        },
    }
    source = io.BytesIO(json.dumps(stdin_payload, ensure_ascii=False).encode("utf-8-sig"))
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(source))
    assert console.main(["update_project", "--input", "-", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"updated": True}

    queue_json = json.dumps({"name": "Ночная", "projects": ["Контрагенты"], "stopOnError": False}, ensure_ascii=False)
    assert console.main(["save_import_queue", "--definition", queue_json, "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"updated": True}

    assert gateway.calls == [
        (
            "projects/update",
            {
                "definition": {
                    "projectName": "Контрагенты",
                    "reading": {
                        "readMode": "readMark",
                        "readMark": "ReadDate",
                        "processedMark": "",
                        "timestampField": "",
                        "createReadMark": True,
                    },
                },
            },
        ),
        (
            "queues/create",
            {"definition": {"name": "Ночная", "projects": ["Контрагенты"], "stopOnError": False}},
        ),
    ]


@pytest.mark.parametrize(
    "data",
    [
        '{"unknown": "private-value"}',
        '{"projectName": "private-value", "projectName": "another"}',
        "[]",
        "invalid",
        '{"projectName": 123}',
    ],
)
def test_cli_rejects_bad_input_without_leaking_values(data, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(tools, "service", lambda: pytest.fail("unexpected service call"))
    path = tmp_path / "request.json"
    path.write_text(data, encoding="utf-8")

    assert console.main(["verify_project", "--input", str(path)]) == 2
    output = capsys.readouterr()
    assert not output.out
    assert "private-value" not in output.err
    assert json.loads(output.err)["error"]


def test_cli_rejects_duplicate_flags_overlap_and_bad_integers(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(tools, "service", lambda: pytest.fail("unexpected service call"))

    with pytest.raises(SystemExit) as exc:
        console.main(["--exec", "--project-name", "secret-one", "--project-name", "secret-two"])
    assert exc.value.code == 2
    err = capsys.readouterr().err
    assert "secret-one" not in err and "secret-two" not in err
    assert json.loads(err)["error"]

    input_file = tmp_path / "args.json"
    input_file.write_text('{"projectName": "P"}', encoding="utf-8")
    assert console.main(["verify_project", "--input", str(input_file), "--project-name", "P"]) == 2
    assert json.loads(capsys.readouterr().err)["error"]

    for bad_int in ("true", "1.5", "abc"):
        assert console.main(["preview_project_import", "--project-name", "P", "--read-limit", bad_int]) == 2
        assert json.loads(capsys.readouterr().err)["error"]


def test_cli_env_file_override_and_error_codes(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("INJECTOR1C_BASE_URL", raising=False)
    monkeypatch.delenv("INJECTOR1C_TIMEOUT", raising=False)

    missing = tmp_path / "missing.env"
    assert console.main(["readiness", "--env-file", str(missing)]) == 2
    assert json.loads(capsys.readouterr().err)["error"]

    env_file = tmp_path / "custom.env"
    env_file.write_text(
        "INJECTOR1C_BASE_URL=https://1c.test/base/hs/injector-projects/v1\nINJECTOR1C_TIMEOUT=19\n",
        encoding="utf-8",
    )
    captured = {}

    def fake_service():
        loaded = settings_module.load_settings()
        captured["base_url"] = loaded.base_url
        captured["timeout"] = loaded.timeout
        return InjectorService(RecordingGateway({"ready": True}))

    monkeypatch.setattr(tools, "service", fake_service)
    assert console.main(["readiness", "--env-file", str(env_file), "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"ready": True}
    assert captured == {
        "base_url": "https://1c.test/base/hs/injector-projects/v1",
        "timeout": 19.0,
    }
    assert settings_module._env_file_override.get() is None

    class FailingService:
        def readiness(self):
            raise InjectorApiError("HTTP 503")

    monkeypatch.setattr(tools, "service", FailingService)
    assert console.main(["readiness", "--env-file", str(env_file)]) == 1
    output = capsys.readouterr()
    assert not output.out
    assert json.loads(output.err)["error"] == "HTTP 503"
    assert settings_module._env_file_override.get() is None


def test_cli_redacts_nested_unknown_keys_bad_settings_and_deep_json(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(tools, "service", lambda: pytest.fail("unexpected service call"))

    nested = json.dumps({"projectName": "P", "privateKey": "secretVal"}, ensure_ascii=False)
    assert console.main(["update_project", "--definition", nested]) == 2
    err = capsys.readouterr().err
    assert "privateKey" not in err and "secretVal" not in err
    assert json.loads(err)["error"] == "definition: extra_forbidden"

    stdin_data = json.dumps({"definition": {"projectName": "P", "privateKey": "secretVal"}})
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(stdin_data.encode("utf-8"))))
    assert console.main(["update_project", "--input", "-"]) == 2
    err = capsys.readouterr().err
    assert "privateKey" not in err and "secretVal" not in err
    assert json.loads(err)["error"] == "definition: extra_forbidden"

    deep = "[" * 2000 + "]" * 2000
    deep_file = tmp_path / "deep.json"
    deep_file.write_text(deep, encoding="utf-8")
    assert console.main(["update_project", "--input", str(deep_file)]) == 2
    assert json.loads(capsys.readouterr().err)["error"]
    assert console.main(["update_project", "--definition", deep]) == 2
    assert json.loads(capsys.readouterr().err)["error"]

    bad_env = tmp_path / "bad.env"
    bad_env.write_text("INJECTOR1C_TIMEOUT=privateTimeoutSecret\n", encoding="utf-8")
    monkeypatch.delenv("INJECTOR1C_TIMEOUT", raising=False)
    monkeypatch.setattr(tools, "service", lambda: InjectorService(RecordingGateway()) if settings_module.load_settings() else None)
    assert console.main(["readiness", "--env-file", str(bad_env)]) == 1
    err = capsys.readouterr().err
    assert "privateTimeoutSecret" not in err
    assert json.loads(err)["error"]
