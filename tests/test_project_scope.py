"""Scope tests: 通用("*") / 按产品 / 按项目 for terms, memory, learning and web."""

from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from term_atelier.models import Correction, LearnRequest, TermEntry, TranslationRequest
from term_atelier.web import create_app

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    plugin_root = tmp_path / "plugins"
    shutil.copytree(PROJECT_ROOT / "plugins", plugin_root)
    app = create_app(tmp_path / "data", plugin_root)
    return TestClient(app)


def _term(source: str, target: str, *, brand: str = "*", version: str = "*",
          project: str = "*") -> TermEntry:
    return TermEntry(
        brand=brand, version=version, project=project,
        source_lang="zh", target_lang="en",
        source_term=source, target_term=target,
        status="approved", origin="manual",
    )


# ------------------------------------------------------------------ store
def test_generic_term_applies_to_any_product_and_project(store) -> None:
    store.add_term(_term("暂估应付", "Provisional Payable"))
    hits = store.retrieve_terms(
        "any_brand", "v9", "zh", "en", "请处理这张暂估应付单", project="some_project",
    )
    assert [t.target_term for t in hits] == ["Provisional Payable"]


def test_project_specific_term_overrides_generic(store) -> None:
    store.add_term(_term("暂估应付", "Provisional Payable"))
    store.add_term(_term(
        "暂估应付", "GR/IR Clearing", brand="kingdee_cloud_star", version="v8", project="acme",
    ))
    in_acme = store.retrieve_terms(
        "kingdee_cloud_star", "v8", "zh", "en", "处理暂估应付", project="acme",
    )
    assert [t.target_term for t in in_acme] == ["GR/IR Clearing"]
    generic_only = store.retrieve_terms(
        "kingdee_cloud_star", "v8", "zh", "en", "处理暂估应付", project="*",
    )
    assert [t.target_term for t in generic_only] == ["Provisional Payable"]


def test_product_specific_term_overrides_generic(store) -> None:
    store.add_term(_term("暂估应付", "Provisional Payable"))
    store.add_term(_term("暂估应付", "Accrued Payables", brand="kingdee_cloud_star", version="v8"))
    hits = store.retrieve_terms(
        "kingdee_cloud_star", "v8", "zh", "en", "处理暂估应付", project="other_project",
    )
    assert [t.target_term for t in hits] == ["Accrued Payables"]


def test_same_scope_conflict_keeps_both_entries(store) -> None:
    store.add_term(_term("暂估应付", "Provisional Payable", brand="kingdee_cloud_star", version="v8"))
    store.add_term(_term("暂估应付", "GR/IR Clearing", brand="kingdee_cloud_star", version="v8"))
    hits = store.retrieve_terms(
        "kingdee_cloud_star", "v8", "zh", "en", "处理暂估应付", project="*",
    )
    assert {t.target_term for t in hits} == {"Provisional Payable", "GR/IR Clearing"}


def test_project_correction_overrides_generic(store) -> None:
    store.add_correction(Correction(
        brand="*", version="*", project="*", source_lang="zh", target_lang="en",
        source_span="暂估应付", accepted="Provisional Payable", rejected=["Accrual"],
        status="approved",
    ))
    store.add_correction(Correction(
        brand="kingdee_cloud_star", version="v8", project="acme",
        source_lang="zh", target_lang="en",
        source_span="暂估应付", accepted="GR/IR Clearing", rejected=["Accrual"],
        status="approved",
    ))
    hits = store.retrieve_corrections(
        "kingdee_cloud_star", "v8", "zh", "en", "处理暂估应付", project="acme",
    )
    assert [c.accepted for c in hits] == ["GR/IR Clearing"]


