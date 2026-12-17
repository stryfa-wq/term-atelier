"""Deterministic post-translation guards.

They never call a model.  Each returns (translation, notes, status) where
status is the strongest issue seen: clean < rewritten < degraded.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .models import Correction, GuardStatus, QualitySettings, TermEntry
from .normalize import contains, extract_numbers, has_cjk, normalize

_STATUS_ORDER = {"clean": 0, "rewritten": 1, "degraded": 2}


def _worse(a: GuardStatus, b: GuardStatus) -> GuardStatus:
    return a if _STATUS_ORDER[a] >= _STATUS_ORDER[b] else b


@dataclass
class GuardReport:
    translation: str
    status: GuardStatus = "clean"
    notes: list[str] = field(default_factory=list)


def _replace_case_insensitive(text: str, form: str, replacement: str) -> tuple[str, int]:
    if not form:
        return text, 0
    pattern = re.compile(re.escape(form), flags=re.IGNORECASE)
    return pattern.subn(lambda _m: replacement, text)


def reject_guard(translation: str, memory_hits: list[Correction]) -> GuardReport:
    """Replace rejected renderings with the accepted one; flag when unsafe."""
    text = translation
    notes: list[str] = []
    status: GuardStatus = "clean"
    for item in memory_hits:
        for bad in item.rejected:
            if not bad or not contains(text, bad):
                continue
            new_text, count = _replace_case_insensitive(text, bad, item.accepted)
            if count and normalize(new_text) != normalize(text):
                text = new_text
                notes.append(f"reject-guard: \"{bad}\" 已改写为 \"{item.accepted}\"（{count} 处）")
                status = _worse(status, "rewritten")
            else:
                notes.append(
                    f"reject-guard: rejected 译法 \"{bad}\" 复现，但无法安全改写（源片段 \"{item.source_span}\"）"
                )
                status = _worse(status, "degraded")
    return GuardReport(translation=text, status=status, notes=notes)


def term_consistency(translation: str, term_hits: list[TermEntry]) -> GuardReport:
    """Warn when a required target term (or an alias) is absent."""
    notes: list[str] = []
    for term in term_hits:
        forms = [term.target_term, *term.aliases]
        if not any(contains(translation, form) for form in forms):
            notes.append(
                f"term-consistency: 译文未出现术语 \"{term.source_term}\" 的规定译法 "
                f"\"{term.target_term}\""
            )
    return GuardReport(translation=translation, status="clean", notes=notes)


def heuristic_quality(
    source: str,
    translation: str,
    settings: QualitySettings | None = None,
    source_lang: str | None = None,
    target_lang: str | None = None,
) -> GuardReport:
    """Empty output, lost numbers, and a length ratio outside the configured band."""
    cfg = settings or QualitySettings()
    notes: list[str] = []
    status: GuardStatus = "clean"
    if not translation.strip():
        return GuardReport(
            translation=translation,
            status="degraded",
            notes=["heuristic: 译文为空"],
        )
    source_numbers = extract_numbers(source)
    target_numbers = extract_numbers(translation)
    missing = [n for n in source_numbers if n not in target_numbers]
    if missing:
        notes.append(f"heuristic: 数字可能未保留：{', '.join(missing[:5])}")
    src_len = max(len(source.strip()), 1)
    tgt_len = len(translation.strip())
    ratio = tgt_len / src_len
    # Character counts are not comparable across scripts: Chinese -> English
    # legitimately expands 4-6x (each CJK char becomes a Latin word plus
    # spaces).  Widen the band for cross-script pairs instead of treating a
    # normal translation as degraded.
    min_ratio, max_ratio = cfg.min_ratio, cfg.max_ratio
    if has_cjk(source) and not has_cjk(translation):
        max_ratio = cfg.max_ratio * 2.0
    elif not has_cjk(source) and has_cjk(translation):
        min_ratio = cfg.min_ratio * 0.5
    if ratio < min_ratio:
        notes.append(f"heuristic: 译文长度比 {ratio:.2f} 低于阈值 {min_ratio:g}")
        status = _worse(status, "degraded")
    elif ratio > max_ratio:
        notes.append(f"heuristic: 译文长度比 {ratio:.2f} 高于阈值 {max_ratio:g}")
        status = _worse(status, "degraded")
    return GuardReport(translation=translation, status=status, notes=notes)


def run_guards(
    *,
    source: str,
    translation: str,
    term_hits: list[TermEntry],
    memory_hits: list[Correction],
    quality: QualitySettings | None = None,
    source_lang: str | None = None,
    target_lang: str | None = None,
    banned: list | None = None,
    country: str | None = None,
) -> tuple[str, GuardStatus, list[str]]:
    status: GuardStatus = "clean"
    notes: list[str] = []
    text = translation
    reject_report = reject_guard(text, memory_hits)
    text = reject_report.translation
    status = _worse(status, reject_report.status)
    notes.extend(reject_report.notes)
    consistency = term_consistency(text, term_hits)
    status = _worse(status, consistency.status)
    notes.extend(consistency.notes)
    quality_report = heuristic_quality(source, text, quality, source_lang, target_lang)
    status = _worse(status, quality_report.status)
    notes.extend(quality_report.notes)
    banned_report = banned_word_guard(text, banned or [], country)
    status = _worse(status, banned_report.status)
    notes.extend(banned_report.notes)
    return text, status, notes


def banned_word_guard(translation: str, banned: list, country: str | None) -> GuardReport:
    """Flag locale-specific forbidden words (e.g. over-casual US support).

    Entries apply when their country matches the selected country or is "*".
    Word matching is case-insensitive with word boundaries for latin words,
    plain containment for CJK.
    """
    notes: list[str] = []
    selected = [b for b in banned if (b.country in ("*", "") or not b.country
                                      or (country and b.country.upper() == country.upper()))]
    if not selected or not translation.strip():
        return GuardReport(translation=translation, status="clean", notes=notes)
    lowered = translation.lower()
    hits: list[str] = []
    for item in selected:
        word = (item.word or "").strip()
        if not word:
            continue
        if word.isascii():
            pattern = re.compile(r"\b" + re.escape(word.lower()) + r"\b", re.IGNORECASE)
            found = bool(pattern.search(translation))
        else:
            found = word.lower() in lowered
        if found:
            scope = "所有地区" if item.country in ("*", "") else item.country
            hits.append(f"{word}（{scope}{('：' + item.note) if item.note else ''}）")
    if not hits:
        return GuardReport(translation=translation, status="clean", notes=notes)
    return GuardReport(
        translation=translation, status="degraded",
        notes=["目标地区禁词命中：" + "、".join(hits) + "——建议改写后重新翻译"],
    )
