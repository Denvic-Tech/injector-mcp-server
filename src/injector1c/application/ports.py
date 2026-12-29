"""Порт доступа к опубликованному API Инжектора 1С."""
from typing import Any, Protocol


class InjectorGateway(Protocol):
    def call(self, route: str, body: dict[str, Any]) -> dict[str, Any] | list[Any]: ...
