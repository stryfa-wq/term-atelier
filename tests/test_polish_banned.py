"""Tests for source pre-polishing and locale banned-word guards."""

from __future__ import annotations

import time

from term_atelier.agent import AgentRunner
from term_atelier.guards import banned_word_guard, run_guards
from term_atelier.models import AgentTranslateRequest, TranslationRequest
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
