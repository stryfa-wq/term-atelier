"""Pydantic data structures.  All are self-designed for this project."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Status = Literal["candidate", "approved", "retired"]
Register = Literal["formal", "casual", "technical"]
GuardStatus = Literal["clean", "rewritten", "degraded"]
DocumentKind = Literal["doc", "chat", "other"]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class _Base(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)


class TermEntry(_Base):
    id: str = ""
    brand: str = Field(min_length=1)
    version: str = Field(min_length=1)
    # "*" = 通用（所有项目生效）；否则只在该项目的工作范围内生效。
    project: str = "*"
    source_lang: str = Field(min_length=2)
    target_lang: str = Field(min_length=2)
    domain: str | None = None
    source_term: str = Field(min_length=1)
    target_term: str = Field(min_length=1)
    aliases: list[str] = Field(default_factory=list)
    source_ref: str | None = None
    note: str | None = None
    status: Status = "candidate"
    origin: str = "manual"
    created_at: str = ""
    updated_at: str = ""


class Correction(_Base):
    id: str = ""
    brand: str = Field(min_length=1)
    version: str = Field(min_length=1)
    project: str = "*"
    source_lang: str = Field(min_length=2)
    target_lang: str = Field(min_length=2)
    domain: str | None = None
    source_span: str = Field(min_length=1)
    accepted: str = Field(min_length=1)
    rejected: list[str] = Field(default_factory=list)
    source_ref: str | None = None
    note: str | None = None
    status: Status = "candidate"
    origin: str = "manual"
    created_at: str = ""
    updated_at: str = ""


class StyleExample(_Base):
    source: str
    target: str


class Persona(_Base):
    id: str = ""
    brand: str = "*"
    version: str = "*"
    project: str = "*"
    name: str = Field(min_length=1)
    lang_pair: str = "*"
    tone: Register = "formal"
    system_prompt: str = Field(min_length=1)
    examples: list[StyleExample] = Field(default_factory=list)
    origin: str = "manual"
    readonly: bool = False
    created_at: str = ""
    updated_at: str = ""


class Document(_Base):
    id: str = ""
    brand: str = Field(min_length=1)
    version: str = Field(min_length=1)
    project: str = "*"
    title: str = Field(min_length=1)
    kind: DocumentKind = "doc"
    source_lang: str = Field(min_length=2)
    target_lang: str = Field(min_length=2)
    content: str = ""
    learned_at: str = ""
    created_at: str = ""


class DocSession(_Base):
    """One document-translation session (survives refresh + shown in history)."""

    id: str = ""
    filename: str = ""
    brand: str = "*"
    version: str = "*"
    project: str = "*"
    source_lang: str = "zh"
    target_lang: str = "en"
    source_text: str = ""
    # Each chunk: {text, translation, status, error, steps, result}
    chunks: list[dict[str, Any]] = Field(default_factory=list)
    created_at: str = ""
    updated_at: str = ""


class Product(_Base):
    """A product line (brand) the workbench can scope terms/personas to."""

    id: str = Field(min_length=1)
    name: str = ""
    versions: list[str] = Field(default_factory=list)
    domains: list[str] = Field(default_factory=list)
    note: str = ""


class Project(_Base):
    """A customer/rollout project; terms and knowledge can be scoped to it.

    ``brands`` lists the product lines the project covers ("*" = all);
    ``domains`` is the project's own category list (empty = inherit the
    product's categories).
    """

    id: str = Field(min_length=1)
    name: str = ""
    brands: list[str] = Field(default_factory=lambda: ["*"])
    domains: list[str] = Field(default_factory=list)
    note: str = ""


def _default_products() -> list["Product"]:
    return [Product(
        id="kingdee_cloud_star", name="金蝶云星瀚", versions=["v8"],
        domains=["财务", "供应链", "制造", "平台"],
    )]


class PolishStyle(_Base):
    """A named pre-translation polishing scenario (email / chat / ...)."""

    key: str = Field(min_length=1)
    label: str = ""
    instruction: str = ""


def _default_polish_styles() -> list["PolishStyle"]:
    return [
        PolishStyle(key="email", label="邮件", instruction=(
            "This is a customer-facing email: open with a proper greeting, use "
            "complete sentences, close with a courteous sign-off; professional, no slang."
        )),
        PolishStyle(key="work_chat", label="工作聊天", instruction=(
            "This is an internal work chat message: get to the point in one or two "
            "short sentences, friendly professional tone, skip formal greetings."
        )),
        PolishStyle(key="private_chat", label="私聊", instruction=(
            "This is a one-to-one message to a colleague: casual and direct, short, "
            "still exact about numbers, codes and menu paths."
        )),
        PolishStyle(key="group_chat", label="群聊", instruction=(
            "This is a group chat message: address the group briefly, keep it short "
            "and skimmable, no long greetings; say who it concerns when clear."
        )),
        PolishStyle(key="announcement", label="公告通知", instruction=(
            "This is an announcement or notice: neutral, polite broadcast tone, "
            "structured, no personal asides."
        )),
        PolishStyle(key="ticket_reply", label="工单回复", instruction=(
            "This is a support ticket reply: restate the issue in one line, give "
            "numbered steps, and say what happens next; polite, precise, no fluff."
        )),
        PolishStyle(key="escalation", label="客诉致歉", instruction=(
            "This is a complaint or escalation reply: acknowledge the impact "
            "sincerely, apologize once without over-apologizing, then state the "
            "concrete fix and timeline; calm, professional."
        )),
        PolishStyle(key="incident_notice", label="故障公告", instruction=(
            "This is an incident or outage notice: what happened, who is affected, "
            "current status and when the next update comes; neutral, factual, no blame."
        )),
        PolishStyle(key="meeting_notes", label="会议纪要", instruction=(
            "This is meeting minutes: neutral recorded tone, bullets for decisions "
            "and action items with owners and dates, no personal commentary."
        )),
        PolishStyle(key="release_note", label="发版说明", instruction=(
            "This is a release note: group changes under clear headings (new "
            "features / fixes / known issues), keep version and module names exact, "
            "neutral voice."
        )),
        PolishStyle(key="faq", label="FAQ 问答", instruction=(
            "This is a FAQ entry: the question as one clear user-facing sentence, "
            "the answer in short paragraphs or steps, address the reader as you, "
            "no chit-chat."
        )),
        PolishStyle(key="guide", label="操作指引", instruction=(
            "This is an operation guide: numbered imperative steps, name every menu "
            "path and button exactly, warn about side effects before the step that "
            "causes them."
        )),
        PolishStyle(key="quick_reply", label="即时快答", instruction=(
            "This is a quick instant answer: one or two sentences, the answer first, "
            "warm but no ceremony; keep codes, numbers and paths exact."
        )),
        PolishStyle(key="formal_letter", label="正式函件", instruction=(
            "This is a formal letter: proper salutation and closing, complete "
            "sentences, formal register, no contractions or informal abbreviations."
        )),
        PolishStyle(key="training", label="培训材料", instruction=(
            "This is training material: briefly explain why, then the steps; simple "
            "sentences, consistent terminology, friendly instructor tone."
        )),
    ]


class PolishSettings(_Base):
    """Which polishing scenario 「先润色原文」 applies by default."""

    default_style: str = "email"
    styles: list[PolishStyle] = Field(default_factory=_default_polish_styles)


class TranslationRequest(_Base):
    text: str = Field(min_length=1)
    source_lang: str = Field(default="zh", min_length=2)
    target_lang: str = Field(default="en", min_length=2)
    brand: str = Field(min_length=1)
    version: str = Field(min_length=1)
    # "*" = 通用范围：通用 + 当前产品/项目的知识都会参与；条目本身也可标通用/按产品/按项目。
    project: str = "*"
    domain: str | None = None
    persona_id: str | None = None
    show_prompt: bool = False
    # Pre-polish the source (politeness/clarity) before translating.
    polish: bool = False
    # Which polishing scenario to use (email/work_chat/private_chat/group_chat/
    # announcement or a custom key from settings); empty = settings default.
    polish_style: str | None = None
    # Target country for locale-specific banned-word checks (US/DE/JP/...).
    country: str | None = None
    # 文档分段翻译时的上下文：上一段原文/译文（只作参考，帮助跨段指代与衔接一致）
    prev_source: str | None = None
    prev_translation: str | None = None
    # 本文档术语表（预扫描汇总，来自 doc glossary；按段仍会精确命中注入）
    doc_terms: list[dict[str, str]] | None = None


class TranslationResult(_Base):
    translation: str
    source_lang: str
    target_lang: str
    brand: str
    version: str
    project: str = "*"
    memory_hits: list[Correction] = Field(default_factory=list)
    term_hits: list[TermEntry] = Field(default_factory=list)
    persona: Persona | None = None
    guard_status: GuardStatus = "clean"
    guard_notes: list[str] = Field(default_factory=list)
    polished_source: str | None = None
    backend: str = ""
    model: str = ""
    prompt_system: str | None = None
    used_plugins: list[str] = Field(default_factory=list)
    history_id: str | None = None


AgentStepKind = Literal[
    "polish", "retrieve", "plan", "draft", "review", "guards", "final", "error", "info"
]
AgentRunStatus = Literal["queued", "running", "done", "error"]


class AgentStep(BaseModel):
    """One visible step of the agent's trajectory shown in the single window."""

    model_config = ConfigDict(str_strip_whitespace=True)

    kind: AgentStepKind
    title: str
    detail: str = ""
    # Structured payload for a step (e.g. the retrieve step lists exactly which
    # terms / corrections / persona / plugins were injected).  Persisted with
    # the history entry so the "what knowledge was used" view can be replayed.
    data: dict[str, Any] = Field(default_factory=dict)
    elapsed_ms: int = 0
    at: str = Field(default_factory=now_iso)


