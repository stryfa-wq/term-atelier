"""Prompt assembly: persona + task + terms + corrections + plugin addenda."""

from __future__ import annotations

import re

from .models import Correction, Persona, StyleExample, TermEntry

# 常见 Markdown 标记：标题/列表/表格/代码围栏/加粗/链接，出现任意一个即启用保形规则
_MD_MARK = re.compile(r"(?m)^(?:#{1,6}\s|[-*+]\s|\d+[.)]\s|\|)|```|\*\*|_{2}|\[[^\]]+\]\([^)]+\)")
_MD_RULE = (
    "The source contains Markdown markup. Keep the document structure identical to the source: "
    "heading levels (#), list markers (-, *, 1.), table pipes and separator rows (| --- |), "
    "bold/italic (**text**, _text_), inline code and code fences, links [text](url), images and "
    "blank-line paragraph breaks must stay exactly where they are, with the same count and nesting. "
    "Translate only the human-language text inside those markers; never add or remove markup."
)

LANG_NAMES = {
    "zh": "Chinese",
    "en": "English",
    "de": "German",
    "fr": "French",
    "es": "Spanish",
    "ja": "Japanese",
    "ko": "Korean",
    "ru": "Russian",
    "pt": "Portuguese",
    "it": "Italian",
    "ar": "Arabic",
    "vi": "Vietnamese",
    "th": "Thai",
    "id": "Indonesian",
    "ms": "Malay",
    "tr": "Turkish",
    "nl": "Dutch",
    "pl": "Polish",
}

REGISTER_HINT = {
    "formal": "Use a formal, professional register.",
    "casual": "Use a natural, conversational register suitable for chat or support replies.",
    "technical": "Use a precise technical documentation register.",
}


def language_name(code: str) -> str:
    return LANG_NAMES.get(code.lower(), code)


def build_system_prompt(
    *,
    persona: Persona | None,
    source_lang: str,
    target_lang: str,
    term_hits: list[TermEntry],
    memory_hits: list[Correction],
    plugin_addenda: list[tuple[str, str]] | None = None,
    examples: list[StyleExample] | None = None,
    semantic_terms: list[TermEntry] | None = None,
    history_examples: list[StyleExample] | None = None,
    prev_source: str | None = None,
    prev_translation: str | None = None,
    doc_terms: list[dict[str, str]] | None = None,
    source_text: str | None = None,
) -> str:
    sections: list[str] = []
    if persona is not None:
        sections.append(persona.system_prompt.strip())
        sections.append(REGISTER_HINT.get(persona.tone, ""))
    else:
        sections.append(
            "You are a professional ERP translator. Produce an accurate, natural translation."
        )
    sections.append(
        f"Translate from {language_name(source_lang)} into {language_name(target_lang)}. "
        "Output only the translation; do not add explanations, notes or quotation marks. "
        "Preserve formatting, numbering, placeholders, code identifiers, menu paths, error codes and URLs exactly."
    )
    # 原文含 Markdown 标记时显式要求保形：译文结构与原文一致（标题/列表/表格/加粗/代码/链接原样保留）
    if source_text and _MD_MARK.search(source_text):
        sections.append(_MD_RULE)
    if term_hits:
        lines = ["Use these approved terms exactly when their source form appears:"]
        for term in term_hits:
            extras = [f"domain: {term.domain}"] if term.domain else []
            if term.aliases:
                extras.append("acceptable variants: " + ", ".join(term.aliases))
            suffix = f" ({'; '.join(extras)})" if extras else ""
            lines.append(f"- {term.source_term} => {term.target_term}{suffix}")
        sections.append("\n".join(lines))
    if memory_hits:
        lines = ["Apply these reviewed corrections from earlier work:"]
        for item in memory_hits:
            if item.source_span == "*":
                # 全局规则（AI 提炼、人工启用）：直接作为一条指令注入
                lines.append(f"- {item.accepted}")
                continue
            rejected = ", ".join(item.rejected)
            line = f"- When the source contains \"{item.source_span}\", use \"{item.accepted}\""
            if rejected:
                line += f"; do not use: {rejected}"
            if item.note:
                line += f" ({item.note})"
            lines.append(line)
        sections.append("\n".join(lines))
    for name, addendum in plugin_addenda or []:
        text = addendum.strip()
        if text:
            sections.append(f"[Plugin: {name}]\n{text}")
    if semantic_terms:
        lines = ["Possibly relevant terms found by semantic recall — use them only if the source genuinely refers to these concepts:"]
        for term in semantic_terms:
            lines.append(f"- {term.source_term} => {term.target_term}")
        sections.append("\n".join(lines))
    if doc_terms:
        lines = [
            "Document glossary (the whole document uses these renderings; keep them consistent even if this segment only contains part of a term):"
        ]
        for item in doc_terms:
            src_term = item.get("source", "")
            dst_term = item.get("target", "")
            if src_term and dst_term:
                lines.append(f"- {src_term} => {dst_term}")
        sections.append("\n".join(lines))
    if prev_source or prev_translation:
        lines = [
            "This segment is part of a longer document. Previous segment (for context and continuity only — do NOT re-translate it, do NOT repeat it in your output):"
        ]
        if prev_source:
            lines.append(f"Previous source:\n{prev_source.strip()}")
        if prev_translation:
            lines.append(f"Previous translation:\n{prev_translation.strip()}")
        lines.append("Keep pronouns, references (\"it\", \"this field\", \"the above\"), tense and wording consistent with the previous translation. Translate ONLY the new source segment.")
        sections.append("\n".join(lines))
    if history_examples:
        lines = ["Recent approved translations for similar tickets — match their style and wording:"]
        for example in history_examples:
            lines.append(f"Source: {example.source}\nTranslation: {example.target}")
        sections.append("\n".join(lines))
    if examples:
        lines = ["Match the style of these examples:"]
        for example in examples:
            lines.append(f"Source: {example.source}\nTranslation: {example.target}")
        sections.append("\n".join(lines))
    return "\n\n".join(part for part in sections if part and part.strip())


