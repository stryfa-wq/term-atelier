"""Thin orchestrator: retrieve -> prompt -> backend -> guards -> result."""

from __future__ import annotations

from pathlib import Path

from .backends.base import BackendError, LLMBackend, build_backend
from .config import load_config
from .guards import run_guards
from .knowledge import KIND_CORRECTION, KIND_HISTORY, KIND_TERM, KnowledgeIndex
from .learning import LearningService, _strip_fences
from .models import (
    AppConfig,
    Correction,
    HistoryEntry,
    LearnRequest,
    LearningReport,
    Persona,
    PersonaDistillRequest,
    PersonaInput,
    QualitySettings,
    StyleExample,
    TermEntry,
    TranslationRequest,
    TranslationResult,
)
from .normalize import lang_pair, normalize, pair_matches
from .plugins import PluginManager
from .prompt import build_messages
from .store import Store


class Orchestrator:
    def __init__(
        self,
        store: Store,
        backend: LLMBackend,
        *,
        config: AppConfig | None = None,
        plugin_root: Path | None = None,
    ) -> None:
        self.store = store
        self.backend = backend
        self.config = config or AppConfig()
        self.plugin_root = plugin_root
        self.plugins = PluginManager(
            plugin_root or Path("plugins"), self.config.enabled_plugins
        )
        self.knowledge = KnowledgeIndex(store, lambda: self.config.embedding)

    # ------------------------------------------------------------- translate
    def build_context(self, request: TranslationRequest) -> dict:
        """Retrieve all deterministic assets. Shared by translate and the agent loop."""
        pair = lang_pair(request.source_lang, request.target_lang)
        term_hits = self.store.retrieve_terms(
            request.brand, request.version, request.source_lang, request.target_lang,
            request.text, request.domain, project=request.project,
        )
        memory_hits = self.store.retrieve_corrections(
            request.brand, request.version, request.source_lang, request.target_lang,
            request.text, request.domain, project=request.project,
        )
        plugins = self.plugins.enabled_for(
            brand=request.brand, version=request.version,
            source_lang=request.source_lang, target_lang=request.target_lang,
        )
        plugin_terms = self.plugins.terms_for(
            brand=request.brand, version=request.version,
            source_lang=request.source_lang, target_lang=request.target_lang,
        )
        # A local (store) term wins over a plugin term for the same source form.
        seen = {term.id for term in term_hits}
        local_sources = {normalize(term.source_term) for term in term_hits}
        for term in plugin_terms:
            if normalize(term.source_term) in local_sources:
                continue
            if term.id not in seen and any(
                _contains(request.text, form) for form in [term.source_term, *term.aliases]
            ):
                term_hits.append(term)
                seen.add(term.id)
                local_sources.add(normalize(term.source_term))
        term_hits.sort(key=lambda item: len(item.source_term), reverse=True)
        # Longest match wins: if "主生产计划" matched, the contained "生产计划"
        # should not be injected or consistency-checked separately.
        term_hits = _longest_matches(request.text, term_hits)
        retrieval = self.config.retrieval
        # Score by occurrences x source-form length so the most load-bearing
        # terms survive the cap; then hard-cap what gets injected.
        norm_text = normalize(request.text)

        def term_score(term: TermEntry) -> int:
            forms = [normalize(term.source_term), *(normalize(a) for a in term.aliases)]
            occurrences = sum(norm_text.count(form) for form in forms if form)
            return max(occurrences, 1) * max(len(normalize(term.source_term)), 1)

        term_hits.sort(key=term_score, reverse=True)
        truncated_terms = len(term_hits) > retrieval.max_terms
        term_hits = term_hits[:retrieval.max_terms]

        # Semantic recall (optional): advisory terms + near-duplicate corrections.
        semantic_terms: list[TermEntry] = []
        if self.knowledge.enabled():
            known = {term.id for term in term_hits}
            for ref_id, _score in self.knowledge.search(
                KIND_TERM, request.brand, request.version, pair, request.text,
                top_k=retrieval.vector_top_k, min_score=retrieval.vector_min_score,
                project=request.project,
            ):
                if ref_id in known:
                    continue
                term = self.store.get_term(ref_id)
                if term is not None and term.status == "approved":
                    semantic_terms.append(term)
                    known.add(ref_id)
            known_memory = {item.id for item in memory_hits}
            for ref_id, _score in self.knowledge.search(
                KIND_CORRECTION, request.brand, request.version, pair, request.text,
                top_k=retrieval.vector_top_k, min_score=retrieval.vector_min_score,
                project=request.project,
            ):
                if ref_id in known_memory:
                    continue
                correction = self.store.get_correction(ref_id)
                if correction is not None and correction.status == "approved":
                    memory_hits.append(correction)
                    known_memory.add(ref_id)
        truncated_memory = len(memory_hits) > retrieval.max_corrections
        memory_hits = memory_hits[:retrieval.max_corrections]

        # Style examples from past conversations (vector recall, n-gram fallback).
        history_examples = self._history_examples(request, pair, retrieval.max_history)

        # Char budget for the knowledge sections: trim advisory first, then
        # corrections; hard-constraint lexical terms are trimmed last.
        semantic_terms, memory_hits, history_examples, trimmed = _fit_budget(
            term_hits, semantic_terms, memory_hits, history_examples,
            retrieval.budget_chars,
        )

        persona = self._resolve_persona(request, pair)
        addenda = self.plugins.prompt_addenda(
            plugins,
            {
                "brand": request.brand, "version": request.version,
                "source_lang": request.source_lang, "target_lang": request.target_lang,
                "domain": request.domain, "text": request.text,
                "persona": persona.name if persona else None,
            },
        )
        messages = build_messages(
            text=request.text, source_lang=request.source_lang,
            target_lang=request.target_lang, persona=persona,
            term_hits=term_hits, memory_hits=memory_hits, plugin_addenda=addenda,
            semantic_terms=semantic_terms, history_examples=history_examples,
            prev_source=request.prev_source, prev_translation=request.prev_translation,
            doc_terms=request.doc_terms,
        )
        return {
            "pair": pair, "term_hits": term_hits, "memory_hits": memory_hits,
            "plugins": plugins, "persona": persona, "messages": messages,
            "addenda": addenda,
            "banned": [item for plugin in plugins for item in plugin.banned],
            "semantic_terms": semantic_terms,
            "history_examples": history_examples,
            "retrieval": {
                "semantic": self.knowledge.enabled(),
                "error": self.knowledge.last_error,
                "truncated_terms": truncated_terms,
                "truncated_memory": truncated_memory,
                "trimmed_for_budget": trimmed,
            },
        }

    def _history_examples(
        self, request: TranslationRequest, pair: str, limit: int
    ) -> list[StyleExample]:
        if limit <= 0:
            return []
        recent = self.store.list_history(
            brand=request.brand, version=request.version,
            source_lang=request.source_lang, target_lang=request.target_lang,
            limit=200, project=request.project,
        )
        candidates = [entry for entry in recent if entry.final_text.strip() and entry.source_text.strip()]
        if not candidates:
            return []
        scored: list[tuple[str, float]] = []
        if self.knowledge.enabled():
            scored = self.knowledge.search(
                KIND_HISTORY, request.brand, request.version, pair, request.text,
                top_k=limit * 3, min_score=0.25, project=request.project,
            )
        if not scored:
            scored = self.knowledge.lexical_similar(
                request.text,
                [(entry.id, entry.source_text) for entry in candidates],
                top_k=limit * 3,
            )
        by_id = {entry.id: entry for entry in candidates}
        ranked = sorted(
            ((by_id[ref_id], score + (0.15 if by_id[ref_id].edited else 0.0))
             for ref_id, score in scored if ref_id in by_id),
            key=lambda item: item[1], reverse=True,
        )
        return [
            StyleExample(source=entry.source_text[:400], target=entry.final_text[:400])
            for entry, _score in ranked[:limit]
        ]

    def split_chunks(self, text: str) -> list[str]:
        """Split long sources at sentence boundaries for per-chunk retrieval."""
        limit = self.config.retrieval.chunk_chars
        if limit <= 0 or len(text) <= limit:
            return [text]
        import re

        sentences = re.split(r"(?<=[。！？；.!?\n])\s*", text)
        chunks: list[str] = []
        current = ""
        for sentence in sentences:
            if not sentence:
                continue
            while len(sentence) > limit:  # hard-cut oversized sentences
                if current:
                    chunks.append(current)
                    current = ""
                chunks.append(sentence[:limit])
                sentence = sentence[limit:]
            if len(current) + len(sentence) > limit and current:
                chunks.append(current)
                current = sentence
            else:
                current = f"{current}\n{sentence}" if current and not current.endswith("\n") else current + sentence
        if current.strip():
            chunks.append(current)
        return chunks or [text]

    def finalize(
        self, request: TranslationRequest, context: dict, translation: str
    ) -> TranslationResult:
        """Run deterministic guards on a draft and return the final result."""
        term_hits, memory_hits = context["term_hits"], context["memory_hits"]
        guarded, status, notes = run_guards(
            source=request.text, translation=translation,
            term_hits=term_hits, memory_hits=memory_hits,
            quality=self.config.quality,
            source_lang=request.source_lang, target_lang=request.target_lang,
            banned=context.get("banned"), country=request.country,
        )
        return TranslationResult(
            translation=guarded,
            source_lang=request.source_lang, target_lang=request.target_lang,
            brand=request.brand, version=request.version, project=request.project,
            memory_hits=memory_hits, term_hits=term_hits, persona=context["persona"],
            guard_status=status, guard_notes=notes,
            backend=_effective_backend_name(self.backend),
            model=_effective_model(self.backend),
            prompt_system=context["messages"][0]["content"] if request.show_prompt else None,
            used_plugins=[plugin.id for plugin in context["plugins"]],
        )

    def translate(self, request: TranslationRequest) -> TranslationResult:
        """One-shot translation (no visible trajectory)."""
        polished_source = None
        if request.polish:
            polished_source = self.polish_source(request)
            request = request.model_copy(update={"text": polished_source})
        context = self.build_context(request)
        chunks = self.split_chunks(request.text)
        if len(chunks) > 1:
            # Per-chunk retrieval keeps each prompt small and on-topic.
            parts = []
            for chunk in chunks:
                chunk_context = self.build_context(request.model_copy(update={"text": chunk}))
                parts.append(self._complete(chunk_context, request, text=chunk))
            translation = "\n".join(part for part in parts if part.strip())
        else:
            translation = self._complete(context, request)
        result = self.finalize(request, context, translation)
        entry = self.record_history(request, result, draft=translation)
        if entry is not None:
            result = result.model_copy(update={"history_id": entry.id})
        if polished_source:
            result = result.model_copy(update={"polished_source": polished_source})
        return result

    def polish_source(self, request: TranslationRequest) -> str:
        """Rewrite the source in its own language: clearer, service-polite."""
        from .prompt import build_polish_messages

        persona = self._resolve_persona(
            request, lang_pair(request.source_lang, request.target_lang)
        )
        style_key = (request.polish_style or "").strip() or self.config.polish.default_style
        style_instruction = next(
            (st.instruction or st.label for st in self.config.polish.styles if st.key == style_key),
            "",
        )
        polished = self.backend.complete(
            build_polish_messages(
                text=request.text, source_lang=request.source_lang, persona=persona,
                style_instruction=style_instruction,
            ),
            source_text=request.text, target_lang=request.source_lang,
            source_lang=request.source_lang, term_hits=[], memory_hits=[],
            persona=persona, domain=request.domain, brand=request.brand,
            version=request.version, task="draft",
        ).strip()
        return polished or request.text

    def _complete(self, context: dict, request: TranslationRequest, *, text: str | None = None) -> str:
        return self.backend.complete(
            context["messages"],
            source_text=text or request.text, target_lang=request.target_lang,
            source_lang=request.source_lang, term_hits=context["term_hits"],
            memory_hits=context["memory_hits"], persona=context["persona"],
            domain=request.domain, brand=request.brand, version=request.version,
            task="draft",
        )

    # --------------------------------------------------------------- history
    def record_history(
        self,
        request: TranslationRequest,
        result: TranslationResult,
        *,
        draft: str | None = None,
        run_id: str | None = None,
        steps: list[dict] | None = None,
    ) -> HistoryEntry | None:
        """Persist one translation conversation; never let it break the run."""
        try:
            entry = self.store.add_history(HistoryEntry(
                brand=request.brand,
                version=request.version,
                project=request.project,
                source_lang=request.source_lang,
                target_lang=request.target_lang,
                domain=request.domain,
                source_text=request.text,
                draft_text=draft or "",
                final_text=result.translation,
                persona_id=result.persona.id if result.persona else request.persona_id,
                model=result.model or "",
                run_id=run_id,
                guard_status=result.guard_status,
                polished_source=result.polished_source,
                steps=steps or [],
            ))
            self.knowledge.index_history(entry)
            return entry
        except Exception:  # noqa: BLE001 - history is best-effort
            return None

    def _backend_is_mock(self) -> bool:
        backend = self.backend
        if getattr(backend, "name", "") == "mock":
            return True
        return getattr(backend, "_mock", None) is not None

    # ------------------------------------------------------- persona distill
    # ------------------------------------------- corrections -> rule proposals
    def distill_corrections(
        self,
        brand: str,
        version: str,
        source_lang: str,
        target_lang: str,
        project: str = "*",
        include_archived: bool = False,
    ) -> tuple[list[Correction], str]:
        """AI 提炼纠错：归纳出「建议改的全局规则」，以待确认状态保存，人工启用才生效。

        单次纠错不会动全局——只有重复出现或明显可泛化（格式/礼仪/术语偏好）的
        模式才会成为提案。提炼过的纠错自动归档（不再注入、不再喂 AI，省 token）；
        需要重读历史时传 include_archived。演示模式没有模型，直接报错。
        """
        pool = [
            item for item in self.store.list_corrections(
                brand, version, source_lang, target_lang, project=project,
            )
            if item.source_span != "*" and item.origin != "distilled"
        ]
        fresh = [item for item in pool if item.status in ("candidate", "approved")]
        archived = [item for item in pool if item.status == "retired"]
        corrections = fresh + (archived if include_archived else [])
        if len(corrections) < 3:
            raise ValueError(
                "未归档的纠错不足 3 条：先积累几条（修改译文会自动记为纠错），"
                "或用「AI 提炼（含归档）」把历史归档也重读一遍。"
            )
        if self._backend_is_mock():
            raise ValueError("演示模式没有可用模型，无法 AI 提炼；请先在设置里配置后端。")
        existing_rules = [
            item.accepted for item in self.store.list_corrections(
                brand, version, source_lang, target_lang, status="approved", project=project,
            )
            if item.source_span == "*"
        ]
        sample = corrections[:40]
        messages = [
            {
                "role": "system",
                "content": (
                    "You are a translation QA rule distiller. Input: human corrections "
                    "(source fragment / rejected translation / accepted translation). "
                    "Propose at most 6 GENERAL, reusable rules worth applying to all future "
                    "translations in this scope: recurring patterns (seen 2+ times), format "
                    "conventions (numbering, punctuation, capitalization), etiquette "
                    "(e.g. always add a polite closing), terminology or tone preferences. "
                    "Do NOT promote one-off content fixes. Each rule: one imperative sentence "
                    "in Chinese, concrete and checkable, optionally with a tiny example. "
                    "Do not duplicate existing rules. Output JSON only: "
                    '{"rules": [{"rule": "...", "evidence": <how many corrections support it>}]}'
                ),
            },
            {
                "role": "user",
                "content": self._distill_rules_payload(sample, existing_rules),
            },
        ]
        raw = self.backend.complete(
            messages,
            source_text="\n".join(c.source_span[:200] for c in sample[:8]),
            target_lang=target_lang,
            learning=True,
            task="distill",
        )
        proposals = self._parse_rule_proposals(raw)
        if not proposals:
            raise ValueError("模型认为没有可泛化的规则（或输出格式不对），本次没有提案。")
        # 旧的未确认提案作废：每次提炼重新给一批建议，人工只审最新的
        for stale in self.store.list_corrections(
            brand, version, source_lang, target_lang, status="candidate", project=project,
        ):
            if stale.source_span == "*" and stale.origin == "distilled":
                self.store.delete_correction(stale.id)
        # 读过的纠错归档：不再注入译文、不再进下次提炼输入，避免反复重读浪费 token
        archived_now = 0
        for item in sample:
            if item.status in ("candidate", "approved"):
                self.store.update_correction(
                    item.id, status="retired", note=f"{(item.note or '').strip()} · 已提炼归档".strip(" ·"),
                )
                archived_now += 1
        saved: list[Correction] = []
        for rule, evidence in proposals[:6]:
            entry = self.store.add_correction(Correction(
                brand=brand, version=version, project=project,
                source_lang=source_lang, target_lang=target_lang,
                source_span="*", accepted=rule,
                status="candidate", origin="distilled",
                note=f"AI 提炼建议 · 支撑 {evidence} 条纠错 · 启用后进入全局注入",
            ))
            self.knowledge.index_correction(entry)
            saved.append(entry)
        return saved, (
            f"从 {len(sample)} 条纠错提炼出 {len(saved)} 条建议，待人工确认；"
            f"{archived_now} 条已归档不再重读（要重读点「含归档」）。"
        )

    @staticmethod
    def _distill_rules_payload(corrections: list[Correction], existing_rules: list[str]) -> str:
        lines = [f"语言对：{corrections[0].source_lang}→{corrections[0].target_lang}", ""]
        if existing_rules:
            lines.append("已有生效规则（不要重复提案）：")
            lines.extend(f"* {r}" for r in existing_rules)
            lines.append("")
        lines.append("人工纠错列表：")
        for i, c in enumerate(corrections, 1):
            rejected = " | ".join((r or "")[:120] for r in c.rejected[:2]) or "—"
            lines.append(
                f"{i}. 原文：{c.source_span[:160]}\n   被否译文：{rejected}\n   认可译文：{c.accepted[:160]}"
            )
        return "\n".join(lines)

    @staticmethod
    def _parse_rule_proposals(raw: str) -> list[tuple[str, int]]:
        import json

        payload = json.loads(_strip_fences(raw))
        out: list[tuple[str, int]] = []
        items = payload.get("rules") if isinstance(payload, dict) else payload
        for item in items or []:
            if isinstance(item, str) and item.strip():
                out.append((item.strip(), 1))
            elif isinstance(item, dict) and str(item.get("rule") or "").strip():
                try:
                    evidence = int(item.get("evidence") or 1)
                except (TypeError, ValueError):
                    evidence = 1
                out.append((str(item["rule"]).strip(), max(1, evidence)))
        return out

    def distill_persona(self, request: PersonaDistillRequest) -> tuple[Persona, str]:
        """Distill an editable persona from recorded history + corrections.

        Prefers user-edited translations (they show real preferences).  Uses
        the model when available, otherwise falls back to rule-based assembly
        so the feature works fully offline.
        """
        pair = f"{request.source_lang}-{request.target_lang}"
        entries = self.store.list_history(
            request.brand, request.version,
            request.source_lang, request.target_lang, limit=request.limit,
            project=request.project,
        )
        corrections = self.store.list_corrections(
            request.brand, request.version,
            request.source_lang, request.target_lang, status="approved",
            project=request.project,
        )
        if not entries and not corrections:
            raise ValueError(
                "还没有可提炼的历史：先在翻译页跑几轮（修改译文会自动记为纠错），"
                "或到纠错记忆里审核几条已启用的纠错。"
            )
        edited = [entry for entry in entries if entry.edited]
        sample = (edited + [e for e in entries if not e.edited])[: request.limit]
        note = ""
        persona: Persona | None = None
        if not self._backend_is_mock():
            try:
                raw = self.backend.complete(
                    self._distill_messages(request, sample, corrections),
                    source_text="\n".join(e.source_text for e in sample[:8]),
                    target_lang=request.target_lang,
                    learning=True,
                    task="distill",
                )
                persona = self._parse_distilled(raw, request)
                note = f"由模型从 {len(sample)} 条历史对话中提炼。"
            except Exception as exc:  # noqa: BLE001 - distillation must not crash
                note = f"模型提炼失败（{type(exc).__name__}），已用规则回退。"
        if persona is None:
            persona = self._fallback_persona(request, sample, corrections, pair)
            if not note:
                note = f"由 {len(sample)} 条历史与 {len(corrections)} 条纠错按规则提炼（未调用模型）。"
        return self.store.save_persona(persona), note

    @staticmethod
    def _distill_messages(
        request: PersonaDistillRequest,
        sample: list[HistoryEntry],
        corrections: list[Correction],
    ) -> list[dict[str, str]]:
        lines: list[str] = []
        for entry in sample:
            flag = " [EDITED BY USER]" if entry.edited else ""
            lines.append(f"- {entry.source_text}  =>  {entry.final_text}{flag}")
        pair_lines = "\n".join(lines) or "(no pairs)"
        correction_lines = "\n".join(
            f"- never: {' / '.join(item.rejected) or '?'}  ->  prefer: {item.accepted}"
            for item in corrections[:20]
        ) or "(none)"
        system = (
            "You are a style analyst for ERP translation. You study real translation "
            "pairs from one user; pairs marked [EDITED BY USER] were manually corrected "
            "by them and reveal their true preferences (tone, sentence length, "
            "honorifics, abbreviation habits, terminology choices).\n"
            "Produce a translation persona that matches the user's demonstrated style.\n"
            "Return STRICT JSON only, no markdown fence:\n"
            '{"name": "short persona name in Chinese", '
            '"tone": "formal|casual|technical", '
            '"system_prompt": "3-6 imperative style rules in English grounded in the data", '
            '"examples": [{"source": "...", "target": "..."}]}\n'
            "Pick up to 5 representative [EDITED BY USER] pairs as examples "
            "(or unedited pairs if none were edited)."
        )
        user = (
            f"Scope: {request.brand} {request.version}"
            + (f" project {request.project}" if request.project != "*" else "")
            + f", {request.source_lang} -> {request.target_lang}.\n\n"
            f"Translation pairs:\n{pair_lines}\n\n"
            f"Approved corrections:\n{correction_lines}"
        )
        return [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]

    def _parse_distilled(self, raw: str, request: PersonaDistillRequest) -> Persona:
        import json

        payload = json.loads(_strip_fences(raw))
        if not isinstance(payload, dict):
            raise ValueError("not an object")
        name = str(payload.get("name") or "").strip()
        system_prompt = str(payload.get("system_prompt") or "").strip()
        if not name or not system_prompt:
            raise ValueError("missing name or system_prompt")
        tone = str(payload.get("tone") or "formal").strip().lower()
        if tone not in ("formal", "casual", "technical"):
            tone = "formal"
        examples: list[StyleExample] = []
        for item in (payload.get("examples") or [])[:5]:
            if isinstance(item, dict) and item.get("source") and item.get("target"):
                examples.append(StyleExample(source=str(item["source"]), target=str(item["target"])))
        return Persona(
            brand=request.brand,
            version=request.version,
            project=request.project,
            name=name[:40],
            lang_pair=f"{request.source_lang}-{request.target_lang}",
            tone=tone,
            system_prompt=system_prompt,
            examples=examples,
            origin="distilled",
            readonly=False,
        )

    @staticmethod
    def _fallback_persona(
        request: PersonaDistillRequest,
        sample: list[HistoryEntry],
        corrections: list[Correction],
        pair: str,
    ) -> Persona:
        rules = [
            f"Translate {request.brand} {request.version} ERP content from "
            f"{request.source_lang} to {request.target_lang}."
        ]
        for item in corrections[:12]:
            rejected = " / ".join(item.rejected) or "the rejected wording"
            rules.append(f"Never render “{item.source_span}” as {rejected}; always use “{item.accepted}”.")
        edited = [entry for entry in sample if entry.edited]
        if edited:
            rules.append(
                "Match the tone and sentence length of the user-corrected reference pairs: "
                "they are the ground truth for style."
            )
        rules.append("Keep numbers, menu paths, error codes and placeholders exactly as in the source.")
        examples = [
            StyleExample(source=entry.source_text, target=entry.final_text)
            for entry in (edited or sample)[:5]
        ]
        name = (request.name or "").strip() or f"{request.brand}·{request.version} {pair} 风格（历史提炼）"
        return Persona(
            brand=request.brand,
            version=request.version,
            project=request.project,
            name=name[:40],
            lang_pair=pair,
            tone="formal",
            system_prompt="\n".join(f"- {rule}" for rule in rules),
            examples=examples,
            origin="distilled",
            readonly=False,
        )

    def _resolve_persona(self, request: TranslationRequest, pair: str) -> Persona | None:
        plugin_personas = self.plugins.personas(
            brand=request.brand,
            version=request.version,
            source_lang=request.source_lang,
            target_lang=request.target_lang,
        )
        candidates = [*self.store.list_personas(), *plugin_personas]
        if request.persona_id:
            # Explicit selection also works for personas whose plugin is
            # currently disabled (the user can still choose them from the list).
            for candidate in [*self.store.list_personas(), *self.plugins.all_personas()]:
                if candidate.id == request.persona_id:
                    return candidate
        if not candidates:
            return None

        source_lang = request.source_lang
        target_lang = request.target_lang

        def score(persona: Persona) -> int:
            total = 0
            if persona.brand == request.brand:
                total += 2
            elif persona.brand == "*":
                total += 1
            if persona.version == request.version:
                total += 2
            elif persona.version == "*":
                total += 1
            if persona.project == request.project:
                total += 2
            elif persona.project == "*":
                total += 1
            if persona.lang_pair == pair:
                total += 3
            elif persona.lang_pair == "*":
                total += 1
            elif pair_matches(persona.lang_pair, pair):
                total += 2
            return total

        # Only personas whose scope is compatible are eligible at all.
        eligible = [
            persona for persona in candidates
            if persona.brand in (request.brand, "*")
            and persona.version in (request.version, "*")
            and persona.project in (request.project, "*")
            and pair_matches(persona.lang_pair, pair)
        ]
        if not eligible:
            return None
        eligible.sort(key=score, reverse=True)
        return eligible[0]

    # ---------------------------------------------------------------- teach
    def teach(
        self,
        *,
        source_text: str,
        bad_translation: str,
        good_translation: str,
        brand: str,
        version: str,
        project: str = "*",
        source_lang: str = "zh",
        target_lang: str = "en",
        domain: str | None = None,
        note: str | None = None,
        approve: bool = False,
    ) -> Correction:
        correction = self.store.add_correction(
            Correction(
                brand=brand,
                version=version,
                project=project,
                source_lang=source_lang,
                target_lang=target_lang,
                domain=domain,
                source_span=source_text,
                accepted=good_translation,
                rejected=[bad_translation] if bad_translation and bad_translation != good_translation else [],
                note=note,
                status="approved" if approve else "candidate",
                origin="taught",
            )
        )
        self.knowledge.index_correction(correction)
        return correction

    def add_term(
        self,
        *,
        source_term: str,
        target_term: str,
        brand: str,
        version: str,
        project: str = "*",
        source_lang: str = "zh",
        target_lang: str = "en",
        domain: str | None = None,
        aliases: list[str] | None = None,
        note: str | None = None,
        approve: bool = False,
    ) -> TermEntry:
        term = self.store.add_term(
            TermEntry(
                brand=brand,
                version=version,
                project=project,
                source_lang=source_lang,
                target_lang=target_lang,
                domain=domain,
                source_term=source_term,
                target_term=target_term,
                aliases=aliases or [],
                note=note,
                status="approved" if approve else "candidate",
                origin="manual",
            )
        )
        self.knowledge.index_term(term)
        return term

    def save_persona(self, payload: PersonaInput) -> Persona:
        existing = self.store.get_persona(payload.id) if payload.id else None
        # Built-in personas can be edited (their text is local data), but stay
        # non-deletable.  Editing a plugin persona creates a local override with
        # the same id, so the edit survives plugin reloads.
        examples = [
            example if isinstance(example, StyleExample) else StyleExample.model_validate(example)
            for example in payload.examples
        ]
        persona = Persona(
            id=payload.id or "",
            brand=payload.brand,
            version=payload.version,
            project=payload.project,
            name=payload.name,
            lang_pair=payload.lang_pair,
            tone=payload.tone,
            system_prompt=payload.system_prompt,
            examples=examples,
            origin=existing.origin if existing else "manual",
            readonly=existing.readonly if existing is not None else False,
        )
        return self.store.save_persona(persona)

    # ---------------------------------------------------------------- learn
    def learn(self, request: LearnRequest, *, allow_llm: bool = True) -> LearningReport:
        report = LearningService(self.store, self.backend).learn(request, allow_llm=allow_llm)
        for term in report.terms_added:
            self.knowledge.index_term(term)
        for correction in report.corrections_added:
            self.knowledge.index_correction(correction)
        return report

    # ------------------------------------------------------------- settings
    def update_quality(self, quality: QualitySettings) -> None:
        self.config = self.config.model_copy(update={"quality": quality})


