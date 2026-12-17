"""Plugin marketplace and editing tests."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from term_atelier.web import create_app

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    plugin_root = tmp_path / "plugins"
    shutil.copytree(PROJECT_ROOT / "plugins", plugin_root)
    return TestClient(create_app(tmp_path / "data", plugin_root))


def test_marketplace_lists_installable_packs(client: TestClient):
    market = client.get("/api/marketplace").json()["plugins"]
    ids = {item["id"] for item in market}
    assert {
        "country-fr-erp", "country-it-erp", "country-pt-erp", "country-ru-erp",
        "country-ko-erp", "country-ar-erp", "industry-finance-en",
        "industry-manufacturing-en",
    } <= ids
    fr = next(item for item in market if item["id"] == "country-fr-erp")
    assert fr["installed"] is False
    assert fr["term_count"] > 0
    assert any("Centre de coûts" in json.dumps(t, ensure_ascii=False) for t in fr["terms"])


def test_plugin_view_js_has_no_undefined_root():
    """Regression: renderPlugins referenced `root` before defining it."""
    js = (PROJECT_ROOT / "term_atelier" / "static" / "app.js").read_text(encoding="utf-8")
    fn_start = js.index("  async function renderPlugins() {")
    fn_end = js.index("  // ================================================================= settings", fn_start)
    fn = js[fn_start:fn_end]
    assert "const root = state.plugins.plugin_root;" in fn
    assert "查看 / 编辑" in fn and "openPluginEditor" in fn


def test_marketplace_install_makes_plugin_available(client: TestClient):
    installed = client.post("/api/marketplace/install/country-fr-erp")
    assert installed.status_code == 200
    detail = installed.json()["plugin"]
    assert detail["id"] == "country-fr-erp"
    assert any(term["target_term"] == "Centre de coûts" for term in detail["terms"])

    # Now visible in installed plugins and in the marketplace as installed.
    plugins = {p["id"] for p in client.get("/api/plugins").json()["plugins"]}
    assert "country-fr-erp" in plugins
    market = {p["id"]: p for p in client.get("/api/marketplace").json()["plugins"]}
    assert market["country-fr-erp"]["installed"] is True
    assert client.post("/api/marketplace/install/nope").status_code == 404


def test_plugin_detail_returns_full_terms_and_personas(client: TestClient):
    detail = client.get("/api/plugins/country-de-erp/detail").json()
    assert detail["id"] == "country-de-erp"
    assert any(t["target_term"] == "Kostenstelle" for t in detail["terms"])
    assert any(p["name"] == "德语 ERP 顾问" for p in detail["personas"])
    assert client.get("/api/plugins/nope/detail").status_code == 404


def test_create_edit_delete_plugin_round_trip(client: TestClient):
    created = client.post(
        "/api/plugins/create",
        json={
            "id": "my-pack",
            "name": "我的术语包",
            "version": "0.1.0",
            "description": "测试",
            "source_langs": ["zh"],
            "target_langs": ["fr"],
            "terms": [
                {"source_term": "凭证", "target_term": "Pièce", "source_lang": "zh", "target_lang": "fr"}
            ],
            "personas": [],
        },
    )
    assert created.status_code == 200
    assert created.json()["plugin"]["name"] == "我的术语包"

    # It is installed and enabled by default after creation.
    plugins = {p["id"]: p for p in client.get("/api/plugins").json()["plugins"]}
    assert plugins["my-pack"]["enabled"] is True

    # Edit it: change name and terms.
    edited = client.put(
        "/api/plugins/my-pack",
        json={
            "id": "my-pack",
            "name": "我的术语包 v2",
            "version": "0.2.0",
            "source_langs": ["zh"],
            "target_langs": ["fr"],
            "terms": [
                {"source_term": "成本中心", "target_term": "Centre", "source_lang": "zh", "target_lang": "fr"}
            ],
            "personas": [],
        },
    )
    assert edited.status_code == 200
    assert edited.json()["plugin"]["name"] == "我的术语包 v2"
    detail = client.get("/api/plugins/my-pack/detail").json()
    assert detail["terms"][0]["source_term"] == "成本中心"
    assert client.get("/api/plugins/my-pack/detail").json()["version"] == "0.2.0"

    assert client.delete("/api/plugins/my-pack").json()["ok"] is True
    assert client.get("/api/plugins/my-pack/detail").status_code == 404


def test_create_rejects_unsafe_id(client: TestClient):
    response = client.post("/api/plugins/create", json={"id": "../escape", "name": "bad"})
    # Unsafe characters are sanitised into a safe folder name, not rejected.
    assert response.status_code == 200
    assert response.json()["plugin"]["id"] == "escape"


def test_created_plugin_is_used_in_translation(client: TestClient):
    client.post(
        "/api/plugins/create",
        json={
            "id": "custom-fr",
            "name": "Custom FR",
            "source_langs": ["zh"],
            "target_langs": ["fr"],
            "prompt": "Use formal French.",
            "terms": [
                {"source_term": "成本中心", "target_term": "Centre de coûts", "source_lang": "zh", "target_lang": "fr"}
            ],
            "personas": [],
        },
    )
    result = client.post(
        "/api/translate",
        json={"text": "请检查成本中心", "brand": "b", "version": "v1", "source_lang": "zh", "target_lang": "fr", "show_prompt": True},
    ).json()
    assert "custom-fr" in result["used_plugins"]
    assert "Use formal French." in result["prompt_system"]


def test_plugin_rename_cannot_escape_plugin_root(client: TestClient, tmp_path: Path):
    """Regression: the URL-supplied original id was passed to rmtree unsanitised,
    so PUT /api/plugins/..%2e deleted the whole data directory."""
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    sentinel = data_dir / "sentinel.txt"
    sentinel.write_text("keep me", encoding="utf-8")

    for unsafe in ("..%2e", "....", ".hidden", "%2e%2e"):
        response = client.put(f"/api/plugins/{unsafe}", json={"id": "evil", "name": "evil"})
        assert response.status_code in (200, 400, 404), response.text

    assert sentinel.exists(), "plugin rename deleted files outside the plugin root"
    # Whatever was created must live inside the plugin root, never its parent.
    assert not (tmp_path / "evil").exists()