def build_messages(
    *,
    text: str,
    source_lang: str,
    target_lang: str,
    persona: Persona | None,
    term_hits: list[TermEntry],
    memory_hits: list[Correction],
    plugin_addenda: list[tuple[str, str]] | None = None,
    semantic_terms: list[TermEntry] | None = None,
    history_examples: list[StyleExample] | None = None,
    prev_source: str | None = None,
    prev_translation: str | None = None,
    doc_terms: list[dict[str, str]] | None = None,
) -> list[dict[str, str]]:
    examples = list(persona.examples) if persona is not None else []
    system = build_system_prompt(
        persona=persona,
        source_lang=source_lang,
        target_lang=target_lang,
        term_hits=term_hits,
        memory_hits=memory_hits,
        plugin_addenda=plugin_addenda,
        examples=examples,
        semantic_terms=semantic_terms,
        history_examples=history_examples,
        prev_source=prev_source,
        prev_translation=prev_translation,
        doc_terms=doc_terms,
        source_text=text,
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": text},
    ]


LEARNING_SYSTEM_PROMPT = """You extract terminology and correction candidates from ERP technical documents or team chat.
Read the text and return ONLY a JSON object with this shape:
{
  "terms": [{"source_term": "...", "target_term": "...", "source_lang": "zh", "target_lang": "en", "domain": "optional", "note": "optional"}],
  "corrections": [{"source_span": "...", "accepted": "...", "rejected": ["..."], "source_lang": "zh", "target_lang": "en", "note": "optional"}]
}
Rules:
- Only include items that are actually supported by the text.
- Keep source terms in their original language; do not invent translations you cannot justify from the text.
- For corrections, list alternative translations that appeared and were rejected, if any.
- If nothing is found, return {"terms": [], "corrections": []}.
- No markdown fences, no commentary."""


def build_learning_messages(content: str, source_lang: str, target_lang: str) -> list[dict[str, str]]:
    user = (
        f"Source language: {source_lang}; target language: {target_lang}.\n"
        f"Extract from this text:\n\n{content}"
    )
    return [
        {"role": "system", "content": LEARNING_SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]


POLISH_SYSTEM_PROMPT = """You rewrite a raw ERP support message before it gets translated.
Rules:
- Keep the SAME language as the input; do NOT translate.
- Keep every number, error code, product name, menu path and code identifier exactly.
- Make it clear and well structured; fix typos and broken punctuation.
- Add the politeness a customer-facing message needs in that culture: a short
  greeting, please/thank-you where natural — without changing the meaning or
  adding facts.
- Output ONLY the rewritten text, no explanations, no quotes."""


def build_polish_messages(
    *, text: str, source_lang: str, persona=None, style_instruction: str = ""
) -> list[dict[str, str]]:
    system = POLISH_SYSTEM_PROMPT
    if style_instruction:
        system += f"\n\nScenario: {style_instruction.strip()}"
    if persona is not None and persona.system_prompt:
        system += f"\n\nVoice to follow: {persona.system_prompt.strip()[:400]}"
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": text},
    ]