def _effective_backend_name(backend) -> str:
    """Report the actual engine used, not the router wrapper."""
    status = getattr(backend, "status", None)
    if callable(status):
        info = status()
        if info.get("mock"):
            return "mock"
        used = info.get("last_used") or ""
        if used:
            return used.split(":", 1)[0]
        if info.get("mode") == "auto":
            return "router"
    return getattr(backend, "name", "unknown")


def _effective_model(backend) -> str:
    status = getattr(backend, "status", None)
    if callable(status):
        info = status()
        used = info.get("last_used") or ""
        if used and ":" in used:
            parts = used.split(":")
            return parts[-1].replace(" (故障转移)", "") if len(parts) >= 3 else getattr(backend, "model", "")
    return getattr(backend, "model", "")


def _knowledge_chars(
    terms: list, semantic: list, corrections: list, history: list
) -> int:
    total = 0
    for term in list(terms) + list(semantic):
        total += len(term.source_term) + len(term.target_term) + 12
    for item in corrections:
        total += len(item.source_span) + len(item.accepted) + sum(len(r) for r in item.rejected) + 30
    for example in history:
        total += len(example.source) + len(example.target) + 20
    return total


def _fit_budget(
    term_hits: list, semantic_terms: list, memory_hits: list,
    history_examples: list, budget: int,
) -> tuple[list, list, list, bool]:
    """Trim the advisory knowledge sections to stay inside the char budget."""
    semantic_terms = list(semantic_terms)
    memory_hits = list(memory_hits)
    history_examples = list(history_examples)
    if budget <= 0:
        return semantic_terms, memory_hits, history_examples, False
    trimmed = False

    def over() -> bool:
        return _knowledge_chars(term_hits, semantic_terms, memory_hits, history_examples) > budget

    while over() and history_examples:
        history_examples.pop()
        trimmed = True
    while over() and semantic_terms:
        semantic_terms.pop()
        trimmed = True
    while over() and memory_hits:
        memory_hits.pop()
        trimmed = True
    return semantic_terms, memory_hits, history_examples, trimmed