class AgentTranslateRequest(TranslationRequest):
    """Translate through the visible multi-step agent loop."""

    deep: bool = True
    max_rounds: int = Field(default=2, ge=1, le=4)


class AgentRun(BaseModel):
    id: str
    status: AgentRunStatus = "queued"
    request: AgentTranslateRequest | None = None
    steps: list[AgentStep] = Field(default_factory=list)
    result: TranslationResult | None = None
    error: str | None = None
    created_at: str = Field(default_factory=now_iso)
    updated_at: str = Field(default_factory=now_iso)


class HistoryEntry(_Base):
    """One recorded translation conversation (history + persona distillation)."""

    id: str = ""
    brand: str = Field(min_length=1)
    version: str = Field(min_length=1)
    project: str = "*"
    source_lang: str = Field(min_length=2)
    target_lang: str = Field(min_length=2)
    domain: str | None = None
    source_text: str = Field(min_length=1)
    draft_text: str = ""
    final_text: str = Field(min_length=1)
    persona_id: str | None = None
    model: str = ""
    run_id: str | None = None
    edited: bool = False
    guard_status: GuardStatus = "clean"
    polished_source: str | None = None
    steps: list[dict[str, Any]] = Field(default_factory=list)
    created_at: str = ""


class HistoryEditInput(_Base):
    """User-corrected final text for a history entry (becomes a correction)."""

    final_text: str = Field(min_length=1)


