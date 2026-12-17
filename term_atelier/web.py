"""FastAPI application: JSON API + static single-page workbench."""

from __future__ import annotations

import json
import tempfile
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from .backends.base import BackendError, build_backend
from .docparse import (
    EXPORTABLE_SUFFIXES,
    DocumentParseError,
    export_translated,
    parse_document,
    parse_segments,
    supported_extensions,
)
from .agent import AgentRunner
from .config import default_data_dir, load_config, save_config
from .models import (
    AppConfig,
    AgentTranslateRequest,
    BackendSettings,
    Correction,
    DocSession,
    HistoryEditInput,
    LearnRequest,
    PersonaDistillRequest,
    ModelProfile,
    PersonaInput,
    QualitySettings,
    TermEntry,
    TranslationRequest,
)
from .orchestrator import Orchestrator
from . import marketplace as _marketplace
from . import plugins as _plugins
from .plugins import PluginManager
from .store import Store

STATIC_DIR = Path(__file__).resolve().parent / "static"
STATUSES = {"candidate", "approved", "retired"}


class AppState:
    def __init__(self, data_dir: Path | None = None, plugin_root: Path | None = None) -> None:
        self.data_dir = (data_dir or default_data_dir()).resolve()
        self.plugin_root = self._resolve_plugin_root(plugin_root)
        self.config: AppConfig = load_config(self.data_dir)
        self.store = Store(self.data_dir / "atelier.db")
        self.backend = build_backend(self.config, store=self.store)
        self.orchestrator = Orchestrator(
            self.store,
            self.backend,
            config=self.config,
            plugin_root=self.plugin_root,
        )
        self.agent = AgentRunner(self.orchestrator)

    def _resolve_plugin_root(self, explicit: Path | None) -> Path:
        if explicit is not None:
            return explicit.resolve()
        sibling = self.data_dir.parent / "plugins"
        if sibling.is_dir():
            return sibling
        return (Path(__file__).resolve().parent.parent / "plugins").resolve()

    def reload_config(self) -> None:
        self.config = load_config(self.data_dir)
        self.backend = build_backend(self.config, store=self.store)
        self.orchestrator = Orchestrator(
            self.store,
            self.backend,
            config=self.config,
            plugin_root=self.plugin_root,
        )
        self.agent = AgentRunner(self.orchestrator)

    def plugin_manager(self) -> PluginManager:
        return PluginManager(self.plugin_root, self.config.enabled_plugins)


