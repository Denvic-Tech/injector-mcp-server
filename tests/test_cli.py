from injector1c.infrastructure.settings import Settings
from injector1c.interface import cli


def test_stdio_is_default(monkeypatch):
    monkeypatch.setenv("INJECTOR1C_TRANSPORT", "stdio")
    calls = []
    monkeypatch.setattr(cli, "load_settings", lambda: Settings())
    monkeypatch.setattr(cli.mcp, "run", lambda **kwargs: calls.append(kwargs))
    cli.main()
    assert calls == [{"transport": "stdio"}]


def test_streamable_http_uses_environment_host_and_port(monkeypatch):
    calls = []
    monkeypatch.setattr(cli, "load_settings", lambda: Settings(
        transport="streamable-http", host="127.0.0.2", port=9002,
    ))
    monkeypatch.setattr(cli.mcp, "run", lambda **kwargs: calls.append(kwargs))
    try:
        cli.main()
        assert calls == [{"transport": "streamable-http"}]
        assert cli.mcp.settings.host == "127.0.0.2"
        assert cli.mcp.settings.port == 9002
    finally:
        cli.mcp.settings.host = "127.0.0.1"
        cli.mcp.settings.port = 8002


def test_settings_read_injector_environment(monkeypatch):
    monkeypatch.setenv("INJECTOR1C_BASE_URL", "https://1c.example.org/hs/injector-projects/v1")
    monkeypatch.setenv("INJECTOR1C_TIMEOUT", "15")
    settings = Settings()
    assert settings.base_url.endswith("/hs/injector-projects/v1")
    assert settings.timeout == 15
