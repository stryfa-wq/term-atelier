"""Endpoint routing: auto-detect local OpenAI-compatible endpoints, fall back
to the cloud, and let the agent use different endpoints per stage.

This is the "configure DeepSeek and still use the local model automatically"
layer.  It implements the same LLMBackend protocol, so the orchestrator and
agent loop are unchanged.

Detection is deliberately conservative: a candidate is considered available
only when ``GET /v1/models`` returns HTTP 200 with a JSON object.  Results are
cached per process and can be refreshed from the UI.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Any

import httpx

from ..models import AppConfig, BackendSettings, ModelProfile, RoutingSettings
from ..normalize import pair_matches
from .base import BackendError, LLMBackend
from .mock import MockBackend
from .openai_compat import OpenAICompatBackend


@dataclass
class EndpointInfo:
    role: str
    base_url: str
    model: str
    models: list[str] = field(default_factory=list)
    reachable: bool = False
    last_error: str | None = None


class RouterBackend:
    """A backend that routes each call to a local or cloud endpoint."""

    name = "router"

    def __init__(self, config: AppConfig, store=None) -> None:
        self.config = config
        self.settings: BackendSettings = config.backend
        self.routing: RoutingSettings = config.routing
        self._lock = threading.Lock()
        self._detected: EndpointInfo | None = None
        self._cache_checked = False
        self.last_used: str = ""

        # Mock mode short-circuits everything.
        self._mock = MockBackend(store=store) if self.settings.backend == "mock" else None

        self._cloud = OpenAICompatBackend(
            base_url=self.settings.cloud_base_url,
            model=self.settings.cloud_model,
            api_key=self.settings.cloud_api_key,
            temperature=self.settings.temperature,
            timeout=self.settings.timeout,
            max_tokens=self.settings.max_tokens,
        )

    # ----------------------------------------------------------- construction
    def _active_profile(self) -> ModelProfile | None:
        """The user-pinned model, if any (takes priority over auto routing)."""
        if not self.config.active_model:
            return None
        for profile in self.config.models:
            if profile.id == self.config.active_model:
                return profile
        return None

    def _profile_matches(self, profile: ModelProfile, pair: str, domain: str | None) -> bool:
        """Check optional language-pair/domain scope of a model profile."""
        if profile.lang_pairs:
            if not pair or not any(pair_matches(pattern, pair) for pattern in profile.lang_pairs):
                return False
        if profile.domains:
            if not domain or not any(
                pattern == "*" or pattern == domain for pattern in profile.domains
            ):
                return False
        return True

    def _select_profile(self, pair: str, domain: str | None) -> ModelProfile | None:
        """Pick the model for this request.

        Priority:
        1. a model with an explicit matching language-pair/domain scope
           (specialised small model handles only that kind of request),
        2. the globally active model if it is compatible,
        3. otherwise fall back to auto-detection/cloud routing.
        """
        for profile in self.config.models:
            if (profile.lang_pairs or profile.domains) and self._profile_matches(profile, pair, domain):
                return profile
        active = self._active_profile()
        if active is not None and self._profile_matches(active, pair, domain):
            return active
        return None

    def _profile_backend(
        self, profile: ModelProfile, *,
        timeout: float | None = None, max_tokens: int | None = None,
    ) -> OpenAICompatBackend:
        return OpenAICompatBackend(
            base_url=profile.base_url,
            model=profile.model,
            api_key=profile.api_key,
            temperature=profile.temperature,
            timeout=timeout if timeout is not None else profile.timeout,
            max_tokens=max_tokens if max_tokens is not None else self.settings.max_tokens,
        )

    def _task_config(self, task: str | None):
        """Per-task model assignment (draft / review / learn / distill)."""
        if not task:
            return None
        return self.config.task_models.get(task)

    @staticmethod
    def _with_overrides(
        backend: LLMBackend, timeout: float | None, max_tokens: int | None,
    ) -> LLMBackend:
        """Rebuild an OpenAI-compatible backend with per-task limits."""
        if not isinstance(backend, OpenAICompatBackend):
            return backend
        if timeout is None and max_tokens is None:
            return backend
        return OpenAICompatBackend(
            base_url=backend.base_url,
            model=backend.model,
            api_key=backend.api_key,
            temperature=backend.temperature,
            timeout=timeout if timeout is not None else backend.timeout,
            max_tokens=max_tokens if max_tokens is not None else backend.max_tokens,
        )

    @property
    def model(self) -> str:
        profile = self._active_profile()
        if profile is not None:
            return profile.model
        if self._mock:
            return self._mock.model
        info = self._detect_local()
        if info and info.reachable:
            return info.model
        return self._cloud.model

    def _local_backend(self, info: EndpointInfo) -> OpenAICompatBackend:
        return OpenAICompatBackend(
            base_url=info.base_url,
            model=info.model,
            api_key=self.settings.api_key or "not-needed",
            temperature=self.settings.temperature,
            timeout=self.settings.timeout,
            max_tokens=self.settings.max_tokens,
        )

    # -------------------------------------------------------------- detection
    def _probe(self, base_url: str) -> tuple[list[str], str | None]:
        url = base_url.rstrip("/") + "/models"
        try:
            response = httpx.get(
                url,
                headers={"Content-Type": "application/json"},
                timeout=self.routing.probe_timeout,
            )
        except httpx.HTTPError as exc:
            return [], f"{type(exc).__name__}: {exc}"
        if response.status_code >= 400:
            return [], f"HTTP {response.status_code}"
        try:
            data = response.json()
        except ValueError:
            return [], "响应不是 JSON"
        if not isinstance(data, dict):
            return [], "响应不是对象"
        # Standard OpenAI: {"data": [{"id": ...}]}.  Some llama.cpp builds use
        # {"models": [{"name": ...}]} instead; accept both so detection never
        # misses a working local server just because of a schema variant.
        models: list[str] = []
        for item in data.get("data") or []:
            if isinstance(item, dict) and item.get("id"):
                models.append(str(item["id"]))
        for item in data.get("models") or []:
            if isinstance(item, dict):
                value = item.get("id") or item.get("name")
                if value and str(value) not in models:
                    models.append(str(value))
        return models, None

    def _detect_local(self) -> EndpointInfo | None:
        """Find the first reachable local endpoint (cached)."""
        if self._cache_checked:
            return self._detected
        with self._lock:
            if self._cache_checked:
                return self._detected
            # Respect the configured candidate list verbatim.  It already
            # includes the standard local ports by default; a user who narrows
            # it (or a test that isolates from real servers) must be honoured.
            candidates = list(dict.fromkeys(
                [*self.routing.local_candidates, self.settings.base_url]
            ))
            errors: list[str] = []
            for base_url in candidates:
                if self.settings.backend == "openai" and self.settings.role == "cloud":
                    # Explicit cloud role: never treat the configured local
                    # endpoint as the primary; skip probing entirely.
                    break
                models, error = self._probe(base_url)
                if models is not None and not error:
                    # Prefer the configured model only if the endpoint actually
                    # advertises it; otherwise use the endpoint's own first model.
                    # This avoids 404s when the config still holds a stale name
                    # like "qwen2.5:14b" from a previous demo setup.
                    if models and self.settings.model and self.settings.model not in models:
                        model = models[0]
                    else:
                        model = self.settings.model or (models[0] if models else "local-model")
                    self._detected = EndpointInfo(
                        role="local", base_url=base_url, model=model,
                        models=models, reachable=True,
                    )
                    break
                errors.append(f"{base_url}: {error}")
            if self._detected is None:
                self._detected = EndpointInfo(
                    role="local", base_url=self.settings.base_url,
                    model=self.settings.model, models=[], reachable=False,
                    last_error="；".join(errors) or "没有配置候选端点",
                )
            self._cache_checked = True
            return self._detected

    def refresh(self) -> EndpointInfo | None:
        """Force a re-probe (called by the UI 'refresh' button)."""
        with self._lock:
            self._cache_checked = False
            self._detected = None
        return self._detect_local()

    # ------------------------------------------------------------- completion
    def _pick(
        self, role: str, *, pair: str = "", domain: str | None = None,
        task: str | None = None, ignore_active: bool = False,
    ) -> tuple[LLMBackend, EndpointInfo]:
        task_cfg = self._task_config(task)
        # 1. an explicit per-task model assignment wins over everything.
        if not ignore_active and task_cfg is not None and task_cfg.model_id:
            for profile in self.config.models:
                if profile.id == task_cfg.model_id:
                    info = EndpointInfo(
                        role=profile.kind, base_url=profile.base_url,
                        model=profile.model, reachable=True,
                    )
                    return self._profile_backend(
                        profile, timeout=task_cfg.timeout, max_tokens=task_cfg.max_tokens,
                    ), info
        # A matching specialised model (or the active model) wins over auto
        # routing and even over mock mode, so the page uses what it shows.
        profile = None if ignore_active else self._select_profile(pair, domain)
        if profile is not None:
            info = EndpointInfo(
                role=profile.kind, base_url=profile.base_url,
                model=profile.model, reachable=True,
            )
            return self._profile_backend(
                profile, timeout=task_cfg.timeout if task_cfg else None,
                max_tokens=task_cfg.max_tokens if task_cfg else None,
            ), info
        if self._mock:
            return self._mock, EndpointInfo("mock", "demo", "demo", reachable=True)

        mode = self.routing.mode
        local = self._detect_local()

        cloud_info = EndpointInfo(
            role="cloud",
            base_url=self.settings.cloud_base_url,
            model=self.settings.cloud_model,
            reachable=bool(self.settings.cloud_api_key),
        )

        if mode == "local":
            if not local or not local.reachable:
                raise BackendError(
                    "路由模式为「仅本地」，但没有检测到可用的本地端点。请启动 Ollama / llama.cpp / vLLM，"
                    "或在设置里切换为自动/仅云端。"
                )
            return self._local_backend(local), local
        if mode == "cloud":
            if not cloud_info.reachable:
                raise BackendError(
                    "路由模式为「仅云端」，但没有配置云端 API Key。请在设置里填写 DeepSeek API Key。"
                )
            return self._cloud, cloud_info

        # auto mode: role hint decides preference, then availability.
        prefer_cloud = role == "cloud" and self.routing.review_cloud
        prefer_local = role == "local" and self.routing.draft_local

        if prefer_cloud and cloud_info.reachable:
            return self._cloud, cloud_info
        if prefer_local and local and local.reachable:
            return self._local_backend(local), local
        if role == "cloud" and cloud_info.reachable:
            return self._cloud, cloud_info
        if local and local.reachable:
            return self._local_backend(local), local
        if cloud_info.reachable:
            return self._cloud, cloud_info
        raise BackendError(
            "没有可用的推理端点：本机 Ollama/llama.cpp/vLLM 未启动，且云端 API Key 未配置。"
            "请在设置里配置 DeepSeek API Key，或启动本地模型。"
        )

    def complete(self, messages: list[dict[str, str]], **kwargs: Any) -> str:
        role = kwargs.get("role") or "auto"
        source_lang = kwargs.get("source_lang") or ""
        target_lang = kwargs.get("target_lang") or ""
        pair = f"{source_lang}-{target_lang}" if source_lang and target_lang else ""
        domain = kwargs.get("domain")
        task = kwargs.get("task")
        primary, info = self._pick(role, pair=pair, domain=domain, task=task)
        task_cfg = self._task_config(task)
        if task_cfg is not None and info.role != "mock" and not (
            task_cfg.model_id and info.model != "demo"
        ):
            # per-task timeout / max_tokens also apply to auto-detected endpoints
            primary = self._with_overrides(primary, task_cfg.timeout, task_cfg.max_tokens)
        self.last_used = f"{info.role}:{info.base_url}:{info.model}"
        try:
            return primary.complete(messages, **{k: v for k, v in kwargs.items() if k != "role"})
        except BackendError as exc:
            if not self.routing.failover or self._mock:
                raise
            # Try the other endpoint once.
            fallback_role = "local" if info.role == "cloud" else "cloud"
            try:
                secondary, other = self._pick(
                    fallback_role, pair=pair, domain=domain, ignore_active=True
                )
                if other.role == info.role:
                    raise BackendError("没有可切换的备用端点") from exc
            except BackendError:
                raise exc
            result = secondary.complete(messages, **{k: v for k, v in kwargs.items() if k != "role"})
            self.last_used = f"{other.role}:{other.base_url}:{other.model} (故障转移)"
            return result

    # ------------------------------------------------------------------ status
    def status(self) -> dict[str, Any]:
        local = self._detect_local()
        profile = self._active_profile()
        return {
            "mode": self.routing.mode,
            "mock": self._mock is not None and profile is None,
            "active_model": (
                {
                    "id": profile.id, "name": profile.name, "model": profile.model,
                    "base_url": profile.base_url, "kind": profile.kind,
                }
                if profile is not None else None
            ),
            "local": {
                "reachable": bool(local and local.reachable),
                "base_url": local.base_url if local else "",
                "model": local.model if local else "",
                "models": local.models if local else [],
                "last_error": local.last_error if local else None,
            },
            "cloud": {
                "configured": bool(self.settings.cloud_api_key),
                "base_url": self.settings.cloud_base_url,
                "model": self.settings.cloud_model,
            },
            "routing": {
                "draft_local": self.routing.draft_local,
                "review_cloud": self.routing.review_cloud,
                "failover": self.routing.failover,
            },
            "last_used": self.last_used,
        }
