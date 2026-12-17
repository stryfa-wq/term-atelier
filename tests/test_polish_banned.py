"""Tests for source pre-polishing and locale banned-word guards."""

from __future__ import annotations

import time

from term_atelier.agent import AgentRunner
from term_atelier.guards import banned_word_guard, run_guards
from term_atelier.models import AgentTranslateRequest, TranslationRequest
from pathlib import Path

from term_atelier.plugins import PluginBanned


def _banned():
    return [
        PluginBanned(word="guys", country="*", note="过度口语"),
        PluginBanned(word="ASAP", country="US", note="易显催促"),
    ]


def test_banned_guard_matches_and_filters_by_country():
    report = banned_word_guard("Hey guys, send it ASAP please.", _banned(), "US")
    assert report.status == "degraded"
    assert "guys" in report.notes[0] and "ASAP" in report.notes[0]
    # Same text, different locale: the US-only word no longer fires.
    report_de = banned_word_guard("Hey guys, send it ASAP please.", _banned(), "DE")
    assert "guys" in report_de.notes[0] and "ASAP" not in report_de.notes[0]
    clean = banned_word_guard("Please send it as soon as possible.", _banned(), "US")
    assert clean.status == "clean"


def test_banned_guard_word_boundaries():
    # "guys" inside a larger latin word must not false-positive.
    assert banned_word_guard("The guyskin fabric is nice.", _banned(), "US").status == "clean"


def test_run_guards_reports_banned_words(orchestrator, sample_term):
    text, status, notes = run_guards(
        source="各位同事", translation="Hey guys, the voucher is posted.",
        term_hits=[], memory_hits=[], banned=_banned(), country="US",
    )
    assert status == "degraded" and any("禁词" in note for note in notes)


def test_polish_one_shot(orchestrator):
    result = orchestrator.translate(TranslationRequest(
        text="凭证没过，看看咋回事", brand="kingdee_cloud_star", version="v8", polish=True,
    ))
    assert result.polished_source  # fake backend echoes a fixed reply
    assert result.translation


def test_polish_step_in_agent_run(orchestrator, fake_backend):
    agent = AgentRunner(orchestrator)
    run = agent.submit(AgentTranslateRequest(
        text="凭证没过，看看咋回事", brand="kingdee_cloud_star", version="v8",
        polish=True, deep=False,
    ))
    for _ in range(200):
        run = agent.get(run.id)
        if run.status in ("done", "error"):
            break
        time.sleep(0.02)
    kinds = [step.kind for step in run.steps]
    assert "polish" in kinds
    assert run.result is not None and run.result.polished_source


def test_polish_style_reaches_prompt(orchestrator, fake_backend):
    fake_backend.calls.clear()
    orchestrator.translate(TranslationRequest(
        text="各位，凭证没过，看下哈", brand="kingdee_cloud_star", version="v8",
        polish=True, polish_style="group_chat",
    ))
    system = fake_backend.calls[0][0]["content"]
    assert "group chat message" in system
    # No explicit style -> the settings default (email).
    fake_backend.calls.clear()
    orchestrator.translate(TranslationRequest(
        text="凭证没过，请看看", brand="kingdee_cloud_star", version="v8", polish=True,
    ))
    assert "customer-facing email" in fake_backend.calls[0][0]["content"]


def test_polish_styles_settings_roundtrip(tmp_path: Path):
    import shutil
    from fastapi.testclient import TestClient
    from term_atelier.web import create_app

    plugin_root = tmp_path / "plugins"
    shutil.copytree(Path(__file__).resolve().parent.parent / "plugins", plugin_root)
    client = TestClient(create_app(tmp_path / "data", plugin_root))
    body = {
        "polish": {
            "default_style": "standup",
            "styles": [
                {"key": "standup", "label": "站会", "instruction": "Daily standup update: done / next / blockers, one line each."},
            ],
        }
    }
    saved = client.put("/api/settings", json=body)
    assert saved.status_code == 200
    got = client.get("/api/settings").json()["config"]["polish"]
    assert got["default_style"] == "standup"
    assert got["styles"][0]["label"] == "站会"


def test_history_keeps_polish_and_steps(orchestrator, store, fake_backend):
    agent = AgentRunner(orchestrator)
    run = agent.submit(AgentTranslateRequest(
        text="凭证没过，看看咋回事", brand="kingdee_cloud_star", version="v8",
        polish=True, deep=False,
    ))
    for _ in range(200):
        run = agent.get(run.id)
        if run.status in ("done", "error"):
            break
        time.sleep(0.02)
    assert run.status == "done"
    entries = store.list_history("kingdee_cloud_star", "v8")
    assert entries
    entry = entries[0]
    assert entry.polished_source
    assert entry.run_id == run.id
    kinds = [step["kind"] for step in entry.steps]
    assert "polish" in kinds and "final" in kinds