class PersonaDistillRequest(_Base):
    """Distill an editable persona from recorded translation history."""

    brand: str = Field(min_length=1)
    version: str = Field(min_length=1)
    project: str = "*"
    source_lang: str = Field(default="zh", min_length=2)
    target_lang: str = Field(default="en", min_length=2)
    limit: int = Field(default=30, ge=5, le=100)
    name: str | None = None


class LearnRequest(_Base):
    content: str = Field(min_length=1)
    brand: str = Field(min_length=1)
    version: str = Field(min_length=1)
    project: str = "*"
    title: str = Field(min_length=1)
    kind: DocumentKind = "doc"
    source_lang: str = Field(default="zh", min_length=2)
    target_lang: str = Field(default="en", min_length=2)
    domain: str | None = None


class LearningReport(_Base):
    document_id: str = ""
    title: str = ""
    terms_added: list[TermEntry] = Field(default_factory=list)
    corrections_added: list[Correction] = Field(default_factory=list)
    duplicates: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    used_llm: bool = False


class PersonaInput(_Base):
    id: str | None = None
    brand: str = "*"
    version: str = "*"
    project: str = "*"
    name: str = Field(min_length=1)
    lang_pair: str = "*"
    tone: Register = "formal"
    system_prompt: str = Field(min_length=1)
    examples: list[StyleExample] = Field(default_factory=list)


class QualitySettings(_Base):
    min_ratio: float = Field(default=0.15, ge=0)
    max_ratio: float = Field(default=5.0, gt=0)


BackendMode = Literal["mock", "openai", "auto"]
EndpointRole = Literal["auto", "local", "cloud"]


class BackendSettings(_Base):
    """The primary endpoint.

    ``backend="auto"`` probes known local OpenAI-compatible endpoints first;
    if one is reachable it is used, otherwise the cloud endpoint is used.
    """

    backend: BackendMode = "mock"
    base_url: str = "http://localhost:11434/v1"
    api_key: str = ""
    model: str = "qwen2.5:14b"
    temperature: float = 0.2
    timeout: float = 120.0
    max_tokens: int | None = None
    role: EndpointRole = "auto"

    # Cloud fallback used by auto mode and by the review stage in split mode.
    cloud_base_url: str = "https://api.deepseek.com/v1"
    cloud_api_key: str = ""
    cloud_model: str = "deepseek-chat"

    @field_validator("base_url", "cloud_base_url")
    @classmethod
    def _strip_slash(cls, value: str) -> str:
        return value.rstrip("/")


