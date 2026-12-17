"""Orchestrator tests with a fake backend: no network, no model."""

from __future__ import annotations

from term_atelier.models import (
    Correction,
    PersonaInput,
    StyleExample,
    TermEntry,
    TranslationRequest,
)


def test_translate_injects_terms_corrections_and_persona(store, orchestrator, fake_backend):
    # This test verifies local-store injection; disable country plugins so the
    # assertions stay about the explicitly added entries only.
    orchestrator.plugins.set_enabled([])
    store.add_term(
        TermEntry(
            brand="b", version="v1", source_lang="zh", target_lang="en",
            domain="财务", source_term="成本中心", target_term="Cost Center", status="approved",
        )
    )
    store.add_correction(
        Correction(
            brand="b", version="v1", source_lang="zh", target_lang="en",
            source_span="凭证", accepted="Voucher", rejected=["Certificate"], status="approved",
        )
    )
    fake_backend.reply = "Please check the Cost Center for the Voucher."
    result = orchestrator.translate(
        TranslationRequest(
            text="请检查凭证的成本中心", brand="b", version="v1",
            show_prompt=True,
        )
    )
    assert result.translation == "Please check the Cost Center for the Voucher."
    assert result.guard_status == "clean"
    assert result.guard_notes == []
    assert [hit.source_term for hit in result.term_hits] == ["成本中心"]
    assert [hit.source_span for hit in result.memory_hits] == ["凭证"]
    assert result.persona is not None and result.persona.name == "正式支持邮件"
    system_prompt = fake_backend.calls[0][0]["content"]
    assert "成本中心 => Cost Center" in system_prompt
    assert "do not use: Certificate" in system_prompt
    assert "formal customer support email" in system_prompt
    assert result.prompt_system == system_prompt
    user_message = fake_backend.calls[0][1]
    assert user_message == {"role": "user", "content": "请检查凭证的成本中心"}


def test_translate_does_not_inject_candidates_or_other_brands(store, orchestrator, fake_backend):
    orchestrator.plugins.set_enabled([])
    store.add_term(
        TermEntry(
            brand="b", version="v1", source_lang="zh", target_lang="en",
            source_term="凭证", target_term="Voucher", status="candidate",
        )
    )
    store.add_term(
        TermEntry(
            brand="other_brand", version="v1", source_lang="zh", target_lang="en",
            source_term="凭证", target_term="Voucher", status="approved",
        )
    )
    result = orchestrator.translate(
        TranslationRequest(text="保存凭证", brand="b", version="v1")
    )
    assert result.term_hits == []
    assert "凭证" not in fake_backend.calls[0][0]["content"]
    assert "=>" not in fake_backend.calls[0][0]["content"]


def test_guard_runs_on_backend_output(store, orchestrator, fake_backend):
    store.add_correction(
        Correction(
            brand="b", version="v1", source_lang="zh", target_lang="en",
            source_span="凭证", accepted="Voucher", rejected=["Certificate"], status="approved",
        )
    )
    fake_backend.reply = "Unable to save Certificate."
    result = orchestrator.translate(
        TranslationRequest(text="保存凭证失败", brand="b", version="v1")
    )
    assert result.guard_status == "rewritten"
    assert result.translation == "Unable to save Voucher."
    assert result.guard_notes[0].startswith("reject-guard")


def test_teach_then_translate_closes_the_loop(store, orchestrator, fake_backend):
    fake_backend.reply = "The Certificate is invalid, please check it and try again."
    before = orchestrator.translate(
        TranslationRequest(text="保存凭证时提示凭证无效，请检查后重试", brand="b", version="v1")
    )
    assert before.guard_status == "clean"
    item = orchestrator.teach(
        source_text="凭证", bad_translation="Certificate", good_translation="Voucher",
        brand="b", version="v1", approve=True,
    )
    assert item.status == "approved"
    after = orchestrator.translate(
        TranslationRequest(text="保存凭证时提示凭证无效，请检查后重试", brand="b", version="v1")
    )
    assert after.guard_status == "rewritten"
    assert "The Voucher is invalid" in after.translation


