import base64
import json

import pytest
import requests
from pydantic import SecretStr

from injector1c.infrastructure.http_client import InjectorApiError, InjectorHttpClient
from injector1c.infrastructure.settings import Settings

BASE_URL = "https://1c.example.org/base/hs/injector-projects/v1"


class FakeResponse:
    def __init__(self, status=200, value=None, error=None):
        self.status_code = status
        self.value = value
        self.error = error

    def json(self):
        if self.error:
            raise self.error
        return self.value


class FakeSession:
    def __init__(self, response=None, exception=None):
        self.response = response or FakeResponse(value={"ok": True})
        self.exception = exception
        self.trust_env = True
        self.calls = []

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if self.exception:
            raise self.exception
        return self.response


def settings():
    return Settings(
        base_url=BASE_URL,
        username="service",
        password=SecretStr("top-secret"),
        timeout=12.5,
    )


def test_post_uses_fixed_url_basic_auth_timeout_and_no_redirects():
    session = FakeSession()
    client = InjectorHttpClient(settings(), session)
    assert client.call("service/readiness", {}) == {"ok": True}
    url, request = session.calls[0]
    assert url == BASE_URL + "/service/readiness"
    assert request["json"] == {}
    expected_auth = base64.b64encode(b"service:top-secret").decode("ascii")
    assert request["headers"]["Authorization"] == f"Basic {expected_auth}"
    assert request["timeout"] == 12.5
    assert request["allow_redirects"] is False
    assert session.trust_env is False


def test_post_encodes_cyrillic_username_as_utf8_basic_auth():
    session = FakeSession()
    current = settings()
    current.username = "Администратор (ФедоровБМ)"
    current.password = SecretStr("пароль")
    InjectorHttpClient(current, session).call("service/readiness", {})
    _, request = session.calls[0]
    expected_auth = base64.b64encode("Администратор (ФедоровБМ):пароль".encode("utf-8")).decode("ascii")
    assert request["headers"]["Authorization"] == f"Basic {expected_auth}"


def test_request_body_is_validated_before_http():
    session = FakeSession()
    client = InjectorHttpClient(settings(), session)
    with pytest.raises(ValueError, match="Unsupported"):
        client.call("projects/delete", {})
    assert session.calls == []


def test_redirect_is_not_followed():
    session = FakeSession(FakeResponse(status=302, value={"url": "secret"}))
    with pytest.raises(InjectorApiError, match="not followed") as error:
        InjectorHttpClient(settings(), session).call("projects/list", {})
    assert error.value.status == 502
    assert "secret" not in str(error.value)


def test_network_error_does_not_leak_credentials():
    session = FakeSession(exception=requests.ConnectionError("top-secret in internal message"))
    with pytest.raises(InjectorApiError) as error:
        InjectorHttpClient(settings(), session).call("projects/list", {})
    assert "top-secret" not in str(error.value)
    assert "ConnectionError" in str(error.value)


def test_http_error_is_safe_and_keeps_structured_code():
    session = FakeSession(FakeResponse(status=403, value={
        "error": {"code": "ACCESS_DENIED", "message": "sensitive details"},
    }))
    with pytest.raises(InjectorApiError) as error:
        InjectorHttpClient(settings(), session).call("projects/list", {})
    assert error.value.status == 403
    assert "ACCESS_DENIED" in str(error.value)
    assert "sensitive details" not in str(error.value)


# Формат ответа об ошибке функции Ошибка() модуля Инжектор_ПроектыAPI: code, error, errorId.
def injector_error(code, text, error_id="5f0c1c8e-0000-4000-8000-000000000001"):
    return {"code": code, "error": text, "errorId": error_id}


@pytest.mark.parametrize("status,code", [
    (404, "NOT_FOUND"), (409, "CONFLICT"), (422, "VALIDATION_ERROR"),
])
def test_injector_client_error_keeps_code_message_and_error_id(status, code):
    session = FakeSession(FakeResponse(status=status, value=injector_error(
        code, "Unknown source column  Kontragent\n",
    )))
    with pytest.raises(InjectorApiError) as error:
        InjectorHttpClient(settings(), session).call("projects/list", {})
    text = str(error.value)
    assert error.value.status == status
    assert f"code={code}" in text
    assert "message=Unknown source column Kontragent" in text
    assert "errorId=5f0c1c8e-0000-4000-8000-000000000001" in text


@pytest.mark.parametrize("status,code", [(500, "INTERNAL_ERROR"), (502, "SOURCE_ERROR")])
def test_injector_server_error_hides_message_but_keeps_code_and_error_id(status, code):
    session = FakeSession(FakeResponse(status=status, value=injector_error(
        code, "driver details: host=db01 password=x",
    )))
    with pytest.raises(InjectorApiError) as error:
        InjectorHttpClient(settings(), session).call("projects/list", {})
    text = str(error.value)
    assert f"code={code}" in text
    assert "errorId=" in text
    assert "driver details" not in text


def test_injector_error_message_is_truncated():
    session = FakeSession(FakeResponse(status=422, value=injector_error(
        "VALIDATION_ERROR", "x" * 5000,
    )))
    with pytest.raises(InjectorApiError) as error:
        InjectorHttpClient(settings(), session).call("projects/list", {})
    assert len(str(error.value)) < 800


def test_invalid_success_json_is_gateway_error():
    session = FakeSession(FakeResponse(error=json.JSONDecodeError("bad", "", 0)))
    with pytest.raises(InjectorApiError, match="invalid JSON") as error:
        InjectorHttpClient(settings(), session).call("projects/list", {})
    assert error.value.status == 502


def test_non_json_http_error_does_not_expose_body():
    session = FakeSession(FakeResponse(status=503, error=ValueError("html")))
    with pytest.raises(InjectorApiError) as error:
        InjectorHttpClient(settings(), session).call("projects/list", {})
    assert error.value.status == 503
    assert "html" not in str(error.value)


def test_scalar_json_is_rejected():
    session = FakeSession(FakeResponse(value="not-an-object"))
    with pytest.raises(InjectorApiError, match="unexpected JSON"):
        InjectorHttpClient(settings(), session).call("projects/list", {})


@pytest.mark.parametrize("url", [
    "https://1c.example.org/base/hs/other/v1",
    "https://user:password@1c.example.org/base/hs/injector-projects/v1",
    "file:///base/hs/injector-projects/v1",
    "https://1c.example.org/base/hs/injector-projects/v1?x=1",
])
def test_invalid_base_url_is_rejected(url):
    current = settings()
    current.base_url = url
    with pytest.raises(ValueError):
        InjectorHttpClient(current, FakeSession())


def test_username_is_required():
    current = settings()
    current.username = ""
    with pytest.raises(ValueError, match="USERNAME"):
        InjectorHttpClient(current, FakeSession())