def _longest_matches(text: str, terms: list) -> list:
    """Drop terms whose every occurrence is already covered by a longer match."""
    if not terms:
        return terms
    haystack = normalize(text)
    covered: list[tuple[int, int]] = []
    kept = []
    for term in terms:
        forms = {normalize(form) for form in [term.source_term, *term.aliases] if normalize(form)}
        occurrences: list[tuple[int, int]] = []
        for form in forms:
            start = 0
            while True:
                index = haystack.find(form, start)
                if index < 0:
                    break
                occurrences.append((index, index + len(form)))
                start = index + 1
        if not occurrences:
            continue
        uncovered = [
            span for span in occurrences
            if not any(start <= span[0] and span[1] <= end for start, end in covered)
        ]
        if not uncovered:
            continue
        kept.append(term)
        covered.extend(occurrences)
    return kept


def _contains(text: str, form: str) -> bool:
    from .normalize import contains

    return contains(text, form)


def create_app_context(
    data_dir: Path | None = None,
    *,
    plugin_root: Path | None = None,
    backend: LLMBackend | None = None,
) -> tuple[Store, Orchestrator]:
    """Wire store + config + backend.  Shared by web, CLI and MCP entry points."""
    from .config import default_data_dir, db_path

    resolved = data_dir or default_data_dir()
    config = load_config(resolved)
    store = Store(db_path(resolved))
    if plugin_root is None:
        candidate = resolved.parent / "plugins"
        plugin_root = candidate if candidate.is_dir() else Path(__file__).resolve().parent.parent / "plugins"
    chosen = backend or build_backend(config, store=store)
    orchestrator = Orchestrator(
        store,
        chosen,
        config=config,
        plugin_root=plugin_root,
    )
    return store, orchestrator