def test_taught_correction_stays_candidate_until_approved(store, orchestrator, fake_backend):
    orchestrator.teach(
        source_text="凭证", bad_translation="Certificate", good_translation="Voucher",
        brand="b", version="v1",
    )
    assert store.list_corrections("b", "v1", status="candidate")
    result = orchestrator.translate(
        TranslationRequest(text="凭证无效", brand="b", version="v1")
    )
    assert result.memory_hits == []


def test_persona_is_editable_and_used_in_prompt(store, orchestrator, fake_backend):
    persona = orchestrator.save_persona(
        PersonaInput(
            name="海外运维 英文",
            brand="kingdee_cloud_star",
            version="v8",
            lang_pair="zh-en",
            tone="casual",
            system_prompt="You are a friendly overseas support engineer.",
            examples=[StyleExample(source="保存失败", target="Couldn't save it.")],
        )
    )
    fake_backend.reply = "ok"
    orchestrator.translate(
        TranslationRequest(
            text="保存失败", brand="b", version="v1", persona_id=persona.id
        )
    )
    system = fake_backend.calls[0][0]["content"]
    assert "friendly overseas support engineer" in system
    assert "conversational register" in system
    assert "Couldn't save it." in system


def test_builtin_persona_is_editable_but_stays_undeletable(store, orchestrator):
    saved = orchestrator.save_persona(
        PersonaInput(
            id="persona_erp_consultant", name="x", system_prompt="hijack",
        )
    )
    # Built-in personas are local data: their text can be tuned, but they
    # remain readonly so they can never be deleted.
    assert saved.readonly is True
    assert saved.system_prompt == "hijack"
    assert store.delete_persona("persona_erp_consultant") is False


def test_add_term_candidate_by_default_then_approve(store, orchestrator, fake_backend):
    orchestrator.plugins.set_enabled([])
    entry = orchestrator.add_term(
        source_term="反审核", target_term="Unapprove",
        brand="b", version="v1",
    )
    assert entry.status == "candidate"
    fake_backend.reply = "Unapprove failed"
    result = orchestrator.translate(
        TranslationRequest(text="反审核失败", brand="b", version="v1")
    )
    assert result.term_hits == []
    store.update_term(entry.id, status="approved")
    result = orchestrator.translate(
        TranslationRequest(text="反审核失败", brand="b", version="v1")
    )
    assert [hit.source_term for hit in result.term_hits] == ["反审核"]


def test_overlapping_terms_are_suppressed_in_favor_of_longest(store, orchestrator, fake_backend):
    from term_atelier.models import TermEntry

    orchestrator.plugins.set_enabled([])
    for source, target in [
        ("生产计划", "Production Plan"),
        ("主生产计划", "Master Production Schedule (MPS)"),
        ("结账", "Period Close"),
        ("期末结账", "Period-end Closing"),
    ]:
        store.add_term(
            TermEntry(
                brand="b", version="v1", source_lang="zh", target_lang="en",
                source_term=source, target_term=target, status="approved",
            )
        )
    fake_backend.reply = "Please check the Master Production Schedule (MPS) before Period-end Closing."
    result = orchestrator.translate(
        TranslationRequest(text="请检查主生产计划，并在期末结账前确认。", brand="b", version="v1")
    )
    sources = [hit.source_term for hit in result.term_hits]
    assert "主生产计划" in sources
    assert "生产计划" not in sources
    assert "期末结账" in sources
    assert "结账" not in sources
    assert result.guard_status == "clean"
    assert result.guard_notes == []


def test_markdown_source_gets_structure_preservation_rule():
    from term_atelier.prompt import build_messages

    md = "# 标题\n\n| 字段 | 说明 |\n| --- | --- |\n| 单号 | 唯一编号 |\n\n- 列表项 **加粗**"
    msgs = build_messages(
        text=md, source_lang="zh", target_lang="en",
        persona=None, term_hits=[], memory_hits=[],
    )
    assert "Markdown markup" in msgs[0]["content"]

    plain = "库存管理模块的单据流转说明，包含采购入库与销售出库。"
    msgs2 = build_messages(
        text=plain, source_lang="zh", target_lang="en",
        persona=None, term_hits=[], memory_hits=[],
    )
    assert "Markdown markup" not in msgs2[0]["content"]
