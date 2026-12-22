"""Agent-loop tests: visible trajectory, polling, deep review, error handling."""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from term_atelier.agent import AgentRunner
from term_atelier.models import AgentTranslateRequest
from term_atelier.orchestrator import Orchestrator
from term_atelier.web import create_app

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _wait(runner: AgentRunner, run_id: str, timeout: float = 5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        run = runner.get(run_id)
        if run and run.status in ("done", "error"):
            return run
        time.sleep(0.02)
    raise AssertionError("run did not finish in time")


def test_agent_emits_full_trajectory(store, fake_backend):
    orch = Orchestrator(store, fake_backend, plugin_root=PROJECT_ROOT / "plugins")
    orch.plugins.set_enabled([])
    fake_backend.reply = "Please check the Voucher."
    runner = AgentRunner(orch)
    run = runner.submit(
        AgentTranslateRequest(
            text="请检查凭证", brand="b", version="v1", deep=True, max_rounds=2,
        )
    )
    done = _wait(runner, run.id)
    assert done.status == "done"
    kinds = [step.kind for step in done.steps]
    assert kinds[:2] == ["retrieve", "plan"]
    assert "draft" in kinds
    assert "review" in kinds  # deep mode runs at least one review round
    assert "guards" in kinds
    assert kinds[-1] == "final"
    assert all(step.title for step in done.steps)
    assert done.result is not None and done.result.translation == "Please check the Voucher."


def test_shallow_mode_skips_review(store, fake_backend):
    orch = Orchestrator(store, fake_backend, plugin_root=PROJECT_ROOT / "plugins")
    orch.plugins.set_enabled([])
    fake_backend.reply = "ok"
    runner = AgentRunner(orch)
    run = runner.submit(
        AgentTranslateRequest(text="x", brand="b", version="v1", deep=False)
    )
    done = _wait(runner, run.id)
    assert done.status == "done"
    assert "review" not in [step.kind for step in done.steps]


def test_agent_applies_deep_review_refinement(store):
    """The reviewer can correct a draft that mistranslates an approved term."""
    from term_atelier.models import TermEntry

    store.add_term(
        TermEntry(
            brand="b", version="v1", source_lang="zh", target_lang="en",
            source_term="成本中心", target_term="Cost Center", status="approved",
        )
    )

    class TwoCallBackend:
        name = "fake"
        model = "fake"

        def __init__(self):
            self.calls = 0

        def complete(self, messages, **kwargs):
            self.calls += 1
            if kwargs.get("review"):
                return "The Cost Center is disabled."
            return "The cost center is disabled."  # deliberately lowercase/wrong

    backend = TwoCallBackend()
    orch = Orchestrator(store, backend, plugin_root=PROJECT_ROOT / "plugins")
    orch.plugins.set_enabled([])
    runner = AgentRunner(orch)
    run = runner.submit(
        AgentTranslateRequest(text="成本中心已停用", brand="b", version="v1", deep=True)
    )
    done = _wait(runner, run.id)
    assert done.status == "done"
    assert backend.calls == 2
    assert done.result is not None
    assert "Cost Center" in done.result.translation
    assert done.result.guard_status == "clean"
    review_steps = [s for s in done.steps if s.kind == "review"]
    assert len(review_steps) == 1
    assert "Cost Center" in review_steps[0].detail


def test_agent_error_is_captured(store, fake_backend):
    class Broken:
        name = "broken"
        model = "x"

        def complete(self, messages, **kwargs):
            raise RuntimeError("backend exploded")

    orch = Orchestrator(store, Broken(), plugin_root=PROJECT_ROOT / "plugins")
    runner = AgentRunner(orch)
    run = runner.submit(AgentTranslateRequest(text="x", brand="b", version="v1"))
    done = _wait(runner, run.id)
    assert done.status == "error"
    assert "backend exploded" in (done.error or "")
    assert any(step.kind == "error" for step in done.steps)


def test_review_failure_keeps_draft_and_still_finishes(store, fake_backend):
    """Deep review timing out must not discard the draft."""
    from term_atelier.backends.base import BackendError

    class ReviewTimeoutBackend:
        name = "fake"
        model = "fake"

        def __init__(self):
            self.calls = 0

        def complete(self, messages, **kwargs):
            self.calls += 1
            if kwargs.get("review"):
                raise BackendError("推理服务超时")
            return "The order has an issue."

    backend = ReviewTimeoutBackend()
    orch = Orchestrator(store, backend, plugin_root=PROJECT_ROOT / "plugins")
    orch.plugins.set_enabled([])
    runner = AgentRunner(orch)
    run = runner.submit(
        AgentTranslateRequest(text="这个订单有问题", brand="b", version="v1", deep=True)
    )
    done = _wait(runner, run.id)
    assert done.status == "done"
    assert done.result is not None
    assert done.result.translation == "The order has an issue."
    kinds = [step.kind for step in done.steps]
    assert "info" in kinds  # visible note that review was skipped
    assert kinds[-1] == "final"
    assert any("深度校订失败" in note for note in done.result.guard_notes)


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    plugin_root = tmp_path / "plugins"
    shutil.copytree(PROJECT_ROOT / "plugins", plugin_root)
    return TestClient(create_app(tmp_path / "data", plugin_root))


def test_agent_http_polling_flow(client: TestClient):
    started = client.post(
        "/api/agent/translate",
        json={
            "text": "保存凭证时提示成本中心未启用",
            "brand": "my_erp", "version": "v8",
            "deep": True,
        },
    )
    assert started.status_code == 200
    run_id = started.json()["run_id"]
    # 慢 CI 机器（Windows runner）上 mock 运行也可能超过 5 秒：给足时间，断言不变
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        response = client.get(f"/api/agent/runs/{run_id}")
        assert response.status_code == 200
        payload = response.json()
        if payload["status"] in ("done", "error"):
            break
        time.sleep(0.05)
    assert payload["status"] == "done"
    kinds = [step["kind"] for step in payload["steps"]]
    assert kinds[0] == "retrieve" and kinds[-1] == "final"
    assert "review" in kinds
    assert payload["result"]["backend"] == "mock"
    assert "Voucher" in payload["result"]["translation"]


def test_retrieve_step_carries_structured_knowledge(store, fake_backend):
    """The retrieve step exposes exactly which terms/corrections/persona were injected."""
    from term_atelier.models import TermEntry, Correction

    store.add_term(TermEntry(
        brand="b", version="v1", source_lang="zh", target_lang="en",
        source_term="成本中心", target_term="Cost Center", status="approved",
    ))
    store.add_correction(Correction(
        brand="b", version="v1", source_lang="zh", target_lang="en",
        source_span="凭证", accepted="Voucher", status="approved",
    ))
    orch = Orchestrator(store, fake_backend, plugin_root=PROJECT_ROOT / "plugins")
    orch.plugins.set_enabled([])
    fake_backend.reply = "The Cost Center is disabled; check the Voucher."
    runner = AgentRunner(orch)
    run = runner.submit(AgentTranslateRequest(text="凭证提示成本中心未启用", brand="b", version="v1"))
    done = _wait(runner, run.id)
    assert done.status == "done"
    step = next(s for s in done.steps if s.kind == "retrieve")
    data = step.data
    assert [t["source"] for t in data["terms"]] == ["成本中心"]
    assert data["terms"][0]["target"] == "Cost Center"
    assert data["term_total"] == 1
    assert [c["source"] for c in data["corrections"]] == ["凭证"]
    assert data["corrections"][0]["accepted"] == "Voucher"
    assert data["scope"] == {"brand": "b", "version": "v1", "project": "*", "domain": ""}


def test_agent_run_not_found(client: TestClient):
    assert client.get("/api/agent/runs/nope").status_code == 404


def test_segment_context_is_injected_into_prompt(store, fake_backend):
    """Document translation passes the previous segment + doc glossary for continuity."""
    orch = Orchestrator(store, fake_backend, plugin_root=PROJECT_ROOT / "plugins")
    orch.plugins.set_enabled([])
    fake_backend.reply = "It is disabled."
    runner = AgentRunner(orch)
    run = runner.submit(AgentTranslateRequest(
        text="该字段已停用。", brand="b", version="v1", deep=False,
        prev_source="成本中心已停用。", prev_translation="The cost center is disabled.",
        doc_terms=[{"source": "成本中心", "target": "Cost Center"}],
    ))
    done = _wait(runner, run.id)
    assert done.status == "done"
    seen = fake_backend.calls[-1][0]["content"]
    assert "Previous segment" in seen
    assert "The cost center is disabled." in seen
    assert "Document glossary" in seen
    assert "成本中心 => Cost Center" in seen
    assert "do NOT re-translate" in seen


def test_no_context_sections_without_segment_context(store, fake_backend):
    orch = Orchestrator(store, fake_backend, plugin_root=PROJECT_ROOT / "plugins")
    orch.plugins.set_enabled([])
    fake_backend.reply = "ok"
    runner = AgentRunner(orch)
    run = runner.submit(AgentTranslateRequest(text="独立一句", brand="b", version="v1", deep=False))
    done = _wait(runner, run.id)
    assert done.status == "done"
    seen = fake_backend.calls[-1][0]["content"]
    assert "Previous segment" not in seen and "Document glossary" not in seen
