"""Guard tests: each guard is deterministic and offline."""

from __future__ import annotations

from term_atelier.guards import heuristic_quality, reject_guard, run_guards, term_consistency
from term_atelier.models import Correction, QualitySettings, TermEntry


def _correction(**changes) -> Correction:
    base = dict(
        brand="b", version="v1", source_lang="zh", target_lang="en",
        source_span="凭证", accepted="Voucher", rejected=["Certificate"],
        status="approved",
    )
    base.update(changes)
    return Correction(**base)


def _term(**changes) -> TermEntry:
    base = dict(
        brand="b", version="v1", source_lang="zh", target_lang="en",
        source_term="成本中心", target_term="Cost Center",
        status="approved",
    )
    base.update(changes)
    return TermEntry(**base)


def test_reject_guard_rewrites_rejected_rendering():
    report = reject_guard("Please check the Certificate.", [_correction()])
    assert report.status == "rewritten"
    assert report.translation == "Please check the Voucher."
    assert any("Certificate" in note for note in report.notes)


def test_reject_guard_is_case_insensitive():
    report = reject_guard("certificate not found", [_correction()])
    assert report.status == "rewritten"
    assert report.translation == "Voucher not found"


def test_reject_guard_degrades_when_replacement_cannot_change_text():
    # The rejected form is identical to the accepted one after normalisation:
    # replacement is a no-op, so the guard must not pretend it fixed anything.
    item = _correction(accepted="Certificate", rejected=["certificate"])
    report = reject_guard("Certificate", [item])
    assert report.status == "degraded"
    assert "无法安全改写" in report.notes[0]


def test_term_consistency_warns_on_missing_target():
    report = term_consistency("Check the cost centre.", [_term()])
    assert report.status == "clean"
    assert len(report.notes) == 1
    assert "Cost Center" in report.notes[0]


def test_term_consistency_accepts_alias_and_case_variants():
    term = _term(aliases=["Cost Centre"])
    assert term_consistency("Cost Centre is missing.", [term]).notes == []
    assert term_consistency("COST CENTER is missing.", [term]).notes == []


def test_heuristic_flags_empty_translation():
    report = heuristic_quality("原文", "   ")
    assert report.status == "degraded"
    assert report.notes == ["heuristic: 译文为空"]


def test_heuristic_flags_missing_numbers_and_ratio():
    report = heuristic_quality(
        "共 3 个订单，金额 1,200.50 元", "Order saved.",
        QualitySettings(min_ratio=1.0, max_ratio=5.0),
    )
    assert any("3" in note for note in report.notes)
    assert any("长度比" in note for note in report.notes)
    assert report.status == "degraded"


def test_heuristic_clean_when_numbers_preserved():
    report = heuristic_quality(
        "Order 12345 failed after 3 retries.",
        "Order 12345 failed after 3 retries.",
        QualitySettings(),
    )
    assert report.status == "clean"
    assert report.notes == []


def test_run_guards_combines_and_rewrites_before_consistency_check():
    translation, status, notes = run_guards(
        source="保存凭证时提示成本中心未启用",
        translation="Unable to save Certificate: Cost Center disabled",
        term_hits=[_term()],
        memory_hits=[_correction()],
    )
    assert status == "rewritten"
    assert "Voucher" in translation
    assert "Certificate" not in translation
    assert notes == ["reject-guard: \"Certificate\" 已改写为 \"Voucher\"（1 处）"]


def test_cross_script_length_ratio_is_lenient():
    # Typical zh -> en expansion (5.15 char ratio) must not be degraded.
    source = "请确认主生产计划已下达，检查物料需求计划的净需求与提前期，并在期末结账前审核凭证。"
    translation = (
        "Please confirm that the Master Production Schedule (MPS) has been released, "
        "check the Net Requirement and Lead Time in the Material Requirements Planning (MRP), "
        "and approve the Voucher before Period-end Closing."
    )
    report = heuristic_quality(source, translation, QualitySettings(), "zh", "en")
    assert report.status == "clean"
    assert not any("长度比" in note for note in report.notes)
