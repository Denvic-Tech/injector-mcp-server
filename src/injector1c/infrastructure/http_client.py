"""Безопасный HTTP-клиент фиксированного JSON API Инжектора 1С."""
import base64
import json
from typing import Any
from urllib.parse import urlsplit

import requests
from requests import Response, Session

from ..domain.validation import validate_body
from .settings import Settings

# Тексты этих ответов формирует сам API Инжектора (проверка входа, поиск, конфликт),
# без данных источника и внутренних деталей; их можно показать агенту для исправления запроса.
CLIENT_ERROR_STATUSES = frozenset({404, 409, 422})
MAX_CODE_LENGTH = 100
MAX_MESSAGE_LENGTH = 500


class InjectorApiError(RuntimeError):
    """Ошибка без адресов, учётных данных и произвольного текста ответа 1С."""

    def __init__(self, message: str, *, status: int | None = None):
        super().__init__(message)
        self.status = status


class InjectorHttpClient:
    def __init__(self, settings: Settings, session: Session | None = None):
        self.settings = settings
        self._validate_url(settings.base_url)
        if not settings.username:
            raise ValueError("INJECTOR1C_USERNAME is required")
        self.session = session or requests.Session()
        # Прокси из окружения не должны незаметно менять получателя запросов.
        self.session.trust_env = False

    @staticmethod
    def _validate_url(url: str) -> None:
        parsed = urlsplit(url)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
            or parsed.path.rstrip("/").endswith("/hs/injector-projects/v1") is False
        ):
            raise ValueError("INJECTOR1C_BASE_URL must end with /hs/injector-projects/v1")

    def call(self, route: str, body: dict[str, Any]) -> dict[str, Any] | list[Any]:
        payload = validate_body(route, body)
        token = base64.b64encode(
            f"{self.settings.username}:{self.settings.password.get_secret_value()}".encode("utf-8")
        ).decode("ascii")
        try:
            response = self.session.post(
                f"{self.settings.base_url.rstrip('/')}/{route}",
                json=payload,
                headers={
                    "Accept": "application/json",
                    "Authorization": f"Basic {token}",
                },
                timeout=self.settings.timeout,
                allow_redirects=False,
            )
        except requests.RequestException as exc:
            raise InjectorApiError(
                f"Cannot connect to Injector 1C ({type(exc).__name__}); check the service and network"
            ) from None
        return self._decode(response)

    @staticmethod
    def _decode(response: Response) -> dict[str, Any] | list[Any]:
        if 300 <= response.status_code < 400:
            raise InjectorApiError("Injector 1C returned a redirect; it was not followed", status=502)
        try:
            result = response.json()
        except (ValueError, json.JSONDecodeError):
            if not 200 <= response.status_code < 300:
                raise InjectorApiError(
                    "Injector 1C request failed; check access and operation state", status=response.status_code,
                ) from None
            raise InjectorApiError("Injector 1C returned invalid JSON", status=502) from None
        if not isinstance(result, (dict, list)):
            raise InjectorApiError("Injector 1C returned an unexpected JSON value", status=502)
        if not 200 <= response.status_code < 300:
            raise InjectorApiError(
                InjectorHttpClient._error_message(response.status_code, result),
                status=response.status_code,
            )
        return result

    @staticmethod
    def _error_message(status: int, result: dict[str, Any] | list[Any]) -> str:
        """Собрать сообщение только из структурированных полей ответа, не HTML и не весь ответ.

        Формат API 1С: {"code": str, "error": str, "errorId": str}.
        Текст `error` выводится только для 404/409/422.
        """
        code = error_id = text = None
        if isinstance(result, dict):
            error = result.get("error")
            if isinstance(error, dict):
                # Вложенный формат {"error": {"code": ...}}: текст не выводится.
                code = error.get("code")
            else:
                code = result.get("code")
                text = error
            error_id = result.get("errorId")
        message = "Injector 1C request failed; check the request and operation state"
        code = InjectorHttpClient._safe_text(code, MAX_CODE_LENGTH)
        if code:
            message += f"; code={code}"
        text = InjectorHttpClient._safe_text(text, MAX_MESSAGE_LENGTH)
        if text and status in CLIENT_ERROR_STATUSES:
            message += f"; message={text}"
        error_id = InjectorHttpClient._safe_text(error_id, MAX_CODE_LENGTH)
        if error_id:
            message += f"; errorId={error_id}"
        return message

    @staticmethod
    def _safe_text(value: Any, limit: int) -> str | None:
        if not isinstance(value, str):
            return None
        value = " ".join(value.split())
        if not value:
            return None
        return value if len(value) <= limit else value[: limit - 1] + "…"
