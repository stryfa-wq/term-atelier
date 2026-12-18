"""Learning pipeline: document/chat text -> candidate terms and corrections.

Extraction favours recall; the review queue is the precision barrier.  When a
real LLM backend is configured its JSON output is used; otherwise (demo backend
or unparsable output) a small pattern extractor handles explicit pairs such as
``成本中心 = Cost Center``, ``成本中心 → Cost Center``, ``成本中心（Cost Center）``
and chat-style ``……译为……`` / ``不要译成……`` phrases.
"""

from __future__ import annotations

import json
import re

from .backends.base import BackendError
from .models import Correction, Document, LearnRequest, LearningReport, TermEntry
from .normalize import normalize, squeeze
from .prompt import build_learning_messages

# ------------------------------------------------------------------ rule parser
_PAIR_PATTERNS = [
    re.compile(r"^\s*[-*•\d.]*\s*([^=→:：\t|（(]{1,80}?)\s*(?:=|→|->|=>|:|\t|\|)\s*(.+?)\s*$"),
    re.compile(r"^\s*[-*•\d.]*\s*([^（(]{1,80}?)\s*[（(]\s*([A-Za-z][^)）]{1,80}?)\s*[)）]\s*$"),
]
_CORRECTION_PATTERNS = [
    re.compile(
        r"([^，。；\n]{1,40}?)\s*(?:不要|别|不能)\s*(?:翻译成|译成|译为|叫|写成|用)\s*[「\"“']?([^」\"”'，。；\n]{1,60})[」\"”']?"
        r"\s*[，,；;]?\s*(?:应该|应|要|而应|请)?\s*(?:翻译成|译成|译为|叫|写成|用)\s*[「\"“']?([^」\"”'，。；\n]{1,60})[」\"”']?"
    ),
    re.compile(
        r"([^，。；\n]{1,40}?)\s*(?:应该|应|请)?\s*(?:翻译成|译成|译为|称为|叫做|写作)\s*[「\"“']?([^」\"”'，。；\n]{1,60})[」\"”']?"
    ),
]
_LATIN = re.compile(r"[A-Za-z]")
_CJK = re.compile(r"[\u3400-\u9fff]")


def parse_pairs_by_rules(content: str, source_lang: str, target_lang: str) -> tuple[list[dict], list[dict]]:
    """Return raw candidate dicts (terms, corrections) from explicit patterns."""
    terms: list[dict] = []
    corrections: list[dict] = []
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith("//"):
            continue
        line = re.sub(r"^[-*•\u2022]\s+", "", line).lstrip("| ").rstrip(" |")
        # Split table rows into cells for "source | target" pairs.
        if "|" in line:
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            # 三列以上的字典表（代码|中文名|英文名）：扫相邻列，取第一对
            # 符合语言方向的（源语言列 → 目标语言列），而不是死拿前两列
            for i in range(len(cells) - 1):
                source, target = cells[i], cells[i + 1]
                if not source or not target or set(source) <= set("-: "):
                    continue
                if _looks_like_pair(source, target, source_lang, target_lang):
                    terms.append({"source_term": source, "target_term": target})
                    break
            continue
        matched = False
        for pattern in _PAIR_PATTERNS:
            match = pattern.match(line)
            if not match:
                continue
            source, target = squeeze(match.group(1)), squeeze(match.group(2))
            # Strip a trailing note after " - " or " # ".
            target = re.split(r"\s+[-–—]\s+|#", target, maxsplit=1)[0].strip()
            if _looks_like_pair(source, target, source_lang, target_lang):
                terms.append({"source_term": source, "target_term": target})
                matched = True
                break
        if matched:
            continue
        for pattern in _CORRECTION_PATTERNS:
            match = pattern.search(line)
            if not match:
                continue
            span = squeeze(match.group(1))
            if len(match.groups()) == 3:
                rejected = squeeze(match.group(2))
                accepted = squeeze(match.group(3))
            else:
                accepted = squeeze(match.group(2))
                rejected = ""
            if not span or not accepted or normalize(span) == normalize(accepted):
                continue
            if not _LATIN.search(accepted) and not _CJK.search(accepted):
                continue
            corrections.append(
                {
                    "source_span": span,
                    "accepted": accepted,
                    "rejected": [rejected] if rejected and normalize(rejected) != normalize(accepted) else [],
                }
            )
            break
    return terms, corrections