class RoutingSettings(_Base):
    """How the agent loop picks a backend for each stage."""

    mode: Literal["auto", "local", "cloud"] = "auto"
    draft_local: bool = True       # first draft uses the local endpoint
    review_cloud: bool = True      # deep review uses the cloud endpoint
    failover: bool = True          # fall back to the other endpoint on failure
    local_candidates: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:11434/v1",   # Ollama
            "http://localhost:8080/v1",    # llama.cpp server
            "http://localhost:8082/v1",    # llama.cpp / OpenAI-compatible on 8082
            "http://localhost:8081/v1",    # llama.cpp variant
            "http://localhost:8000/v1",    # vLLM
            "http://localhost:1234/v1",    # LM Studio
        ]
    )
    probe_timeout: float = 1.5


class ModelProfile(_Base):
    """A named model endpoint the user can add, edit and switch between."""

    id: str = ""
    name: str = ""
    base_url: str = Field(min_length=1)
    api_key: str = ""
    model: str = Field(min_length=1)
    kind: Literal["local", "cloud"] = "local"
    temperature: float = 0.2
    timeout: float = 120.0
    # Optional scope: when set, this model only handles matching requests.
    # Language patterns accept "zh-en", "*-en", "zh-*"; empty = all.
    lang_pairs: list[str] = Field(default_factory=list)
    domains: list[str] = Field(default_factory=list)

    @field_validator("base_url")
    @classmethod
    def _strip_slash(cls, value: str) -> str:
        return value.rstrip("/")


# Borrowed idea (MaiBot's per-task model config): each pipeline task can be
# pinned to its own model with its own timeout / max_tokens.  Keys are fixed:
# draft (first draft), review (deep review), learn (document extraction),
# distill (persona distillation).
TRANSLATION_TASKS = ("draft", "review", "learn", "distill")


class TaskModelSettings(_Base):
    """Per-task model assignment; empty model_id follows the normal routing."""

    model_id: str = ""
    timeout: float | None = None
    max_tokens: int | None = None


class EmbeddingSettings(_Base):
    """Optional OpenAI-compatible /v1/embeddings endpoint for semantic recall.

    Works with local llama.cpp / Ollama serving a few-hundred-MB model
    (bge-small-zh ~100MB, bge-base-zh ~200MB, bge-m3 ~2GB) or a cloud API
    (SiliconFlow BGE-M3, OpenAI text-embedding-3-small).  Disabled by default:
    retrieval falls back to lexical matching (Aho-Corasick + n-gram).
    """

    enabled: bool = False
    base_url: str = "http://localhost:8083/v1"
    api_key: str = ""
    model: str = "bge-small-zh-v1.5"
    timeout: float = 30.0
    batch_size: int = 32


class RetrievalSettings(_Base):
    """How much knowledge gets fed to the model (pre-filtering knobs)."""

    max_terms: int = 40          # hard cap on injected terms
    max_corrections: int = 15    # hard cap on injected corrections
    max_history: int = 3         # style examples from past conversations
    budget_chars: int = 6000     # char budget for the knowledge section
    chunk_chars: int = 1200      # split longer sources into per-chunk retrieval
    vector_top_k: int = 12       # semantic candidates per kind
    vector_min_score: float = 0.35  # cosine threshold to accept a vector hit


class FileSettings(_Base):
    """Upload / parse size limits, configurable like MaiBot's [files] section."""

    max_upload_mib: float = 8.0
    max_text_mib: float = 8.0


class AppConfig(_Base):
    backend: BackendSettings = Field(default_factory=BackendSettings)
    default_brand: str = "kingdee_cloud_star"
    default_version: str = "v8"
    default_project: str = "*"
    quality: QualitySettings = Field(default_factory=QualitySettings)
    routing: RoutingSettings = Field(default_factory=RoutingSettings)
    models: list[ModelProfile] = Field(default_factory=list)
    active_model: str = ""
    task_models: dict[str, TaskModelSettings] = Field(default_factory=dict)
    files: FileSettings = Field(default_factory=FileSettings)
    embedding: EmbeddingSettings = Field(default_factory=EmbeddingSettings)
    retrieval: RetrievalSettings = Field(default_factory=RetrievalSettings)
    polish: PolishSettings = Field(default_factory=PolishSettings)
    products: list[Product] = Field(default_factory=_default_products)
    projects: list[Project] = Field(default_factory=list)
    enabled_plugins: list[str] | None = None
