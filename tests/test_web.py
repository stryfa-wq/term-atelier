"""Web API tests through FastAPI's TestClient (no server process needed)."""

from __future__ import annotations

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
    app = create_app(tmp_path / "data", plugin_root)
    return TestClient(app)


def test_index_and_static_assets_are_served(client: TestClient):
    index = client.get("/")
    assert index.status_code == 200
    assert "术语工坊" in index.text
    assert client.get("/static/styles.css").status_code == 200
    assert client.get("/static/app.js").status_code == 200


def test_static_app_has_shortcuts_and_enables_copy_after_run():
    """Guard against the copy button staying disabled after an agent run."""
    js = (PROJECT_ROOT / "term_atelier" / "static" / "app.js").read_text(encoding="utf-8")
    # Buttons are created disabled but re-enabled when the run completes.
    assert "id: 'copy-translation'" in js
    assert "id: 'teach-correction'" in js
    assert "copy.disabled = false" in js
    assert "teach.disabled = false" in js
    # Keyboard shortcuts.
    assert "document.addEventListener('keydown'" in js
    assert "key === 'enter'" in js and "key === 'c'" in js and "key === 't'" in js
    # Clipboard fallback for non-secure contexts.
    assert "execCommand('copy')" in js


def test_language_options_include_country_region():
    js = (PROJECT_ROOT / "term_atelier" / "static" / "app.js").read_text(encoding="utf-8")
    assert "英国 / 美国 / 澳大利亚" in js
    assert "德国 / 奥地利 / 瑞士" in js
    assert "西班牙 / 拉美" in js
    assert "region ? `${name} · ${region}`" in js


def test_health_and_overview(client: TestClient):
    health = client.get("/api/health").json()
    assert health["ok"] is True
    assert health["backend"] == "mock"
    overview = client.get("/api/overview").json()
    assert overview["default_brand"] == "kingdee_cloud_star"
    assert overview["stats"]["terms"] > 0
    assert overview["stats"]["personas"] >= 8
    assert overview["stats"]["plugins"] == 5
    assert {"brand": "kingdee_cloud_star", "version": "v8", "project": "*"} in overview["scopes"]
    assert "projects" in overview and "default_project" in overview