def create_app(data_dir: Path | None = None, plugin_root: Path | None = None) -> FastAPI:
    state = AppState(data_dir, plugin_root)
    app = FastAPI(title="Term Atelier", version="0.1.0", docs_url="/api/docs")
    app.state.atelier = state

    @app.exception_handler(BackendError)
    async def _backend_error(_request, exc: BackendError) -> JSONResponse:
        return JSONResponse(status_code=502, content={"detail": str(exc)})

    # ------------------------------------------------------------- meta
    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {
            "ok": True,
            "backend": state.config.backend.backend,
            "model": state.config.backend.model,
            "data_dir": str(state.data_dir),
            "plugin_root": str(state.plugin_root),
        }

    @app.get("/api/overview")
    def overview() -> dict[str, Any]:
        terms = state.store.list_terms(state.config.default_brand, state.config.default_version)
        corrections = state.store.list_corrections(
            state.config.default_brand, state.config.default_version
        )
        plugins = state.plugin_manager().all()
        scopes = set(state.store.list_scopes())
        scopes.add((state.config.default_brand, state.config.default_version,
                    state.config.default_project))
        # Projects: configured ones plus any that only appear in stored data.
        configured = {p.id: p for p in state.config.projects}
        projects = [p.model_dump(mode="json") for p in state.config.projects]
        for extra in state.store.list_projects():
            if extra not in configured:
                projects.append({"id": extra, "name": "", "brands": ["*"], "domains": [], "note": ""})
        projects.sort(key=lambda p: p["id"])
        # Live routing view for the rail pill: which model will actually be
        # used (hand-picked profile, auto-detected local endpoint, or default).
        backend_status: dict[str, Any] | None = None
        status_fn = getattr(state.agent.orchestrator.backend, "status", None)
        if callable(status_fn):
            try:
                backend_status = status_fn()
            except Exception:  # noqa: BLE001 - status is best-effort
                backend_status = None
        return {
            "default_brand": state.config.default_brand,
            "default_version": state.config.default_version,
            "default_project": state.config.default_project,
            "backend": state.config.backend.model_dump(mode="json"),
            "backend_status": backend_status,
            "products": [p.model_dump(mode="json") for p in state.config.products],
            "projects": projects,
            "brands": sorted({brand for brand, _, _ in scopes}),
            "scopes": [
                {"brand": brand, "version": version, "project": project}
                for brand, version, project in sorted(scopes)
            ],
            "stats": {
                "terms": len(terms),
                "terms_pending": sum(1 for item in terms if item.status == "candidate"),
                "corrections": len(corrections),
                "corrections_pending": sum(
                    1 for item in corrections if item.status == "candidate"
                ),
                "personas": len(state.store.list_personas()),
                "plugins": len([p for p in plugins if p.error is None]),
                "documents": len(state.store.list_documents()),
            },
            "plugin_root": str(state.plugin_root),
        }

    # -------------------------------------------------------- translate
    @app.post("/api/translate")
    def translate(request: TranslationRequest) -> dict[str, Any]:
        result = state.orchestrator.translate(request)
        return result.model_dump(mode="json")

    # ------------------------------------------------------- agent loop
    @app.post("/api/agent/translate")
    def agent_translate(request: AgentTranslateRequest) -> dict[str, Any]:
        """Start a visible multi-step translation run; poll GET /api/agent/runs/{id}."""
        run = state.agent.submit(request)
        return {"run_id": run.id, "status": run.status}

    @app.get("/api/agent/runs/{run_id}")
    def agent_run(run_id: str) -> dict[str, Any]:
        run = state.agent.get(run_id)
        if run is None:
            raise HTTPException(404, "运行记录不存在")
        return run.model_dump(mode="json")

    # ------------------------------------------------------------- terms
    @app.get("/api/terms")
    def list_terms(
        brand: str,
        version: str,
        project: str | None = None,
        source_lang: str | None = None,
        target_lang: str | None = None,
        status: str | None = None,
        q: str | None = None,
        all_scopes: bool = False,
    ) -> list[dict[str, Any]]:
        """Terms for a scope; "*" rows (通用) are always included unless all_scopes."""
        if all_scopes:
            brand = version = project = None
        return [
            item.model_dump(mode="json")
            for item in state.store.list_terms(
                brand, version, source_lang, target_lang, status, q, project=project
            )
        ]

    @app.post("/api/terms")
    def create_term(payload: TermEntry) -> dict[str, Any]:
        if payload.status not in STATUSES:
            raise HTTPException(400, "未知状态")
        term = state.store.add_term(payload)
        state.orchestrator.knowledge.index_term(term)
        return term.model_dump(mode="json")

    @app.patch("/api/terms/{term_id}")
    def update_term(term_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        _check_status(payload)
        updated = state.store.update_term(term_id, **payload)
        if updated is None:
            raise HTTPException(404, "术语不存在")
        state.orchestrator.knowledge.index_term(updated)
        return updated.model_dump(mode="json")

    @app.delete("/api/terms/{term_id}")
    def delete_term(term_id: str) -> dict[str, Any]:
        if not state.store.delete_term(term_id):
            raise HTTPException(404, "术语不存在")
        state.orchestrator.knowledge.remove(term_id)
        return {"ok": True}

    # ------------------------------------------------------- corrections
    @app.get("/api/corrections")
    def list_corrections(
        brand: str,
        version: str,
        project: str | None = None,
        source_lang: str | None = None,
        target_lang: str | None = None,
        status: str | None = None,
        q: str | None = None,
        all_scopes: bool = False,
    ) -> list[dict[str, Any]]:
        if all_scopes:
            brand = version = project = None
        return [
            item.model_dump(mode="json")
            for item in state.store.list_corrections(
                brand, version, source_lang, target_lang, status, q, project=project
            )
        ]

    @app.post("/api/corrections")
    def create_correction(payload: Correction) -> dict[str, Any]:
        if payload.status not in STATUSES:
            raise HTTPException(400, "未知状态")
        correction = state.store.add_correction(payload)
        state.orchestrator.knowledge.index_correction(correction)
        return correction.model_dump(mode="json")

    @app.patch("/api/corrections/{correction_id}")
    def update_correction(correction_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        _check_status(payload)
        updated = state.store.update_correction(correction_id, **payload)
        if updated is None:
            raise HTTPException(404, "纠错记忆不存在")
        state.orchestrator.knowledge.index_correction(updated)
        return updated.model_dump(mode="json")

    @app.delete("/api/corrections/{correction_id}")
    def delete_correction(correction_id: str) -> dict[str, Any]:
        if not state.store.delete_correction(correction_id):
            raise HTTPException(404, "纠错记忆不存在")
        state.orchestrator.knowledge.remove(correction_id)
        return {"ok": True}

    @app.post("/api/corrections/consolidate")
    def consolidate_corrections(payload: dict[str, Any]) -> dict[str, Any]:
        merged = state.store.consolidate_corrections(
            payload.get("brand") or None,
            payload.get("version") or None,
            payload.get("project") or None,
        )
        return {"merged": merged}

    @app.post("/api/corrections/distill")
    def distill_corrections_rules(payload: dict[str, Any]) -> dict[str, Any]:
        try:
            rules, note = state.orchestrator.distill_corrections(
                str(payload.get("brand") or ""),
                str(payload.get("version") or ""),
                str(payload.get("source_lang") or ""),
                str(payload.get("target_lang") or ""),
                str(payload.get("project") or "*"),
                include_archived=bool(payload.get("include_archived")),
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {
            "rules": [rule.model_dump(mode="json") for rule in rules],
            "note": note,
        }

    # ---------------------------------------------------------- personas
    @app.get("/api/personas")
    def list_personas() -> list[dict[str, Any]]:
        personas = state.store.list_personas()
        known = {persona.id for persona in personas}
        manager = state.plugin_manager()
        enabled = manager.enabled_ids()
        result = [persona.model_dump(mode="json") for persona in personas]
        # Also list personas from disabled plugins so they remain visible and
        # editable; the translation pipeline only auto-selects enabled ones.
        for plugin in manager.all():
            if plugin.error is not None:
                continue
            for plugin_persona in plugin.personas:
                if plugin_persona.id in known:
                    continue
                item = plugin_persona.model_dump(mode="json")
                item["plugin_enabled"] = plugin.id in enabled
                item["plugin_id"] = plugin.id
                result.append(item)
        return result

    @app.post("/api/personas")
    def save_persona(payload: PersonaInput) -> dict[str, Any]:
        try:
            persona = state.orchestrator.save_persona(payload)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return persona.model_dump(mode="json")

    @app.delete("/api/personas/{persona_id}")
    def delete_persona(persona_id: str) -> dict[str, Any]:
        if not state.store.delete_persona(persona_id):
            raise HTTPException(400, "内置人设或插件人设不可删除")
        return {"ok": True}

    # --------------------------------------------------------- doc sessions
    @app.get("/api/doc-sessions")
    def list_doc_sessions(
        brand: str | None = None, version: str | None = None,
        project: str | None = None,
        limit: int = Query(default=30, ge=1, le=100),
    ) -> dict[str, Any]:
        items = state.store.list_doc_sessions(
            brand or None, version or None, project or None, limit=limit,
        )
        return {
            "items": [
                {**item.model_dump(mode="json"),
                 "chunks": [
                     {k: v for k, v in chunk.items() if k != "steps"}
                     for chunk in item.chunks
                 ]}
                for item in items
            ],
        }

    @app.get("/api/doc-sessions/{session_id}")
    def get_doc_session(session_id: str) -> dict[str, Any]:
        session = state.store.get_doc_session(session_id)
        if session is None:
            raise HTTPException(404, "文档翻译记录不存在")
        return session.model_dump(mode="json")

    @app.post("/api/doc-sessions")
    def save_doc_session(payload: DocSession) -> dict[str, Any]:
        try:
            saved = state.store.save_doc_session(payload)
        except Exception as exc:  # noqa: BLE001 - schema validation already done
            raise HTTPException(400, f"保存文档翻译记录失败：{exc}") from exc
        return saved.model_dump(mode="json")

    @app.delete("/api/doc-sessions/{session_id}")
    def delete_doc_session(session_id: str) -> dict[str, Any]:
        if not state.store.delete_doc_session(session_id):
            raise HTTPException(404, "文档翻译记录不存在")
        return {"ok": True}

    # ------------------------------------------------------------- history
    @app.get("/api/history")
    def list_history(
        brand: str | None = None,
        version: str | None = None,
        project: str | None = None,
        source_lang: str | None = None,
        target_lang: str | None = None,
        q: str | None = None,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        edited_only: bool = False,
    ) -> dict[str, Any]:
        items = state.store.list_history(
            brand or None, version or None, source_lang or None, target_lang or None,
            limit=limit, offset=offset, query=q or None, edited_only=edited_only,
            project=project or None,
        )
        return {
            "items": [item.model_dump(mode="json") for item in items],
            "total": state.store.count_history(),
        }

    @app.get("/api/history/{history_id}")
    def get_history(history_id: str) -> dict[str, Any]:
        entry = state.store.get_history(history_id)
        if entry is None:
            raise HTTPException(404, "历史记录不存在")
        return entry.model_dump(mode="json")

    @app.put("/api/history/{history_id}")
    def edit_history(history_id: str, payload: HistoryEditInput) -> dict[str, Any]:
        """A user-corrected translation becomes an approved correction memory."""
        existing = state.store.get_history(history_id)
        if existing is None:
            raise HTTPException(404, "历史记录不存在")
        if existing.final_text.strip() == payload.final_text.strip():
            return {"ok": True, "entry": existing.model_dump(mode="json"), "correction": None}
        updated = state.store.update_history_final(history_id, payload.final_text)
        correction = state.store.add_correction(Correction(
            brand=existing.brand,
            version=existing.version,
            project=existing.project,
            source_lang=existing.source_lang,
            target_lang=existing.target_lang,
            domain=existing.domain,
            source_span=existing.source_text,
            accepted=payload.final_text,
            rejected=[existing.final_text],
            status="candidate",
            origin="edit",
            note="对话翻译中人工修改译文，记为待提炼纠错：AI 提炼并经你确认（或手动启用）后才注入翻译。",
        ))
        state.orchestrator.knowledge.index_correction(correction)
        return {
            "ok": True,
            "entry": updated.model_dump(mode="json") if updated else None,
            "correction": correction.model_dump(mode="json"),
        }

    @app.delete("/api/history/{history_id}")
    def delete_history(history_id: str) -> dict[str, Any]:
        if not state.store.delete_history(history_id):
            raise HTTPException(404, "历史记录不存在")
        state.orchestrator.knowledge.remove(history_id)
        return {"ok": True}

    # ------------------------------------------------------- persona distill
    @app.post("/api/personas/distill")
    def distill_persona(request: PersonaDistillRequest) -> dict[str, Any]:
        try:
            persona, note = state.orchestrator.distill_persona(request)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        except BackendError as exc:
            raise HTTPException(502, f"提炼人设时模型调用失败：{exc}") from exc
        return {"ok": True, "persona": persona.model_dump(mode="json"), "note": note}

    # ------------------------------------------------------------- learn
    @app.post("/api/learn")
    def learn(request: LearnRequest) -> dict[str, Any]:
        text_limit = max(1, int(state.config.files.max_text_mib)) * 1024 * 1024
        if len(request.content.encode("utf-8")) > text_limit:
            raise HTTPException(
                413,
                f"文本超过 {text_limit // 1024 // 1024} MB，请拆分后再提交（设置页可调上限）",
            )
        report = state.orchestrator.learn(request)
        return report.model_dump(mode="json")

    @app.get("/api/parse/formats")
    def parse_formats() -> dict[str, Any]:
        return {"extensions": supported_extensions()}

    @app.post("/api/parse-document")
    async def parse_document_upload(file: UploadFile = File(...)) -> dict[str, Any]:
        """Extract plain text from any supported uploaded document."""
        filename = file.filename or "upload.txt"
        suffix = Path(filename).suffix.lower() or ".txt"
        data = await file.read()
        limit = max(1, int(state.config.files.max_upload_mib)) * 1024 * 1024
        if len(data) > limit:
            raise HTTPException(
                413, f"文件超过 {limit // 1024 // 1024} MB，请截取需要的片段再导入（设置页可调上限）"
            )
        temp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as handle:
                handle.write(data)
                temp_path = Path(handle.name)
            text = parse_document(temp_path, filename, max_bytes=limit)
        except DocumentParseError as exc:
            raise HTTPException(400, str(exc)) from exc
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
        return {"filename": filename, "text": text, "chars": len(text)}

    @app.post("/api/parse-segments")
    async def parse_segments_upload(file: UploadFile = File(...)) -> dict[str, Any]:
        """Split an uploaded document into translatable segments with locators.

        docx/xlsx/pptx keep their locators so the translated result can be
        written back in the original format; other formats fall back to
        paragraph segments of the extracted plain text.
        """
        filename = file.filename or "upload.txt"
        suffix = Path(filename).suffix.lower() or ".txt"
        data = await file.read()
        limit = max(1, int(state.config.files.max_upload_mib)) * 1024 * 1024
        if len(data) > limit:
            raise HTTPException(
                413, f"文件超过 {limit // 1024 // 1024} MB，请截取需要的片段再导入（设置页可调上限）"
            )
        temp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as handle:
                handle.write(data)
                temp_path = Path(handle.name)
            segments = parse_segments(temp_path, filename)
            text = parse_document(temp_path, filename, max_bytes=limit)
        except DocumentParseError as exc:
            raise HTTPException(400, str(exc)) from exc
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
        return {
            "filename": filename,
            "segments": segments,
            "text": text,
            "chars": len(text),
            "can_export": suffix in EXPORTABLE_SUFFIXES,
        }

    @app.post("/api/export-document")
    async def export_document(
        file: UploadFile = File(...),
        translations: str = Form("{}"),
    ) -> Response:
        """Write translated segments back into the uploaded file's own format."""
        filename = file.filename or "upload.docx"
        suffix = Path(filename).suffix.lower()
        if suffix not in EXPORTABLE_SUFFIXES:
            raise HTTPException(
                400, "该格式不支持原格式导出（支持 docx / xlsx / pptx），请用纯文本下载"
            )
        try:
            mapping = json.loads(translations)
        except json.JSONDecodeError as exc:
            raise HTTPException(400, "translations 不是合法 JSON") from exc
        if not isinstance(mapping, dict):
            raise HTTPException(400, "translations 必须是 {段落 id: 译文} 的 JSON 对象")
        data = await file.read()
        limit = max(1, int(state.config.files.max_upload_mib)) * 1024 * 1024
        if len(data) > limit:
            raise HTTPException(
                413, f"文件超过 {limit // 1024 // 1024} MB，请截取需要的片段再导入"
            )
        temp_in: Path | None = None
        temp_out: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as handle:
                handle.write(data)
                temp_in = Path(handle.name)
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as handle:
                temp_out = Path(handle.name)
            export_translated(temp_in, filename, {str(k): str(v) for k, v in mapping.items()}, temp_out)
            payload = temp_out.read_bytes()
        except DocumentParseError as exc:
            raise HTTPException(400, str(exc)) from exc
        finally:
            if temp_in is not None:
                temp_in.unlink(missing_ok=True)
            if temp_out is not None:
                temp_out.unlink(missing_ok=True)
        stem = Path(filename).stem
        download_name = f"{stem}.translated{suffix}"
        media_type = {
            ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            ".xlsm": "application/vnd.ms-excel.sheet.macroEnabled.12",
            ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        }.get(suffix, "application/octet-stream")
        return Response(
            content=payload,
            media_type=media_type,
            headers={"Content-Disposition": f'attachment; filename="{download_name}"'},
        )

    @app.post("/api/docs/glossary")
    def docs_glossary(payload: dict[str, Any]) -> dict[str, Any]:
        """Pre-scan a whole document for the terms/corrections that will apply.

        Programmatic (no model call): gives the user the "document glossary"
        before translating so cross-segment consistency is visible upfront.
        """
        text = str(payload.get("text") or "")
        if not text.strip():
            return {"terms": [], "corrections": [], "term_total": 0, "correction_total": 0}
        try:
            request = TranslationRequest(
                text=text,
                source_lang=str(payload.get("source_lang") or "zh"),
                target_lang=str(payload.get("target_lang") or "en"),
                brand=str(payload.get("brand") or "*"),
                version=str(payload.get("version") or "*"),
                project=str(payload.get("project") or "*"),
                domain=(payload.get("domain") or None),
            )
        except Exception as exc:  # noqa: BLE001 - invalid scope values
            raise HTTPException(400, f"范围参数不合法：{exc}") from exc
        context = state.orchestrator.build_context(request)
        terms = context["term_hits"]
        corrections = context["memory_hits"]
        return {
            "terms": [
                {
                    "source": t.source_term, "target": t.target_term,
                    "domain": t.domain or "", "origin": t.origin or "",
                }
                for t in terms
            ],
            "term_total": len(terms),
            "corrections": [
                {
                    "source": c.source_span, "accepted": c.accepted,
                    "rejected": list(c.rejected or []), "note": c.note or "",
                }
                for c in corrections
            ],
            "correction_total": len(corrections),
        }

    @app.get("/api/documents")
    def list_documents(
        brand: str | None = None, version: str | None = None, project: str | None = None,
    ) -> list[dict[str, Any]]:
        return [
            item.model_dump(mode="json")
            for item in state.store.list_documents(brand, version, project)
        ]

    # ------------------------------------------------------------- models
    @app.get("/api/models")
    def list_models() -> dict[str, Any]:
        return {
            "models": [m.model_dump(mode="json") for m in state.config.models],
            "active_model": state.config.active_model,
            "status": state.agent.orchestrator.backend.status(),
        }

    def _reload_after_model_change(config: AppConfig) -> dict[str, Any]:
        save_config(config, state.data_dir)
        state.reload_config()
        return {"ok": True, "models": [m.model_dump(mode="json") for m in state.config.models],
                "active_model": state.config.active_model}

    @app.post("/api/models")
    def create_model(payload: dict[str, Any]) -> dict[str, Any]:
        try:
            profile = ModelProfile.model_validate({
                **payload,
                "id": payload.get("id") or f"mdl_{uuid.uuid4().hex[:10]}",
            })
        except Exception as exc:
            raise HTTPException(400, f"模型配置无效：{exc}") from exc
        if any(item.id == profile.id for item in state.config.models):
            raise HTTPException(400, "模型 id 已存在")
        config = state.config.model_copy(update={"models": [*state.config.models, profile]})
        return _reload_after_model_change(config)

    @app.put("/api/models/{model_id}")
    def update_model(model_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        existing = next((m for m in state.config.models if m.id == model_id), None)
        if existing is None:
            raise HTTPException(404, "模型不存在")
        merged = {**existing.model_dump(mode="json"), **payload, "id": model_id}
        try:
            profile = ModelProfile.model_validate(merged)
        except Exception as exc:
            raise HTTPException(400, f"模型配置无效：{exc}") from exc
        config = state.config.model_copy(
            update={"models": [profile if m.id == model_id else m for m in state.config.models]}
        )
        return _reload_after_model_change(config)

    @app.delete("/api/models/{model_id}")
    def delete_model(model_id: str) -> dict[str, Any]:
        if not any(m.id == model_id for m in state.config.models):
            raise HTTPException(404, "模型不存在")
        models = [m for m in state.config.models if m.id != model_id]
        active = state.config.active_model
        if active == model_id:
            active = ""
        config = state.config.model_copy(update={"models": models, "active_model": active})
        return _reload_after_model_change(config)

    @app.post("/api/models/{model_id}/activate")
    def activate_model(model_id: str) -> dict[str, Any]:
        if not any(m.id == model_id for m in state.config.models):
            raise HTTPException(404, "模型不存在")
        config = state.config.model_copy(update={"active_model": model_id})
        return _reload_after_model_change(config)

    @app.post("/api/models/deactivate")
    def deactivate_model() -> dict[str, Any]:
        config = state.config.model_copy(update={"active_model": ""})
        return _reload_after_model_change(config)

    @app.post("/api/models/{model_id}/test")
    def test_model(model_id: str) -> dict[str, Any]:
        profile = next((m for m in state.config.models if m.id == model_id), None)
        if profile is None:
            raise HTTPException(404, "模型不存在")
        backend = state.agent.orchestrator.backend
        tester = None
        if hasattr(backend, "_profile_backend"):
            tester = backend._profile_backend(profile)
        else:
            backend_settings = BackendSettings(
                backend="openai", base_url=profile.base_url, model=profile.model,
                api_key=profile.api_key, timeout=profile.timeout,
            )
            tester = build_backend(backend_settings, store=state.store)
        if tester is None:
            raise HTTPException(500, "无法创建测试后端")
        try:
            models = tester.list_models()
        except BackendError as exc:
            raise HTTPException(502, str(exc)) from exc
        return {
            "ok": True,
            "models": models,
            "message": f"连接成功，发现 {len(models)} 个模型"
                       + (f"（{', '.join(models[:5])}）" if models else "。"),
        }

    # ----------------------------------------------------------- plugins
    def _referenced_personas(plugin: Any) -> list[dict[str, str]]:
        """Resolve plugin.persona_refs to {id, name} using the persona library."""
        by_id = {persona.id: persona for persona in state.store.list_personas()}
        return [
            {"id": ref, "name": by_id[ref].name}
            for ref in getattr(plugin, "persona_refs", [])
            if ref in by_id
        ]

    @app.get("/api/plugins")
    def list_plugins() -> dict[str, Any]:
        manager = state.plugin_manager()
        enabled = manager.enabled_ids()
        return {
            "plugin_root": str(state.plugin_root),
            "plugins": [
                {
                    **plugin.to_public_dict(),
                    "enabled": plugin.id in enabled,
                    "persona_refs": list(plugin.persona_refs),
                    "referenced_personas": _referenced_personas(plugin),
                }
                for plugin in manager.all()
            ],
        }

    @app.post("/api/plugins/{plugin_id}/toggle")
    def toggle_plugin(plugin_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        manager = state.plugin_manager()
        available = {plugin.id for plugin in manager.all() if plugin.error is None}
        if plugin_id not in available:
            raise HTTPException(404, "插件不存在或加载失败")
        enabled = set(manager.enabled_ids())
        if payload.get("enabled", True):
            enabled.add(plugin_id)
        else:
            enabled.discard(plugin_id)
        state.config = state.config.model_copy(update={"enabled_plugins": sorted(enabled)})
        save_config(state.config, state.data_dir)
        state.orchestrator.config = state.config
        state.orchestrator.plugins = PluginManager(state.plugin_root, state.config.enabled_plugins)
        return {"ok": True, "enabled": sorted(enabled)}

    @app.post("/api/plugins/reload")
    def reload_plugins() -> dict[str, Any]:
        return list_plugins()

    # ------------------------------------------------------- plugin market
    @app.get("/api/plugins/{plugin_id}/detail")
    def plugin_detail(plugin_id: str) -> dict[str, Any]:
        detail = _plugins.get_plugin_detail(state.plugin_root, plugin_id)
        if detail is not None:
            by_id = {persona.id: persona for persona in state.store.list_personas()}
            detail["referenced_personas"] = [
                {"id": ref, "name": by_id[ref].name}
                for ref in detail.get("persona_refs") or []
                if ref in by_id
            ]
        if detail is None:
            raise HTTPException(404, "插件不存在")
        return detail

    @app.put("/api/plugins/{plugin_id}")
    def save_plugin(plugin_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            detail = _plugins.save_plugin_manifest(
                state.plugin_root, payload, original_id=plugin_id
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        except (OSError, json.JSONDecodeError) as exc:
            raise HTTPException(500, f"插件保存失败：{exc}") from exc
        # Re-enable if the id changed.
        enabled = set(state.plugin_manager().enabled_ids())
        enabled.add(detail["id"])
        state.config = state.config.model_copy(update={"enabled_plugins": sorted(enabled)})
        save_config(state.config, state.data_dir)
        state.orchestrator.config = state.config
        state.orchestrator.plugins = PluginManager(state.plugin_root, state.config.enabled_plugins)
        return {"ok": True, "plugin": detail}

    @app.post("/api/plugins/create")
    def create_plugin(payload: dict[str, Any]) -> dict[str, Any]:
        try:
            detail = _plugins.save_plugin_manifest(state.plugin_root, payload)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        except (OSError, json.JSONDecodeError) as exc:
            raise HTTPException(500, f"插件创建失败：{exc}") from exc
        return {"ok": True, "plugin": detail}

    @app.delete("/api/plugins/{plugin_id}")
    def remove_plugin(plugin_id: str) -> dict[str, Any]:
        try:
            deleted = _plugins.delete_plugin(state.plugin_root, plugin_id)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if not deleted:
            raise HTTPException(404, "插件不存在")
        enabled = set(state.plugin_manager().enabled_ids())
        enabled.discard(plugin_id)
        state.config = state.config.model_copy(update={"enabled_plugins": sorted(enabled)})
        save_config(state.config, state.data_dir)
        state.orchestrator.config = state.config
        state.orchestrator.plugins = PluginManager(state.plugin_root, state.config.enabled_plugins)
        return {"ok": True}

    @app.get("/api/marketplace")
    def marketplace() -> dict[str, Any]:
        installed = {plugin.id for plugin in state.plugin_manager().all()}
        catalog = _marketplace.builtin_catalog()
        for item in catalog:
            item["installed"] = item["id"] in installed
            item["term_count"] = len(item.get("terms") or [])
            item["persona_count"] = len(item.get("personas") or [])
        return {"plugins": catalog}

    @app.post("/api/marketplace/install/{plugin_id}")
    def marketplace_install(plugin_id: str) -> dict[str, Any]:
        item = _marketplace.catalog_index().get(plugin_id)
        if item is None:
            raise HTTPException(404, "市场中没有这个插件")
        try:
            detail = _plugins.install_plugin(state.plugin_root, item)
        except (ValueError, OSError, json.JSONDecodeError) as exc:
            raise HTTPException(500, f"安装失败：{exc}") from exc
        return {"ok": True, "plugin": detail}

    # ----------------------------------------------------------- knowledge
    @app.get("/api/knowledge/status")
    def knowledge_status() -> dict[str, Any]:
        knowledge = state.orchestrator.knowledge
        return {
            "enabled": knowledge.enabled(),
            "counts": state.store.count_vectors(),
            "last_error": knowledge.last_error,
            "retrieval": state.config.retrieval.model_dump(mode="json"),
        }

    @app.post("/api/embeddings/test")
    def test_embeddings() -> dict[str, Any]:
        return state.orchestrator.knowledge.probe()

    @app.post("/api/knowledge/reindex")
    def reindex_knowledge() -> dict[str, Any]:
        return state.orchestrator.knowledge.rebuild()

    # ---------------------------------------------------------- settings
    @app.get("/api/settings")
    def get_settings() -> dict[str, Any]:
        return {
            "config": state.config.model_dump(mode="json"),
            "data_dir": str(state.data_dir),
            "plugin_root": str(state.plugin_root),
        }

    @app.put("/api/settings")
    def put_settings(payload: dict[str, Any]) -> dict[str, Any]:
        current = state.config.model_dump(mode="json")
        merged = _deep_merge(current, payload)
        try:
            config = AppConfig.model_validate(merged)
        except Exception as exc:
            raise HTTPException(400, f"配置无效：{exc}") from exc
        save_config(config, state.data_dir)
        state.reload_config()
        return {"ok": True, "config": state.config.model_dump(mode="json")}

    @app.post("/api/settings/test")
    def test_backend(payload: dict[str, Any] | None = None) -> dict[str, Any]:
        if payload and payload.get("backend") == "auto":
            # Auto mode: probe local endpoints and report the result.
            state.agent.orchestrator.backend.refresh()
            status = state.agent.orchestrator.backend.status()
            if status["local"]["reachable"]:
                return {
                    "ok": True,
                    "models": status["local"]["models"],
                    "message": f"已自动检测到本机端点 {status['local']['base_url']}，"
                               f"发现 {len(status['local']['models'])} 个模型"
                               f"（{', '.join(status['local']['models'][:5])}）。",
                }
            return {
                "ok": bool(status["cloud"]["configured"]),
                "models": [],
                "message": (
                    "未检测到本机模型；已配置云端 API Key，将使用云端。"
                    if status["cloud"]["configured"]
                    else "未检测到本机模型，也未配置云端 API Key。"
                ),
            }
        backend_settings = BackendSettings.model_validate(
            _deep_merge(state.config.backend.model_dump(mode="json"), payload or {})
        )
        backend = build_backend(backend_settings, store=state.store)
        if backend_settings.backend == "mock":
            return {"ok": True, "models": ["demo"], "message": "演示模式无需连接。"}
        try:
            models = backend.list_models()
        except BackendError as exc:
            raise HTTPException(502, str(exc)) from exc
        return {
            "ok": True,
            "models": models,
            "message": f"连接成功，发现 {len(models)} 个模型。",
        }

    @app.get("/api/backend/status")
    def backend_status() -> dict[str, Any]:
        """Report local/cloud endpoint availability and current routing."""
        backend = state.agent.orchestrator.backend
        if hasattr(backend, "status"):
            return backend.status()
        return {"mode": getattr(backend, "name", "unknown"), "last_used": ""}

    @app.post("/api/backend/refresh")
    def backend_refresh() -> dict[str, Any]:
        """Re-probe local endpoints (e.g. after starting Ollama)."""
        backend = state.agent.orchestrator.backend
        if hasattr(backend, "refresh"):
            backend.refresh()
        return backend_status()

    # ----------------------------------------------------------- examples
    @app.get("/api/examples")
    def list_examples() -> list[dict[str, str]]:
        folder = state.data_dir.parent / "examples"
        if not folder.is_dir():
            folder = Path(__file__).resolve().parent.parent / "examples"
        if not folder.is_dir():
            return []
        examples = []
        for path in sorted(folder.glob("*.md")) + sorted(folder.glob("*.txt")):
            try:
                examples.append(
                    {"name": path.name, "content": path.read_text(encoding="utf-8")}
                )
            except OSError:
                continue
        return examples

    # ------------------------------------------------------------- static
    if STATIC_DIR.is_dir():
        app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.get("/")
    def index() -> FileResponse:
        # no-cache：入口必须每次回源校验，否则浏览器用旧 index.html，?v= 版本号形同虚设
        return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})

    return app


def _check_status(payload: dict[str, Any]) -> None:
    status = payload.get("status")
    if status is not None and status not in STATUSES:
        raise HTTPException(400, "未知状态")


def _deep_merge(base: dict, update: dict) -> dict:
    result = dict(base)
    for key, value in (update or {}).items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result
