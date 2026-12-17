"""Routing tests: local auto-detection, cloud fallback, split routing, failover."""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from term_atelier.backends.base import BackendError
from term_atelier.backends.router import RouterBackend
from term_atelier.models import AppConfig, BackendSettings, RoutingSettings
from term_atelier.web import create_app

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _local_get(model_id: str = "qwen2.5:7b"):
    def fake_get(url, headers=None, timeout=None):
        return httpx.Response(
            200, request=httpx.Request("GET", url),
            json={"data": [{"id": model_id}]},
        )
    return fake_get


def _no_local_get(url, headers=None, timeout=None):
    raise httpx.ConnectError("refused")


def _config(backend="auto", mode="auto", cloud_key="sk-test"):
    return AppConfig(
        backend=BackendSettings(
            backend=backend,  # type: ignore[arg-type]
            base_url="http://localhost:11434/v1",
            model="qwen2.5:7b",
            cloud_base_url="https://api.deepseek.com/v1",
            cloud_api_key=cloud_key,
            cloud_model="deepseek-chat",
        ),
        routing=RoutingSettings(mode=mode),  # type: ignore[arg-type]
    )


def test_auto_mode_detects_local_and_prefers_it(monkeypatch):
    monkeypatch.setattr(httpx, "get", _local_get())
    router = RouterBackend(_config())
    router.refresh()
    status = router.status()
    assert status["local"]["reachable"] is True
    assert status["local"]["models"] == ["qwen2.5:7b"]
    assert "11434" in status["local"]["base_url"]
    assert router.model == "qwen2.5:7b"


def test_probe_accepts_nonstandard_models_response(monkeypatch):
    """Some llama.cpp builds return {"models":[{"name": ...}]}."""
    def fake_get(url, headers=None, timeout=None):
        return httpx.Response(
            200, request=httpx.Request("GET", url),
            json={"models": [{"name": "/models/qwen.gguf"}]},
        )
    monkeypatch.setattr(httpx, "get", fake_get)
    router = RouterBackend(_config())
    models, error = router._probe("http://localhost:8081/v1")
    assert error is None and models == ["/models/qwen.gguf"]


def test_default_candidates_include_common_llamacpp_ports():
    from term_atelier.models import RoutingSettings
    candidates = RoutingSettings().local_candidates
    assert any("8082" in c for c in candidates)
    assert any("8081" in c for c in candidates)


def test_auto_mode_falls_back_to_cloud_when_no_local(monkeypatch):
    monkeypatch.setattr(httpx, "get", _no_local_get)
    router = RouterBackend(_config())
    router.refresh()
    status = router.status()
    assert status["local"]["reachable"] is False
    assert status["cloud"]["configured"] is True
    captured: dict = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        captured.update(url=url, headers=headers)
        return httpx.Response(
            200, request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": "cloud answer"}}]},
        )

    monkeypatch.setattr(httpx, "post", fake_post)
    result = router.complete([{"role": "user", "content": "hi"}], role="auto")
    assert result == "cloud answer"
    assert "deepseek" in captured["url"]
    assert router.last_used.startswith("cloud:")


def test_split_role_routing_draft_local_review_cloud(monkeypatch):
    monkeypatch.setattr(httpx, "get", _local_get())
    router = RouterBackend(_config())
    router.refresh()
    calls: list[str] = []

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append(url)
        return httpx.Response(
            200, request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": "ok"}}]},
        )

    monkeypatch.setattr(httpx, "post", fake_post)
    router.complete([{"role": "user", "content": "x"}], role="local")
    router.complete([{"role": "user", "content": "y"}], role="cloud")
    assert "11434" in calls[0]        # draft -> local
    assert "deepseek" in calls[1]     # review -> cloud


def test_failover_switches_when_primary_fails(monkeypatch):
    monkeypatch.setattr(httpx, "get", _local_get())
    router = RouterBackend(_config())
    router.refresh()
    calls: list[str] = []

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append(url)
        if "11434" in url:
            raise httpx.ConnectError("local died")
        return httpx.Response(
            200, request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": "recovered"}}]},
        )

    monkeypatch.setattr(httpx, "post", fake_post)
    result = router.complete([{"role": "user", "content": "x"}], role="local")
    assert result == "recovered"
    assert len(calls) == 2
    assert "故障转移" in router.last_used


def test_local_only_mode_reports_clear_error(monkeypatch):
    monkeypatch.setattr(httpx, "get", _no_local_get)
    router = RouterBackend(_config(mode="local"))
    router.refresh()
    with pytest.raises(BackendError) as info:
        router.complete([{"role": "user", "content": "x"}])
    assert "仅本地" in str(info.value)


def test_cloud_only_mode_without_key_reports_clear_error(monkeypatch):
    monkeypatch.setattr(httpx, "get", _local_get())
    router = RouterBackend(_config(mode="cloud", cloud_key=""))
    with pytest.raises(BackendError) as info:
        router.complete([{"role": "user", "content": "x"}])
    assert "API Key" in str(info.value)


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    plugin_root = tmp_path / "plugins"
    shutil.copytree(PROJECT_ROOT / "plugins", plugin_root)
    return TestClient(create_app(tmp_path / "data", plugin_root))


def test_status_and_refresh_endpoints(client: TestClient):
    status = client.get("/api/backend/status").json()
    assert "mode" in status and "local" in status and "cloud" in status
    refreshed = client.post("/api/backend/refresh").json()
    assert "local" in refreshed


def test_settings_accept_auto_mode_and_cloud_fields(client: TestClient):
    response = client.put(
        "/api/settings",
        json={
            "backend": {
                "backend": "auto",
                "cloud_base_url": "https://api.deepseek.com/v1",
                "cloud_api_key": "sk-abc",
                "cloud_model": "deepseek-chat",
            },
            "routing": {"mode": "auto", "draft_local": True, "review_cloud": True, "failover": True},
        },
    )
    assert response.status_code == 200
    config = response.json()["config"]
    assert config["backend"]["backend"] == "auto"
    assert config["backend"]["cloud_api_key"] == "sk-abc"
    assert config["routing"]["mode"] == "auto"
    # The active backend is the router now.
    status = client.get("/api/backend/status").json()
    assert status["mode"] == "auto"


def test_test_endpoint_auto_mode_reports_detection(monkeypatch, client: TestClient):
    monkeypatch.setattr(httpx, "get", _local_get("llama3"))
    result = client.post("/api/settings/test", json={"backend": "auto"}).json()
    assert result["ok"] is True
    assert "llama3" in result["message"]