def _looks_like_pair(source: str, target: str, source_lang: str, target_lang: str) -> bool:
    if not source or not target or len(source) > 80 or len(target) > 120:
        return False
    if normalize(source) == normalize(target):
        return False
    # The source should carry the source language's script, the target the target's.
    if source_lang == "zh" and not _CJK.search(source):
        return False
    if target_lang == "en" and not _LATIN.search(target):
        return False
    if _CJK.search(target) and target_lang != "zh":
        # A Chinese target for a non-Chinese target language is usually a note.
        return False
    return True


# --------------------------------------------------------------- LLM parsing
def _strip_fences(text: str) -> str:
    value = text.strip()
    if value.startswith("```"):
        value = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", value)
        value = re.sub(r"\s*```$", "", value)
    start = value.find("{")
    end = value.rfind("}")
    if start != -1 and end > start:
        value = value[start : end + 1]
    return value


def parse_llm_payload(text: str) -> tuple[list[dict], list[dict]]:
    payload = json.loads(_strip_fences(text))
    if not isinstance(payload, dict):
        raise ValueError("not an object")
    terms = [item for item in payload.get("terms") or [] if isinstance(item, dict)]
    corrections = [item for item in payload.get("corrections") or [] if isinstance(item, dict)]
    return terms, corrections


# --------------------------------------------------------------- public API
def extract_candidates(
    content: str,
    *,
    source_lang: str,
    target_lang: str,
    backend=None,
    allow_llm: bool = True,
) -> tuple[list[dict], list[dict], bool, list[str]]:
    """Return (terms, corrections, used_llm, notes)."""
    notes: list[str] = []
    # 规则抽取永远先跑：显式的对照行/表格行是逐行全量的，不受模型上下文限制；
    # 模型结果只做合并补充（召回优先，审核队列把关精度）
    rule_terms, rule_corrections = parse_pairs_by_rules(content, source_lang, target_lang)
    if allow_llm and backend is not None and getattr(backend, "name", "") != "mock":
        try:
            raw = backend.complete(
                build_learning_messages(content, source_lang, target_lang),
                source_text=content,
                target_lang=target_lang,
                learning=True,
                task="learn",
            )
            terms, corrections = parse_llm_payload(raw)
            if terms or corrections:
                merged_terms, merged_corrections = _merge_candidates(
                    rule_terms, rule_corrections, terms, corrections,
                )
                return merged_terms, merged_corrections, True, notes
            notes.append("模型未抽取到候选，仅保留规则抽取结果。")
        except (BackendError, ValueError, json.JSONDecodeError, TypeError) as exc:
            notes.append(f"模型抽取失败（{type(exc).__name__}: {exc}），仅保留规则抽取结果。")
        except Exception as exc:  # noqa: BLE001 - learning must not crash
            notes.append(f"模型抽取异常（{type(exc).__name__}: {exc}），仅保留规则抽取结果。")
    return rule_terms, rule_corrections, False, notes


def _merge_candidates(
    rule_terms: list[dict], rule_corrections: list[dict],
    llm_terms: list[dict], llm_corrections: list[dict],
) -> tuple[list[dict], list[dict]]:
    """规则结果在前（逐字来自原文），模型结果按归一化键去重后补充。"""
    def key(item: dict, a: str, b: str) -> str:
        return f"{normalize(str(item.get(a) or ''))}\u0000{normalize(str(item.get(b) or ''))}"

    seen_t = {key(item, "source_term", "target_term") for item in rule_terms}
    terms = list(rule_terms)
    for item in llm_terms:
        k = key(item, "source_term", "target_term")
        if k not in seen_t:
            seen_t.add(k)
            terms.append(item)
    seen_c = {key(item, "source_span", "accepted") for item in rule_corrections}
    corrections = list(rule_corrections)
    for item in llm_corrections:
        k = key(item, "source_span", "accepted")
        if k not in seen_c:
            seen_c.add(k)
            corrections.append(item)
    return terms, corrections


def _conflict_note(existing: list, field_source: str, field_target: str, value: str) -> str:
    targets = sorted({getattr(item, field_target) for item in existing})
    return f"冲突：同一原文已有译法 {', '.join(targets)}，本次候选为 {value}，请人工确认。"


