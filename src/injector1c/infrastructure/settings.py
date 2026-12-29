"""Настройки процесса и подключения к HTTP-сервису 1С."""
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Iterator, Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE = Path(__file__).resolve().parents[3] / ".env"
_env_file_override: ContextVar[Path | None] = ContextVar("injector1c_env_file", default=None)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="INJECTOR1C_", env_file=ENV_FILE, extra="ignore",
    )

    base_url: str = ""
    username: str = ""
    password: SecretStr = SecretStr("")
    timeout: float = Field(default=60, gt=0, le=600)
    transport: Literal["stdio", "streamable-http"] = "stdio"
    host: str = "127.0.0.1"
    port: int = Field(default=8002, ge=1, le=65535)


@contextmanager
def override_env_file(path: Path | None) -> Iterator[None]:
    """Временно переопределить файл .env для текущего контекста выполнения (CLI)."""
    token = _env_file_override.set(path)
    try:
        yield
    finally:
        _env_file_override.reset(token)


def load_settings() -> Settings:
    path = _env_file_override.get()
    return Settings(_env_file=path) if path is not None else Settings()
