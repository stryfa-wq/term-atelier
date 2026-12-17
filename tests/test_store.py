"""Store and model tests: isolation, status gating, normalised retrieval."""

from __future__ import annotations

from pathlib import Path

from term_atelier.models import Correction, TermEntry
from term_atelier.normalize import contains, extract_numbers, normalize
from term_atelier.store import Store


def test_normalize_folds_case_whitespace_and_edge_punctuation():
    assert normalize("  Cost   Center。") == "cost center"
    assert normalize("（Voucher）") == "voucher"
    assert contains("保存凭证时提示错误", "凭证")
    assert not contains("保存凭证时提示错误", "")
    assert extract_numbers("共 3 个，金额 1,200.50 元") == ["3", "1,200.50"]


def test_candidate_terms_are_not_retrieved_until_approved(store: Store):
    entry = store.add_term(
        TermEntry(
            brand="brand_a",
            version="v1",
            source_lang="zh",
            target_lang="en",
            source_term="凭证",
            target_term="Voucher",
        )
    )
    assert entry.status == "candidate"
    assert store.retrieve_terms("brand_a", "v1", "zh", "en", "保存凭证") == []
    store.update_term(entry.id, status="approved")
    hits = store.retrieve_terms("brand_a", "v1", "zh", "en", "保存凭证")
    assert [hit.source_term for hit in hits] == ["凭证"]


def test_brand_and_version_isolation(store: Store, sample_term):
    store.add_term(sample_term)
    assert store.retrieve_terms("kingdee_cloud_star", "v8", "zh", "en", "保存凭证")
    assert store.retrieve_terms("other_brand", "v8", "zh", "en", "保存凭证") == []
    assert store.retrieve_terms("kingdee_cloud_star", "v9", "zh", "en", "保存凭证") == []
    assert store.retrieve_terms("kingdee_cloud_star", "v8", "zh", "de", "保存凭证") == []


def test_corrections_require_approved_and_match_source_span(store: Store, sample_correction):
    item = sample_correction.model_copy(update={"brand": "b", "version": "v1"})
    store.add_correction(item.model_copy(update={"status": "candidate"}))
    assert store.retrieve_corrections("b", "v1", "zh", "en", "保存凭证") == []
    store.add_correction(item)
    hits = store.retrieve_corrections("b", "v1", "zh", "en", "保存凭证")
    assert len(hits) == 1
    assert store.retrieve_corrections("b", "v1", "zh", "en", "保存发票") == []


def test_consolidate_corrections_merges_duplicates(store: Store, sample_correction):
    base = sample_correction.model_copy(update={"brand": "b", "version": "v1"})
    store.add_correction(base.model_copy(update={"rejected": ["Certificate"]}))
    store.add_correction(base.model_copy(update={"rejected": ["Cert"]}))
    store.add_correction(base.model_copy(update={"accepted": "Receipt", "rejected": ["Ticket"]}))
    merged = store.consolidate_corrections("b", "v1")
    assert merged == 1
    items = store.list_corrections("b", "v1")
    assert len(items) == 2
    keeper = next(i for i in items if i.accepted == "Voucher")
    assert set(keeper.rejected) == {"Certificate", "Cert"}
    assert keeper.note and "合并" in keeper.note


def test_wildcard_correction_rule_always_hits(store: Store, sample_correction):
    """AI 提炼并人工启用的全局规则（source_span='*'）对任何文本都命中。"""
    store.add_correction(sample_correction.model_copy(update={
        "brand": "b", "version": "v1", "source_span": "*", "accepted": "邮件结尾加致谢语",
    }))
    hits = store.retrieve_corrections("b", "v1", "zh", "en", "完全无关的一句话")
    assert len(hits) == 1
    assert hits[0].source_span == "*"


def test_domain_filter_accepts_neutral_entries_and_excludes_other_domains(store: Store):
    base = dict(
        brand="b", version="v1", source_lang="zh", target_lang="en",
        source_term="结算", target_term="Settlement", status="approved",
    )
    store.add_term(TermEntry(**base, domain="财务"))
    store.add_term(TermEntry(**{**base, "source_term": "调拨", "target_term": "Transfer"}, domain="供应链"))
    store.add_term(TermEntry(**{**base, "source_term": "单据", "target_term": "Document"}, domain=None))
    finance = store.retrieve_terms("b", "v1", "zh", "en", "结算 调拨 单据", domain="财务")
    assert sorted(item.source_term for item in finance) == ["单据", "结算"]


def test_longest_term_wins_ordering(store: Store):
    for source, target in [("物料", "Material"), ("物料清单", "Bill of Materials")]:
        store.add_term(
            TermEntry(
                brand="b", version="v1", source_lang="zh", target_lang="en",
                source_term=source, target_term=target, status="approved",
            )
        )
    hits = store.retrieve_terms("b", "v1", "zh", "en", "维护物料清单")
    assert [hit.source_term for hit in hits] == ["物料清单", "物料"]


def test_persona_resolution_prefers_exact_then_wildcard(store: Store):
    from term_atelier.models import Persona

    store.save_persona(
        Persona(
            id="p_exact", brand="b", version="v1", name="exact",
            lang_pair="zh-en", system_prompt="exact prompt",
        )
    )
    resolved = store.resolve_persona("b", "v1", "zh-en")
    assert resolved is not None and resolved.id == "p_exact"
    fallback = store.resolve_persona("other", "v9", "zh-de")
    assert fallback is not None and fallback.brand == "*"
    explicit = store.resolve_persona("other", "v9", "zh-de", persona_id="persona_doc_translator")
    assert explicit is not None and explicit.id == "persona_doc_translator"


def test_seeded_data_is_created_once(data_dir: Path):
    first = Store(data_dir / "atelier.db")
    terms_before = len(first.list_terms("kingdee_cloud_star", "v8"))
    second = Store(data_dir / "atelier.db")
    assert len(second.list_terms("kingdee_cloud_star", "v8")) == terms_before
    assert len(second.list_personas()) >= 8