def test_legacy_database_gains_project_column(tmp_path: Path) -> None:
    from term_atelier.store import Store

    path = tmp_path / "legacy.db"
    conn = sqlite3.connect(path)
    conn.executescript(
        """CREATE TABLE terms (
            id TEXT PRIMARY KEY, brand TEXT NOT NULL, version TEXT NOT NULL,
            source_lang TEXT NOT NULL, target_lang TEXT NOT NULL, domain TEXT,
            source_term TEXT NOT NULL, source_norm TEXT NOT NULL, target_term TEXT NOT NULL,
            aliases_json TEXT NOT NULL DEFAULT '[]', source_ref TEXT, note TEXT,
            status TEXT NOT NULL DEFAULT 'candidate', origin TEXT NOT NULL DEFAULT 'manual',
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL);"""
    )
    conn.commit()
    conn.close()
    store = Store(path, seed=False)
    conn = sqlite3.connect(path)
    cols = {row[1] for row in conn.execute("PRAGMA table_info(terms)")}
    conn.close()
    assert "project" in cols


# ------------------------------------------------------------ orchestrator
def test_learn_stores_candidates_under_project(orchestrator, store) -> None:
    report = orchestrator.learn(LearnRequest(
        content="暂估应付 = GR/IR Clearing",
        brand="kingdee_cloud_star", version="v8", project="acme",
        title="acme 手册",
    ))
    assert report.terms_added and all(t.project == "acme" for t in report.terms_added)
    for term in report.terms_added:
        store.update_term(term.id, status="approved")
    hits = store.retrieve_terms(
        "kingdee_cloud_star", "v8", "zh", "en", "处理暂估应付", project="acme",
    )
    assert hits
    generic_hits = store.retrieve_terms(
        "kingdee_cloud_star", "v8", "zh", "en", "处理暂估应付", project="*",
    )
    assert not generic_hits


def test_translate_prompt_prefers_project_term(orchestrator, fake_backend, store) -> None:
    store.add_term(_term("暂估应付", "Provisional Payable"))
    store.add_term(_term(
        "暂估应付", "GR/IR Clearing", brand="kingdee_cloud_star", version="v8", project="acme",
    ))
    result = orchestrator.translate(TranslationRequest(
        text="请处理这张暂估应付单。", brand="kingdee_cloud_star", version="v8", project="acme",
    ))
    system_prompt = orchestrator.build_context(TranslationRequest(
        text="请处理这张暂估应付单。", brand="kingdee_cloud_star", version="v8", project="acme",
    ))["messages"][0]["content"]
    assert "GR/IR Clearing" in system_prompt
    assert "Provisional Payable" not in system_prompt
    assert result.project == "acme"


# --------------------------------------------------------------------- web
def test_web_term_crud_and_filter_by_project(client: TestClient) -> None:
    created = client.post("/api/terms", json={
        "brand": "kingdee_cloud_star", "version": "v8", "project": "acme",
        "source_lang": "zh", "target_lang": "en",
        "source_term": "暂估应付", "target_term": "GR/IR Clearing", "status": "approved",
    }).json()
    assert created["project"] == "acme"
    scoped = client.get(
        "/api/terms", params={"brand": "kingdee_cloud_star", "version": "v8", "project": "acme"}
    ).json()
    assert any(t["source_term"] == "暂估应付" for t in scoped)
    other = client.get(
        "/api/terms", params={"brand": "kingdee_cloud_star", "version": "v8", "project": "beta"}
    ).json()
    assert not any(t["source_term"] == "暂估应付" for t in other)


def test_web_overview_lists_projects(client: TestClient) -> None:
    client.post("/api/learn", json={
        "content": "暂估应付 = GR/IR Clearing",
        "brand": "kingdee_cloud_star", "version": "v8", "project": "acme",
        "title": "acme 群聊",
    })
    overview = client.get("/api/overview").json()
    assert overview["default_project"] == "*"
    assert any(p["id"] == "acme" for p in overview["projects"])
    assert {"brand": "kingdee_cloud_star", "version": "v8", "project": "acme"} in overview["scopes"]


def test_web_history_edit_keeps_project(client: TestClient) -> None:
    result = client.post("/api/translate", json={
        "text": "保存凭证失败", "brand": "kingdee_cloud_star", "version": "v8", "project": "acme",
    }).json()
    history_id = result["history_id"]
    edited = client.put(f"/api/history/{history_id}", json={"final_text": "Failed to save the voucher."}).json()
    assert edited["correction"]["project"] == "acme"
