"""Visible multi-step translation agent.

Inspired by the agent-loop idea (background run + progress steps + polling),
implemented from scratch in pure Python.  No Node runtime, no framework, no
copy of anyone's code.

Flow (single unified output window shows every step):
    retrieve -> plan -> draft -> [review ...] -> guards -> final

Runs are kept in memory and processed by a small ThreadPoolExecutor.  The Web
UI POSTs a request, gets a run id immediately, then polls GET /api/agent/runs/{id}.
"""

from __future__ import annotations

import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from .backends.base import BackendError
from .models import (
    AgentRun,
    AgentStep,
    AgentTranslateRequest,
    TranslationResult,
)
from .orchestrator import Orchestrator

REVIEW_SYSTEM_PROMPT = """You are a translation reviewer for ERP technical content.
You receive the source text, the approved terminology, reviewed corrections,
and a first draft translation.  Produce an improved final translation.

Rules:
- Fix any terminology or correction mismatch: use the approved term exactly.
- Correct meaning, grammar and naturalness in the target language.
- Preserve numbers, placeholders, code identifiers, menu paths, error codes and formatting.
- Output ONLY the final translation.  No commentary, no explanation, no markdown fence.
"""


class AgentRunner:
    """Manages background agent runs and their visible trajectories."""

    def __init__(self, orchestrator: Orchestrator, workers: int = 4) -> None:
        self.orchestrator = orchestrator
        self._runs: dict[str, AgentRun] = {}
        self._pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="ta-agent")

    # -------------------------------------------------------------- public API
    MAX_RUNS = 200

    def submit(self, request: AgentTranslateRequest) -> AgentRun:
        run = AgentRun(id=f"run_{uuid.uuid4().hex[:12]}", request=request)
        self._runs[run.id] = run
        # Runs live in memory only; a long document translate creates one per
        # chunk, so keep the newest N and drop the oldest finished ones.
        if len(self._runs) > self.MAX_RUNS:
            finished = sorted(
                (r for r in self._runs.values() if r.status in {"done", "error"}),
                key=lambda r: r.created_at,
            )
            for stale in finished[: len(self._runs) - self.MAX_RUNS]:
                self._runs.pop(stale.id, None)
        self._pool.submit(self._execute, run)
        return run

    def get(self, run_id: str) -> AgentRun | None:
        return self._runs.get(run_id)

    def list(self) -> list[AgentRun]:
        return sorted(self._runs.values(), key=lambda r: r.created_at, reverse=True)

    # --------------------------------------------------------------- internals
    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    def _step(
        self, run: AgentRun, kind: str, title: str, detail: str = "",
        started: float | None = None, data: dict | None = None,
    ) -> None:
        elapsed = int((time.monotonic() - started) * 1000) if started else 0
        run.steps.append(
            AgentStep(
                kind=kind, title=title, detail=detail, data=data or {},
                elapsed_ms=elapsed, at=self._now(),
            )
        )
        run.updated_at = self._now()

    def _execute(self, run: AgentRun) -> None:
        request = run.request
        if request is None:
            self._fail(run, "No request attached to run")
            return
        run.status = "running"
        run.updated_at = self._now()
        try:
            result = self._run_loop(run, request)
            run.result = result
            run.status = "done"
        except Exception as exc:  # noqa: BLE001 - surface any failure to the UI
            self._fail(run, f"{type(exc).__name__}: {exc}")

    def _fail(self, run: AgentRun, message: str) -> None:
        run.status = "error"
        run.error = message
        self._step(run, "error", "执行失败", message)
        run.updated_at = self._now()

    def _run_loop(self, run: AgentRun, request: AgentTranslateRequest) -> TranslationResult:
        polished_source: str | None = None
        if request.polish:
            # Optional pre-step: rewrite the source in its own language so the
            # ticket reads politely and clearly before any translation happens.
            t0 = time.monotonic()
            polished_source = self.orchestrator.polish_source(request)
            self._step(
                run, "polish", "先润色原文（礼貌 / 清晰）",
                f"原文：{_preview(request.text)}\n润色后：{_preview(polished_source)}", t0,
            )
            request = request.model_copy(update={"text": polished_source})
        ctx = self.orchestrator.build_context(request)
        terms = ctx["term_hits"]
        corrections = ctx["memory_hits"]
        persona = ctx["persona"]
        plugins = ctx["plugins"]

        # 1. retrieve
        detail = (
            f"术语 {len(terms)} 条 · 纠错记忆 {len(corrections)} 条 · "
            f"人设 {persona.name if persona else '自动'} · 插件 {', '.join(p.id for p in plugins) or '无'}"
        )
        route = getattr(self.orchestrator.backend, "status", None)
        if callable(route):
            info = route()
            local = info.get("local", {})
            cloud = info.get("cloud", {})
            detail += (
                f" · 本机端点 {'已探测:' + local.get('base_url', '') if local.get('reachable') else '未检测到'}"
                f" · 云端 {'已配置' if cloud.get('configured') else '未配置'}"
            )
        retrieval_info = ctx.get("retrieval", {})
        if retrieval_info.get("semantic"):
            detail += f" · 语义召回已启用（术语 {len(ctx.get('semantic_terms', []))} 条）"
        if ctx.get("history_examples"):
            detail += f" · 历史对话示例 {len(ctx['history_examples'])} 条"
        if retrieval_info.get("truncated_terms"):
            detail += " · 术语超出上限已截断"
        if retrieval_info.get("trimmed_for_budget"):
            detail += " · 超出提示词预算已裁剪"
        if retrieval_info.get("error"):
            detail += f" · 语义检索异常（已回退词面）：{retrieval_info['error'][:80]}"
        def _term_brief(term) -> dict:
            return {
                "source": term.source_term,
                "target": term.target_term,
                "domain": term.domain or "",
                "origin": term.origin or "",
                "aliases": list(term.aliases or []),
            }

        def _corr_brief(item) -> dict:
            return {
                "source": item.source_span,
                "accepted": item.accepted,
                "rejected": list(item.rejected or []),
                "note": item.note or "",
                "origin": item.origin or "",
            }

        knowledge = {
            "lang": f"{request.source_lang}→{request.target_lang}",
            "scope": {
                "brand": request.brand, "version": request.version,
                "project": request.project, "domain": request.domain or "",
            },
            "terms": [_term_brief(t) for t in terms[:24]],
            "term_total": len(terms),
            "corrections": [_corr_brief(c) for c in corrections[:12]],
            "correction_total": len(corrections),
            "semantic_terms": [
                _term_brief(t) for t in (ctx.get("semantic_terms") or [])[:12]
            ],
            "persona": (
                {"name": persona.name, "tone": getattr(persona, "tone", "")}
                if persona else None
            ),
            "plugins": [{"id": p.id, "name": p.name} for p in plugins],
            "history_examples": len(ctx.get("history_examples") or []),
            "banned": [
                {"word": b.word, "country": b.country}
                for b in (ctx.get("banned") or [])[:12]
            ],
            "truncated": bool(
                retrieval_info.get("truncated_terms")
                or retrieval_info.get("trimmed_for_budget")
            ),
        }
        self._step(run, "retrieve", "检索本地记忆与插件", detail, data=knowledge)

        # 2. plan
        term_preview = "、".join(f"{t.source_term}→{t.target_term}" for t in terms[:6])
        plan_bits = [f"语言对 {request.source_lang}→{request.target_lang}"]
        if term_preview:
            plan_bits.append(f"拟注入术语：{term_preview}{'…' if len(terms) > 6 else ''}")
        if corrections:
            plan_bits.append(f"拟注入纠错：{'、'.join(c.source_span for c in corrections[:4])}")
        self._step(run, "plan", "组装提示词与执行计划", "；".join(plan_bits))

        # 3. draft — prefer the local model (fast, private) in split mode
        t0 = time.monotonic()

        def complete_chunk(chunk: str, chunk_ctx: dict) -> str:
            return self.orchestrator.backend.complete(
                chunk_ctx["messages"],
                source_text=chunk, target_lang=request.target_lang,
                source_lang=request.source_lang, term_hits=chunk_ctx["term_hits"],
                memory_hits=chunk_ctx["memory_hits"], persona=chunk_ctx["persona"],
                role="local", domain=request.domain, task="draft",
            )

        chunks = self.orchestrator.split_chunks(request.text)
        chunk_note = ""
        if len(chunks) > 1:
            # Long sources: per-chunk retrieval keeps every prompt small and
            # on-topic instead of dumping the whole document into one call.
            parts = []
            for chunk in chunks:
                chunk_ctx = self.orchestrator.build_context(
                    request.model_copy(update={"text": chunk})
                )
                parts.append(complete_chunk(chunk, chunk_ctx))
            draft = "\n".join(part for part in parts if part.strip())
            chunk_note = f"，分 {len(chunks)} 段处理"
        else:
            draft = complete_chunk(request.text, ctx)
        draft_route = self._route_label()
        self._step(run, "draft", f"生成初稿（{draft_route}{chunk_note}）", _preview(draft), t0)

        final_draft = draft
        review_failure: str | None = None
        # 4. review rounds (deep mode): ask the model to self-check against assets
        if request.deep:
            for round_no in range(1, max(1, request.max_rounds)):
                t1 = time.monotonic()
                review_messages = self._review_messages(request, ctx, final_draft)
                try:
                    refined = self.orchestrator.backend.complete(
                        review_messages,
                        source_text=request.text, target_lang=request.target_lang,
                        source_lang=request.source_lang, term_hits=terms,
                        memory_hits=corrections, persona=persona, review=True, role="cloud",
                        domain=request.domain, task="review",
                    )
                except (BackendError, Exception) as exc:  # noqa: BLE001 - keep the draft
                    # Deep review is an enhancement, not a requirement: if the
                    # reviewer model times out or errors, keep the good draft,
                    # continue to guards and return a result instead of losing
                    # the whole run at the draft step.
                    review_failure = f"{type(exc).__name__}: {exc}"
                    self._step(
                        run, "info",
                        f"深度校订 · 第 {round_no} 轮未完成，保留初稿继续",
                        f"{review_failure}（可稍后重试或调大超时）",
                        t1,
                    )
                    break
                review_route = self._route_label()
                self._step(
                    run, "review", f"深度校订 · 第 {round_no} 轮（{review_route}）",
                    _preview(refined) if refined != final_draft else "校订后与上一版一致，保留现有译文",
                    t1,
                )
                if refined.strip() == final_draft.strip():
                    break
                final_draft = refined

        # 5. guards
        result = self.orchestrator.finalize(request, ctx, final_draft)
        if polished_source:
            result = result.model_copy(update={"polished_source": polished_source})
        if review_failure:
            result = result.model_copy(update={
                "guard_notes": [
                    *result.guard_notes,
                    f"深度校订失败，已保留初稿：{review_failure}",
                ]
            })
        guard_detail = (
            f"状态 {result.guard_status}"
            + (f"；{len(result.guard_notes)} 条说明" if result.guard_notes else "；未发现问题")
        )
        self._step(run, "guards", "确定性守卫复核", guard_detail)

        # 6. final
        self._step(run, "final", "完成", _preview(result.translation))

        # 7. record the conversation for history + persona distillation
        entry = self.orchestrator.record_history(
            request, result, draft=draft, run_id=run.id,
            steps=[st.model_dump(mode="json") for st in run.steps],
        )
        if entry is not None:
            result = result.model_copy(update={"history_id": entry.id})
        return result

    def _route_label(self) -> str:
        backend = self.orchestrator.backend
        used = getattr(backend, "last_used", "")
        if not used:
            role = getattr(backend, "name", "model")
            return str(role)
        # last_used looks like "local:http://...:model (故障转移)"
        parts = used.split(":")
        role = parts[0] if parts else "model"
        return {"local": "本地模型", "cloud": "云端模型", "mock": "演示模式"}.get(role, role)

    @staticmethod
    def _review_messages(request, ctx, draft: str) -> list[dict[str, str]]:
        constraints: list[str] = []
        for term in ctx["term_hits"]:
            constraints.append(f"- {term.source_term} 必须译为 {term.target_term}")
        for item in ctx["memory_hits"]:
            rejected = "、".join(item.rejected) or "（无）"
            constraints.append(
                f"- {item.source_span} 必须译为 {item.accepted}；禁止译为 {rejected}"
            )
        context_bits = []
        if request.prev_translation:
            context_bits.append(
                "Previous segment translation (keep pronouns/references/tense consistent with it; do NOT repeat it):\n"
                + request.prev_translation.strip()
            )
        if request.doc_terms:
            context_bits.append(
                "Document glossary:\n"
                + "\n".join(
                    f"- {t.get('source', '')} => {t.get('target', '')}"
                    for t in request.doc_terms if t.get("source") and t.get("target")
                )
            )
        context_text = ("\n\n" + "\n\n".join(context_bits)) if context_bits else ""
        user = (
            f"Source language: {request.source_lang}; target language: {request.target_lang}.\n\n"
            f"Source text:\n{request.text}\n\n"
            f"First draft:\n{draft}\n\n"
            "Approved terminology and corrections:\n"
            + ("\n".join(constraints) if constraints else "- (none)")
            + context_text
            + "\n\nReturn the final improved translation only."
        )
        return [
            {"role": "system", "content": REVIEW_SYSTEM_PROMPT},
            {"role": "user", "content": user},
        ]


def _preview(text: str, limit: int = 160) -> str:
    value = (text or "").strip().replace(chr(10), " / ")
    return value if len(value) <= limit else value[:limit] + "…"
