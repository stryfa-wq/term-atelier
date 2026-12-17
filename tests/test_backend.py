"""Backend tests: request shape, error guidance, mock behaviour."""

from __future__ import annotations

import json

import httpx
import pytest

from term_atelier.backends.base import BackendError, build_backend
from term_atelier.backends.mock import MockBackend
from term_atelier.backends.openai_compat import OpenAICompatBackend
from term_atelier.models import AppConfig, BackendSettings


def _backend() -> OpenAICompatBackend:
    return OpenAICompatBackend(
        base_url="http://localhost:11434/v1/",
        model="qwen2.5:14b",
        api_key="secret",
        timeout=5,
    )


def test_endpoint_and_headers_normalised():
    backend = _backend()
    assert backend.base_url == "http://localhost:11434/v1"
    assert backend._endpoint() == "http://localhost:11434/v1/chat/completions"
    assert backend._headers()["Authorization"] == "Bearer secret"


def test_complete_sends_openai_compatible_body(monkeypatch):
    captured: dict = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        captured.update(url=url, headers=headers, body=json, timeout=timeout)
        request = httpx.Request("POST", url)
        return httpx.Response(
            200,
            request=request,
            json={"choices": [{"message": {"role": "assistant", "content": "  Voucher  "}}]},
        )

    monkeypatch.setattr(httpx, "post", fake_post)
    text = _backend().complete([{"role": "user", "content": "凭证"}])
    assert text == "Voucher"
    assert captured["url"] == "http://localhost:11434/v1/chat/completions"
    assert captured["body"]["model"] == "qwen2.5:14b"
    assert captured["body"]["stream"] is False
    assert captured["body"]["messages"] == [{"role": "user", "content": "凭证"}]
    assert captured["headers"]["Authorization"] == "Bearer secret"


def test_connection_error_message_is_actionable(monkeypatch):
    def fail(*args, **kwargs):
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(httpx, "post", fail)
    with pytest.raises(BackendError) as info:
        _backend().complete([{"role": "user", "content": "x"}])
    message = str(info.value)
    assert "无法连接" in message
    assert "11434" in message


def test_http_errors_include_status_and_hint(monkeypatch):
    for status, hint in [(401, "API Key"), (404, "模型名"), (400, "chat 接口")]:
        def fake_post(url, headers=None, json=None, timeout=None, _status=status):
            return httpx.Response(_status, request=httpx.Request("POST", url), text="bad")

        monkeypatch.setattr(httpx, "post", fake_post)
        with pytest.raises(BackendError) as info:
            _backend().complete([{"role": "user", "content": "x"}])
        assert str(status) in str(info.value)
        assert hint in str(info.value)


def test_timeout_and_empty_content_raise_backend_error(monkeypatch):
    def timeout(*args, **kwargs):
        raise httpx.ReadTimeout("slow")

    monkeypatch.setattr(httpx, "post", timeout)
    with pytest.raises(BackendError) as info:
        _backend().complete([{"role": "user", "content": "x"}])
    assert "秒内没有响应" in str(info.value)

    def empty(url, headers=None, json=None, timeout=None):
        return httpx.Response(
            200, request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": "   "}}]},
        )

    monkeypatch.setattr(httpx, "post", empty)
    with pytest.raises(BackendError):
        _backend().complete([{"role": "user", "content": "x"}])


def test_unexpected_payload_raises_backend_error(monkeypatch):
    def weird(url, headers=None, json=None, timeout=None):
        return httpx.Response(200, request=httpx.Request("POST", url), text="<html>")

    monkeypatch.setattr(httpx, "post", weird)
    with pytest.raises(BackendError):
        _backend().complete([{"role": "user", "content": "x"}])


def test_list_models(monkeypatch):
    def fake_get(url, headers=None, timeout=None):
        return httpx.Response(
            200, request=httpx.Request("GET", url),
            json={"data": [{"id": "qwen2.5:14b"}, {"id": "llama3.1:8b"}]},
        )

    monkeypatch.setattr(httpx, "get", fake_get)
    assert _backend().list_models() == ["qwen2.5:14b", "llama3.1:8b"]


def test_build_backend_respects_settings():
    assert isinstance(
        build_backend(BackendSettings(backend="mock")), MockBackend
    )
    built = build_backend(
        BackendSettings(backend="openai", base_url="http://x/v1", model="m")
    )
    assert isinstance(built, OpenAICompatBackend)
    assert built.model == "m"
    assert isinstance(AppConfig().backend, BackendSettings)


def test_mock_backend_replaces_known_terms_and_marks_demo():
    class T:
        source_term = "成本中心"
        target_term = "Cost Center"
        target_lang = "en"

    backend = MockBackend()
    output = backend.complete(
        [{"role": "user", "content": "请检查成本中心"}],
        source_text="请检查成本中心", target_lang="en", term_hits=[T()],
    )
    assert "Cost Center" in output
    assert "Please check" in output
    untranslated = backend.complete(
        [{"role": "user", "content": "未知词汇"}],
        source_text="未知词汇", target_lang="en", term_hits=[],
    )
    assert "演示" in untranslated
    de = backend.complete(
        [{"role": "user", "content": "请检查成本中心"}],
        source_text="请检查成本中心", target_lang="de", term_hits=[],
    )
    assert "demo: de" in de