class LearningService:
    """Turns a LearnRequest into stored candidate entries."""

    def __init__(self, store, backend=None) -> None:
        self.store = store
        self.backend = backend

    def learn(self, request: LearnRequest, *, allow_llm: bool = True) -> LearningReport:
        document = self.store.add_document(
            Document(
                brand=request.brand,
                version=request.version,
                project=request.project,
                title=request.title,
                kind=request.kind,
                source_lang=request.source_lang,
                target_lang=request.target_lang,
                content=request.content,
            )
        )
        report = LearningReport(document_id=document.id, title=request.title)
        raw_terms, raw_corrections, used_llm, notes = extract_candidates(
            request.content,
            source_lang=request.source_lang,
            target_lang=request.target_lang,
            backend=self.backend,
            allow_llm=allow_llm,
        )
        report.used_llm = used_llm
        report.notes.extend(notes)
        if not raw_terms and not raw_corrections:
            report.notes.append("没有抽取到明确的术语或纠错候选；可尝试补充“原文 = 译文”或“原文（译文）”形式的文本。")
        self._store_terms(request, raw_terms, report)
        self._store_corrections(request, raw_corrections, report)
        self.store.mark_document_learned(document.id)
        return report

    def _store_terms(self, request: LearnRequest, raw_terms: list[dict], report: LearningReport) -> None:
        existing = self.store.list_terms(
            request.brand, request.version, request.source_lang, request.target_lang,
            project=request.project,
        )
        seen_new: dict[str, str] = {}
        for item in raw_terms:
            source = squeeze(str(item.get("source_term") or ""))
            target = squeeze(str(item.get("target_term") or ""))
            if not source or not target:
                continue
            source_lang = str(item.get("source_lang") or request.source_lang)
            target_lang = str(item.get("target_lang") or request.target_lang)
            if source_lang != request.source_lang or target_lang != request.target_lang:
                report.notes.append(f"跳过语言对不匹配的候选：{source} => {target}")
                continue
            norm_source = normalize(source)
            same_target = [
                entry for entry in existing
                if normalize(entry.source_term) == norm_source and normalize(entry.target_term) == normalize(target)
            ]
            if same_target or seen_new.get(norm_source) == normalize(target):
                report.duplicates.append(f"{source} => {target}")
                continue
            different = [
                entry for entry in existing
                if normalize(entry.source_term) == norm_source and normalize(entry.target_term) != normalize(target)
            ]
            note = str(item.get("note") or "") or None
            if different:
                note = _conflict_note(different, "source_term", "target_term", target)
                report.conflicts.append(f"{source}：已有 {different[0].target_term}，新候选 {target}")
            entry = self.store.add_term(
                TermEntry(
                    brand=request.brand,
                    version=request.version,
                    project=request.project,
                    source_lang=request.source_lang,
                    target_lang=request.target_lang,
                    domain=item.get("domain") or request.domain,
                    source_term=source,
                    target_term=target,
                    source_ref=f"document:{report.document_id}",
                    note=note,
                    status="candidate",
                    origin="learned",
                )
            )
            report.terms_added.append(entry)
            existing.append(entry)
            seen_new[norm_source] = normalize(target)

    def _store_corrections(self, request: LearnRequest, raw_corrections: list[dict], report: LearningReport) -> None:
        existing = self.store.list_corrections(
            request.brand, request.version, request.source_lang, request.target_lang,
            project=request.project,
        )
        for item in raw_corrections:
            span = squeeze(str(item.get("source_span") or ""))
            accepted = squeeze(str(item.get("accepted") or ""))
            if not span or not accepted:
                continue
            rejected_raw = item.get("rejected") or []
            rejected = [squeeze(str(value)) for value in rejected_raw if squeeze(str(value))]
            norm_span = normalize(span)
            same = [
                entry for entry in existing
                if normalize(entry.source_span) == norm_span and normalize(entry.accepted) == normalize(accepted)
            ]
            if same:
                report.duplicates.append(f"{span} => {accepted}")
                continue
            different = [
                entry for entry in existing
                if normalize(entry.source_span) == norm_span and normalize(entry.accepted) != normalize(accepted)
            ]
            note = str(item.get("note") or "") or None
            if different:
                note = _conflict_note(different, "source_span", "accepted", accepted)
                report.conflicts.append(f"{span}：已有 {different[0].accepted}，新候选 {accepted}")
            entry = self.store.add_correction(
                Correction(
                    brand=request.brand,
                    version=request.version,
                    project=request.project,
                    source_lang=request.source_lang,
                    target_lang=request.target_lang,
                    domain=item.get("domain") or request.domain,
                    source_span=span,
                    accepted=accepted,
                    rejected=rejected,
                    source_ref=f"document:{report.document_id}",
                    note=note,
                    status="candidate",
                    origin="learned",
                )
            )
            report.corrections_added.append(entry)
            existing.append(entry)
