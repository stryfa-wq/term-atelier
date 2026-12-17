"""Inference backends.  The orchestrator only knows this protocol."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


class BackendError(RuntimeError):
    """A backend failure with a message that tells the user what to check."""


@runtime_checkable
class LLMBackend(Protocol):
    name: str
    model: str

    def complete(self, messages: list[dict[str, str]], **kwargs: Any) -> str:
        """Return the assistant text for a chat-style message list."""
        ...


def build_backend(settings, store=None) -> LLMBackend:
    """Create the configured backend.  Kept here so CLI/web/MCP share one path."""
    from ..config import AppConfig
    from .mock import MockBackend
    from .openai_compat import OpenAICompatBackend
    from .router import RouterBackend

    # If a full AppConfig is passed, the router handles all three modes.
    if isinstance(settings, AppConfig):
        return RouterBackend(settings, store=store)

    if settings.backend == "mock":
        return MockBackend(store=store)
    if settings.backend == "auto":
        config = AppConfig(backend=settings)
        return RouterBackend(config, store=store)
    return OpenAICompatBackend(
        base_url=settings.base_url,
        api_key=settings.api_key,
        model=settings.model,
        temperature=settings.temperature,
        timeout=settings.timeout,
        max_tokens=settings.max_tokens,
    )
