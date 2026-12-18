"""Learning tests: rule extraction, dedupe, conflicts, LLM JSON parsing."""

from __future__ import annotations

from term_atelier.learning import LearningService, parse_llm_payload, parse_pairs_by_rules
from term_atelier.models import LearnRequest


SAMPLE_DOC = """# ERP V8 财务术语

- 成本中心 = Cost Center
- 会计科目 → Accounting Subject
- 物料清单（Bill of Materials）
- 总账 | General Ledger

凭证不要翻译成 Certificate，应该翻译成 Voucher。
反审核叫做 Unapprove。
"""


def test_rule_parser_handles_common_pair_notations():
    terms, corrections = parse_pairs_by_rules(SAMPLE_DOC, "zh", "en")
    pairs = {(item["source_term"], item["target_term"]) for item in terms}
    assert ("成本中心", "Cost Center") in pairs
    assert ("会计科目", "Accounting Subject") in pairs
    assert ("物料清单", "Bill of Materials") in pairs
    assert ("总账", "General Ledger") in pairs
    assert len(corrections) == 2
    correction = corrections[0]
    assert correction["source_span"] == "凭证"
    assert correction["accepted"] == "Voucher"
    assert correction["rejected"] == ["Certificate"]
    assert corrections[1]["source_span"] == "反审核"
    assert corrections[1]["accepted"] == "Unapprove"


def test_rule_parser_ignores_prose_and_table_separators():
    text = "这是一段普通说明，没有术语。\n|---|---|\n| 中文 | English |\n"
    terms, corrections = parse_pairs_by_rules(text, "zh", "en")
    # The header row "中文 | English" is a plausible pair; separators and prose are not.
    assert all("-" not in item["source_term"] for item in terms)
    assert corrections == []


def test_learn_stores_candidates_only_and_is_idempotent(store):
    service = LearningService(store, backend=None)
    request = LearnRequest(
        content=SAMPLE_DOC, brand="b", version="v1",
        title="财务术语样例",
    )
    report = service.learn(request, allow_llm=False)
    assert report.used_llm is False
    assert len(report.terms_added) == 4
    assert len(report.corrections_added) == 2
    assert all(item.status == "candidate" for item in report.terms_added)
    assert all(item.origin == "learned" for item in report.terms_added)
    assert report.terms_added[0].source_ref.startswith("document:")
    # Learning never makes candidates retrievable for translation.
    assert store.retrieve_terms("b", "v1", "zh", "en", "成本中心") == []
    again = service.learn(request, allow_llm=False)
    assert again.terms_added == []
    assert len(again.duplicates) == 6


def test_learn_marks_conflicting_target_as_candidate_with_note(store):
    service = LearningService(store, backend=None)
    base = dict(brand="b", version="v1", title="t1")
    service.learn(LearnRequest(content="成本中心 = Cost Center", **base), allow_llm=False)
    report = service.learn(
        LearnRequest(content="成本中心 = Cost Centre", title="t2", brand="b", version="v1"),
        allow_llm=False,
    )
    assert report.conflicts
    assert report.terms_added[0].status == "candidate"
    assert "冲突" in (report.terms_added[0].note or "")


def test_llm_payload_parsing_strips_fences_and_uses_llm(store):
    raw = """```json
    {"terms": [{"source_term": "工作流", "target_term": "Workflow"}],
     "corrections": [{"source_span": "审批", "accepted": "Approval", "rejected": ["Examine"]}]}
    ```"""
    terms, corrections = parse_llm_payload(raw)
    assert terms[0]["target_term"] == "Workflow"
    assert corrections[0]["rejected"] == ["Examine"]

    class FakeLlm:
        name = "fake"
        model = "fake"

        def complete(self, messages, **kwargs):
            return raw

    service = LearningService(store, backend=FakeLlm())
    report = service.learn(
        LearnRequest(content="任意文本", brand="b", version="v1", title="llm"),
        allow_llm=True,
    )
    assert report.used_llm is True
    assert [item.source_term for item in report.terms_added] == ["工作流"]
    assert [item.source_span for item in report.corrections_added] == ["审批"]


def test_llm_failure_falls_back_to_rules(store):
    class BrokenLlm:
        name = "fake"
        model = "fake"

        def complete(self, messages, **kwargs):
            return "not json at all"

    service = LearningService(store, backend=BrokenLlm())
    report = service.learn(
        LearnRequest(content="成本中心 = Cost Center", brand="b", version="v1", title="x"),
        allow_llm=True,
    )
    assert report.used_llm is False
    assert any("仅保留规则抽取结果" in note for note in report.notes)
    assert [item.source_term for item in report.terms_added] == ["成本中心"]


def test_rule_parser_pairs_dictionary_three_column_rows():
    """数字字典常见三列行（代码|中文名|英文名）应配到中英那一对，而不是前两列。"""
    text = (
        "FDocumentNo | 单据编号 | Document Number\n"
        "FBillNo | 单据号 | Bill Number\n"
    )
    terms, _ = parse_pairs_by_rules(text, "zh", "en")
    pairs = {(item["source_term"], item["target_term"]) for item in terms}
    assert ("单据编号", "Document Number") in pairs
    assert ("单据号", "Bill Number") in pairs
    assert all(item["source_term"] not in ("FDocumentNo", "FBillNo") for item in terms)


class _FakeLLMBackend:
    name = "fake"

    def complete(self, messages, **kwargs):
        return '{"terms": [{"source_term": "应收单", "target_term": "Receivable"}], "corrections": []}'


def test_extract_merges_rule_and_llm_results():
    """模型结果与规则结果合并：显式对照行不因模型接管而丢失。"""
    from term_atelier.learning import extract_candidates

    terms, corrections, used_llm, notes = extract_candidates(
        SAMPLE_DOC, source_lang="zh", target_lang="en",
        backend=_FakeLLMBackend(), allow_llm=True,
    )
    assert used_llm is True
    pairs = {(item["source_term"], item["target_term"]) for item in terms}
    assert ("成本中心", "Cost Center") in pairs  # 规则
    assert ("应收单", "Receivable") in pairs     # 模型补充


def test_dictionary_html_table_pairs_full_document(store, tmp_path):
    """HTML 帮助手册/数字字典：表格按行保留配对关系，整篇逐行入库为候选。"""
    from term_atelier.docparse import _read_html

    html = tmp_path / "dict.html"
    html.write_text(
        "<html><body><h1>字段字典</h1><table>"
        "<tr><th>代码</th><th>中文名</th><th>英文名</th></tr>"
        "<tr><td>FNo</td><td>单据编号</td><td>Document Number</td></tr>"
        "<tr><td>FCost</td><td>成本中心</td><td>Cost Center</td></tr>"
        "</table><p>凭证不要翻译成 Certificate，应该翻译成 Voucher。</p></body></html>",
        encoding="utf-8",
    )
    text = _read_html(html)
    assert "FNo | 单据编号 | Document Number" in text

    service = LearningService(store, backend=None)
    report = service.learn(
        LearnRequest(content=text, brand="b", version="v1", title="字段字典"),
        allow_llm=False,
    )
    pairs = {(t.source_term, t.target_term) for t in report.terms_added}
    assert ("单据编号", "Document Number") in pairs
    assert ("成本中心", "Cost Center") in pairs
    assert any(c.source_span == "凭证" and c.accepted == "Voucher" for c in report.corrections_added)
