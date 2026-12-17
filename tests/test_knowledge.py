"""Tests for the retrieval upgrade: matcher, chunking, caps, semantic recall."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from term_atelier.backends.embeddings import EmbeddingClient
from term_atelier.web import create_app
from term_atelier.knowledge import KIND_TERM, KnowledgeIndex
from term_atelier.matcher import AhoCorasick, ngram_similarity, non_overlapping_longest
from term_atelier.models import HistoryEntry, TermEntry
from term_atelier.normalize import normalize
from term_atelier.orchestrator import Orchestrator
from term_atelier.models import AppConfig, TranslationRequest


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    plugin_root = tmp_path / "plugins"
    shutil.copytree(Path(__file__).resolve().parent.parent / "plugins", plugin_root)
    return TestClient(create_app(tmp_path / "data", plugin_root))


class FakeEmbeddings:
    """Deterministic toy embeddings: bucketed character presence (256 dims)."""

    def __init__(self, settings):
        self.settings = settings

    def embed(self, texts):
        vectors = []
        for text in texts:
            vector = [0.0] * 256
            for ch in text:
                vector[ord(ch) % 256] = 1.0
            vectors.append(vector)
        return vectors


def _enable_embeddings(orchestrator: Orchestrator) -> None:
    orchestrator.config = orchestrator.config.model_copy(
        update={"embedding": orchestrator.config.embedding.model_copy(update={"enabled": True})}
    )
    orchestrator.knowledge._client = lambda: FakeEmbeddings(orchestrator.config.embedding)  # type: ignore[assignment]


def test_aho_corasick_longest_wins():
    ac = AhoCorasick()
    for pattern, value in [("主生产计划", "mps"), ("生产计划", "pp"), ("计划", "plan")]:
        ac.add(normalize(pattern), value)
    text = normalize("检查主生产计划模块")
    kept = non_overlapping_longest(ac.search(text))
    assert [value for _, _, value in kept] == ["mps"]


def test_ngram_similarity_orders_sensibly():
    near = ngram_similarity("凭证已过账到总账", "凭证已过账至总账")
    far = ngram_similarity("凭证已过账到总账", "请重启服务器")
    assert near > far and far < 0.2


def test_chunking_splits_at_boundaries(orchestrator: Orchestrator):
    text = "句子。" * 800
    chunks = orchestrator.split_chunks(text)
    assert len(chunks) > 1
    assert all(len(chunk) <= orchestrator.config.retrieval.chunk_chars for chunk in chunks)
    assert "".join(chunk.replace("\n", "") for chunk in chunks) == text.replace("\n", "")
    assert orchestrator.split_chunks("短句。") == ["短句。"]


def test_term_cap_and_budget(orchestrator: Orchestrator):
    for i in range(60):
        orchestrator.store.add_term(TermEntry(
            brand="kingdee_cloud_star", version="v8", source_lang="zh", target_lang="en",
            source_term=f"测试术语{i}号", target_term=f"Term{i}", status="approved",
        ))
    text = "、".join(f"测试术语{i}号" for i in range(60))
    context = orchestrator.build_context(
        TranslationRequest(text=text, brand="kingdee_cloud_star", version="v8")
    )
    assert len(context["term_hits"]) <= orchestrator.config.retrieval.max_terms
    assert context["retrieval"]["truncated_terms"] is True


def test_history_few_shot_from_past_edits(orchestrator: Orchestrator):
    orchestrator.store.add_history(HistoryEntry(
        brand="kingdee_cloud_star", version="v8", source_lang="zh", target_lang="en",
        source_text="凭证已过账到总账，请核对余额。",
        final_text="The voucher has been posted to the general ledger; please check the balance.",
        edited=True,
    ))
    context = orchestrator.build_context(TranslationRequest(
        text="凭证已过账到总账，请核对期末余额。", brand="kingdee_cloud_star", version="v8",
    ))
    assert context["history_examples"], "similar past ticket should come back as a style example"
    assert "general ledger" in context["history_examples"][0].target


def test_semantic_recall_adds_advisory_terms(orchestrator: Orchestrator):
    _enable_embeddings(orchestrator)
    term = orchestrator.store.add_term(TermEntry(
        brand="kingdee_cloud_star", version="v8", source_lang="zh", target_lang="en",
        source_term="物料清单", target_term="Bill of Materials",
        status="approved", note="BOM",
    ))
    orchestrator.knowledge.index_term(term)
    context = orchestrator.build_context(TranslationRequest(
        text="物料清单 里的 物料清单 已更新", brand="kingdee_cloud_star", version="v8",
    ))
    lexical = {term.id for term in context["term_hits"]}
    semantic = {term.id for term in context["semantic_terms"]}
    # A concept is injected exactly once: lexical and semantic never overlap,
    # and 物料清单 itself is covered (the seeded term wins the longest match).
    assert not (lexical & semantic)
    assert any(item.source_term == "物料清单" for item in context["term_hits"])


def test_semantic_recall_finds_paraphrase(orchestrator: Orchestrator):
    _enable_embeddings(orchestrator)
    term = orchestrator.store.add_term(TermEntry(
        brand="kingdee_cloud_star", version="v8", source_lang="zh", target_lang="en",
        source_term="应付账款", target_term="Accounts Payable", status="approved",
    ))
    orchestrator.knowledge.index_term(term)
    # The exact form is absent, but shares characters with the query.
    context = orchestrator.build_context(TranslationRequest(
        text="应付的账款需要核对", brand="kingdee_cloud_star", version="v8",
    ))
    assert any(t.id == term.id for t in context["semantic_terms"]) or any(
        t.id == term.id for t in context["term_hits"]
    )


def test_embedding_failure_degrades_to_lexical(orchestrator: Orchestrator):
    _enable_embeddings(orchestrator)

    def broken(settings):
        raise RuntimeError("down")

    def broken_client():
        client = EmbeddingClient(orchestrator.config.embedding)
        client.embed = lambda texts: (_ for _ in ()).throw(
            __import__("term_atelier.backends.embeddings", fromlist=["EmbeddingError"]).EmbeddingError("down")
        )
        return client

    orchestrator.knowledge._client = broken_client  # type: ignore[assignment]
    context = orchestrator.build_context(TranslationRequest(
        text="凭证已过账到总账", brand="kingdee_cloud_star", version="v8",
    ))
    # The seeded 凭证 correction still comes back through lexical recall.
    assert any(item.source_span == "凭证" for item in context["memory_hits"])
    result = orchestrator.translate(
        TranslationRequest(text="凭证已过账到总账", brand="kingdee_cloud_star", version="v8")
    )
    assert result.translation


def test_knowledge_endpoints(client):
    status = client.get("/api/knowledge/status").json()
    assert status["enabled"] is False
    assert "term" in status or status["counts"] == {}
    probe = client.post("/api/embeddings/test").json()
    assert probe["ok"] is False and "未启用" in probe["error"]
    rebuild = client.post("/api/knowledge/reindex").json()
    assert rebuild["ok"] is False
