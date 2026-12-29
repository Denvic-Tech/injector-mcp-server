"""Запуск MCP по stdio или Streamable HTTP."""
from ..infrastructure.settings import load_settings
from .tools import mcp


def main() -> None:
    settings = load_settings()
    if settings.transport == "stdio":
        mcp.run(transport="stdio")
    else:
        mcp.settings.host = settings.host
        mcp.settings.port = settings.port
        mcp.run(transport="streamable-http")


if __name__ == "__main__":
    main()