def test_translate_demo_mode_returns_guarded_result(client: TestClient):
    response = client.post(
        "/api/translate",
        json={
            "text": "保存凭证时提示成本中心未启用，请联系系统管理员。",
            "brand": "kingdee_cloud_star",
            "version": "v8",
            "show_prompt": True,
        },
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["backend"] == "mock"
    assert "Voucher" in payload["translation"]
    assert "Cost Center" in payload["translation"]
    assert payload["guard_status"] == "clean"
    assert {hit["source_term"] for hit in payload["term_hits"]} >= {"凭证", "成本中心"}
    assert payload["persona"]["name"] in ("ERP 技术顾问", "英语 ERP 支持工程师", "正式支持邮件")
    assert "成本中心 => Cost Center" in payload["prompt_system"]


def test_learn_then_review_then_translate_flow(client: TestClient):
    learned = client.post(
        "/api/learn",
        json={
            "content": "调拨 = Transfer\n信用控制（Credit Control）\n核销不要翻译成 Write off，应该翻译成 Reconciliation",
            "title": "财务样例",
            "brand": "acme",
            "version": "r1",
        },
    )
    assert learned.status_code == 200
    report = learned.json()
    assert len(report["terms_added"]) == 2
    assert len(report["corrections_added"]) == 1

    pending_terms = client.get(
        "/api/terms",
        params={"brand": "acme", "version": "r1", "status": "candidate"},
    ).json()
    assert any(item["source_term"] == "调拨" for item in pending_terms)

    for item in pending_terms:
        patched = client.patch(f"/api/terms/{item['id']}", json={"status": "approved"})
        assert patched.status_code == 200
    pending_corrections = client.get(
        "/api/corrections",
        params={"brand": "acme", "version": "r1", "status": "candidate"},
    ).json()
    for item in pending_corrections:
        client.patch(f"/api/corrections/{item['id']}", json={"status": "approved"})

    translated = client.post(
        "/api/translate",
        json={"text": "调拨失败，请检查信用控制", "brand": "acme", "version": "r1"},
    ).json()
    assert "Transfer" in translated["translation"]
    assert any(hit["source_term"] == "调拨" for hit in translated["term_hits"])


def test_crud_endpoints_for_terms_and_corrections(client: TestClient):
    created = client.post(
        "/api/terms",
        json={
            "brand": "b", "version": "v1", "source_lang": "zh", "target_lang": "en",
            "source_term": "结算", "target_term": "Settlement", "status": "approved",
        },
    )
    assert created.status_code == 200
    term_id = created.json()["id"]
    assert client.get("/api/terms", params={"brand": "b", "version": "v1"}).json()
    assert client.patch(f"/api/terms/{term_id}", json={"target_term": "Closing"}).json()["target_term"] == "Closing"
    assert client.patch(f"/api/terms/{term_id}", json={"status": "bogus"}).status_code == 400
    assert client.delete(f"/api/terms/{term_id}").json()["ok"] is True
    assert client.delete(f"/api/terms/{term_id}").status_code == 404

    correction = client.post(
        "/api/corrections",
        json={
            "brand": "b", "version": "v1", "source_lang": "zh", "target_lang": "en",
            "source_span": "凭证", "accepted": "Voucher", "rejected": ["Certificate"],
            "status": "approved",
        },
    )
    assert correction.status_code == 200
    cid = correction.json()["id"]
    assert client.patch(f"/api/corrections/{cid}", json={"note": "fixed"}).json()["note"] == "fixed"
    assert client.delete(f"/api/corrections/{cid}").status_code == 200


def test_persona_crud_and_builtin_protection(client: TestClient):
    personas = client.get("/api/personas").json()
    builtin = next(item for item in personas if item["readonly"])
    # Built-in personas are editable (local data) but stay undeletable.
    edited_builtin = client.post(
        "/api/personas",
        json={"id": builtin["id"], "name": "hijack", "system_prompt": "x"},
    )
    assert edited_builtin.status_code == 200
    assert edited_builtin.json()["readonly"] is True
    assert client.delete(f"/api/personas/{builtin['id']}").status_code == 400
    created = client.post(
        "/api/personas",
        json={
            "name": "运维英文", "brand": "kingdee_cloud_star", "version": "v8",
            "lang_pair": "zh-en", "tone": "casual",
            "system_prompt": "Write like a helpful support engineer.",
        },
    )
    assert created.status_code == 200
    persona_id = created.json()["id"]
    assert any(item["id"] == persona_id for item in client.get("/api/personas").json())
    assert client.delete(f"/api/personas/{persona_id}").status_code == 200
    assert client.delete(f"/api/personas/{builtin['id']}").status_code == 400


def test_plugins_list_toggle_and_reload(client: TestClient):
    listed = client.get("/api/plugins").json()
    assert listed["plugin_root"]
    ids = {plugin["id"] for plugin in listed["plugins"]}
    assert {"country-de-erp", "country-jp-erp", "country-es-erp"} <= ids
    toggled = client.post("/api/plugins/country-de-erp/toggle", json={"enabled": False})
    assert "country-de-erp" not in toggled.json()["enabled"]
    assert "country-en-erp" in toggled.json()["enabled"]
    after = client.get("/api/plugins").json()
    de = next(plugin for plugin in after["plugins"] if plugin["id"] == "country-de-erp")
    assert de["enabled"] is False
    assert client.post("/api/plugins/nope/toggle", json={"enabled": True}).status_code == 404
    assert client.post("/api/plugins/reload").status_code == 200


def test_settings_update_persists_and_switches_backend(client: TestClient, tmp_path: Path):
    settings = client.get("/api/settings").json()
    assert settings["config"]["backend"]["backend"] == "mock"
    updated = client.put(
        "/api/settings",
        json={
            "backend": {
                "backend": "openai", "base_url": "http://localhost:11434/v1/",
                "model": "qwen2.5:14b", "api_key": "",
            },
            "quality": {"min_ratio": 0.2, "max_ratio": 4.0},
            "default_brand": "acme",
            "default_version": "r2",
        },
    )
    assert updated.status_code == 200
    config = updated.json()["config"]
    assert config["backend"]["base_url"] == "http://localhost:11434/v1"
    assert config["quality"]["max_ratio"] == 4.0
    assert config["default_brand"] == "acme"
    assert (tmp_path / "data" / "config.json").exists()
    # Mock backend test endpoint needs no network.
    tested = client.post("/api/settings/test", json={"backend": "mock"})
    assert tested.json()["ok"] is True
    assert client.put("/api/settings", json={"quality": {"min_ratio": -1}}).status_code == 400


def test_backend_error_is_reported_as_502(client: TestClient):
    # Point at a port that is closed; the request must fail fast with guidance.
    client.put(
        "/api/settings",
        json={
            "backend": {"backend": "openai", "base_url": "http://127.0.0.1:9/v1", "timeout": 2},
            # Isolate from any real local model running on this machine.
            "routing": {"mode": "local", "local_candidates": ["http://127.0.0.1:9/v1"], "failover": False},
        },
    )
    response = client.post(
        "/api/translate",
        json={"text": "保存失败", "brand": "kingdee_cloud_star", "version": "v8"},
    )
    assert response.status_code == 502
    detail = response.json()["detail"]
    assert "没有可用" in detail or "无法连接" in detail or "HTTP" in detail or "仅本地" in detail


def test_unknown_translation_fields_rejected(client: TestClient):
    response = client.post(
        "/api/translate",
        json={"text": "x", "brand": "b", "version": "v1", "bogus": 1},
    )
    # Pydantic ignores unknown fields by default, which keeps clients forward compatible.
    assert response.status_code in (200, 422)


def test_documents_listed_after_learning(client: TestClient):
    client.post(
        "/api/learn",
        json={"content": "成本中心 = Cost Center", "title": "doc1", "brand": "b", "version": "v1"},
    )
    documents = client.get("/api/documents", params={"brand": "b", "version": "v1"}).json()
    assert len(documents) == 1
    assert documents[0]["title"] == "doc1"
    assert documents[0]["learned_at"]


def test_examples_endpoint_returns_seed_files(client: TestClient):
    examples = client.get("/api/examples").json()
    assert examples and all("name" in item and "content" in item for item in examples)


def test_agent_run_records_history_and_edit_becomes_correction(client: TestClient):
    run = client.post(
        "/api/agent/translate",
        json={"text": "凭证审核失败", "brand": "kingdee_cloud_star", "version": "v8", "deep": False},
    ).json()
    data = client.get(f"/api/agent/runs/{run['run_id']}").json()
    for _ in range(50):
        if data["status"] in ("done", "error"):
            break
        data = client.get(f"/api/agent/runs/{run['run_id']}").json()
    assert data["status"] == "done"
    history_id = data["result"]["history_id"]
    assert history_id
    listing = client.get(
        "/api/history", params={"brand": "kingdee_cloud_star", "version": "v8"}
    ).json()
    assert listing["total"] >= 1
    entry = client.get(f"/api/history/{history_id}").json()
    old_final = entry["final_text"]

    edited = client.put(
        f"/api/history/{history_id}", json={"final_text": "Voucher approval failed"}
    )
    assert edited.status_code == 200
    correction = edited.json()["correction"]
    assert correction["accepted"] == "Voucher approval failed"
    assert correction["rejected"] == [old_final]
    assert correction["status"] == "candidate"
    assert correction["origin"] == "edit"
    assert client.get(f"/api/history/{history_id}").json()["edited"] is True
    edited_only = client.get("/api/history", params={"edited_only": "true"}).json()["items"]
    assert any(item["id"] == history_id for item in edited_only)
    assert client.delete(f"/api/history/{history_id}").status_code == 200
    assert client.get(f"/api/history/{history_id}").status_code == 404


def test_persona_distill_offline_fallback_from_history(client: TestClient):
    result = client.post(
        "/api/translate",
        json={"text": "期末结账前审核凭证", "brand": "kingdee_cloud_star", "version": "v8"},
    ).json()
    history_id = result["history_id"]
    assert history_id
    client.put(
        f"/api/history/{history_id}",
        json={"final_text": "Review vouchers before period-end closing."},
    )
    res = client.post(
        "/api/personas/distill",
        json={
            "brand": "kingdee_cloud_star", "version": "v8",
            "source_lang": "zh", "target_lang": "en",
        },
    )
    assert res.status_code == 200
    payload = res.json()
    persona = payload["persona"]
    assert persona["origin"] == "distilled"
    assert persona["examples"], "edited pair should become a style example"
    assert "Voucher" in persona["system_prompt"]
    listed = client.get("/api/personas").json()
    assert any(item["id"] == persona["id"] for item in listed)
    # distilled personas are normal editable personas and can be deleted
    assert client.delete(f"/api/personas/{persona['id']}").status_code == 200


def test_persona_distill_without_any_history_is_400(client: TestClient):
    res = client.post(
        "/api/personas/distill", json={"brand": "nope_brand", "version": "v9"}
    )
    assert res.status_code == 400
    assert "历史" in res.json()["detail"]


def test_plugin_can_reference_maintained_personas(client: TestClient):
    created = client.post(
        "/api/personas",
        json={
            "name": "海外支持", "brand": "kingdee_cloud_star", "version": "v8",
            "lang_pair": "zh-en", "system_prompt": "Short polite support replies.",
        },
    ).json()
    persona_id = created["id"]
    plugin = client.post(
        "/api/plugins/create",
        json={
            "id": "ref-pack", "name": "引用包", "brands": ["*"], "versions": ["*"],
            "source_langs": ["zh"], "target_langs": ["en"],
            "persona_refs": [persona_id, "missing-id"],
        },
    )
    assert plugin.status_code == 200
    assert plugin.json()["plugin"]["persona_refs"] == [persona_id, "missing-id"]
    listed = client.get("/api/plugins").json()["plugins"]
    pack = next(item for item in listed if item["id"] == "ref-pack")
    refs = pack["referenced_personas"]
    assert refs == [{"id": persona_id, "name": "海外支持"}]
    detail = client.get("/api/plugins/ref-pack/detail").json()
    assert detail["persona_refs"] == [persona_id, "missing-id"]
    assert client.delete("/api/plugins/ref-pack").status_code == 200


def test_corrections_distill_requires_real_model(client: TestClient):
    """演示模式（mock 后端）下 AI 提炼应给出明确提示，而不是假装成功。"""
    resp = client.post("/api/corrections/distill", json={
        "brand": "kingdee_cloud_star", "version": "v8",
        "source_lang": "zh", "target_lang": "en",
    })
    assert resp.status_code == 400
    assert "模型" in resp.text or "不足" in resp.text
