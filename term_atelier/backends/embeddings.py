"""OpenAI-compatible embedding client (``POST {base_url}/embeddings``).

Works with local llama.cpp / Ollama serving a small GGUF model
(bge-small-zh ~100 MB, bge-base-zh ~200 MB, bge-m3 ~2 GB) or a cloud API
(SiliconFlow BGE-M3, OpenAI text-embedding-3-small).  Same protocol-only
philosophy as the chat backends: no model weights shipped, no SDK.
"""

from __future__ import annotations

import httpx
from pydantic import BaseModel

from ..models import EmbeddingSettings


class EmbeddingError(RuntimeError):
    """Raised when the embedding endpoint is unreachable or misconfigured."""


class EmbeddingClient:
    def __init__(self, settings: EmbeddingSettings) -> None:
        self.settings = settings
        self.base_url = settings.base_url.rstrip("/")

    @property
    def endpoint(self) -> str:
        if self.base_url.endswith("/embeddings"):
            return self.base_url
        return f"{self.base_url}/embeddings"

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.settings.api_key and self.settings.api_key != "not-needed":
            headers["Authorization"] = f"Bearer {self.settings.api_key}"
        return headers

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed texts in batches, preserving order."""
        if not texts:
            return []
        vectors: list[list[float]] = []
        batch = max(1, self.settings.batch_size)
        for start in range(0, len(texts), batch):
            vectors.extend(self._embed_batch(texts[start : start + batch]))
        return vectors

    def _embed_batch(self, texts: list[str]) -> list[list[float]]:
        payload = {"model": self.settings.model, "input": texts}
        try:
            response = httpx.post(
                self.endpoint, json=payload, headers=self._headers(),
                timeout=self.settings.timeout,
            )
        except httpx.HTTPError as exc:
            raise EmbeddingError(
                f"无法连接 embedding 服务 {self.base_url}：{exc}。"
                "请确认 llama.cpp / Ollama 已加载 embedding 模型，或云端 base_url / key 正确。"
            ) from exc
        if response.status_code >= 400:
            raise EmbeddingError(
                f"embedding 服务返回 HTTP {response.status_code}：{response.text[:200]}。"
                "请检查 model 名称与 base_url（应为 /v1 前缀）。"
            )
        try:
            data = response.json().get("data") or []
        except ValueError as exc:
            raise EmbeddingError("embedding 服务返回的不是 JSON，请检查 base_url。") from exc
        if len(data) != len(texts):
            raise EmbeddingError(
                f"embedding 返回 {len(data)} 条，期望 {len(texts)} 条（部分服务不支持批量，可把 batch_size 调成 1）。"
            )
        ordered = sorted(data, key=lambda item: item.get("index", 0))
        return [list(map(float, item.get("embedding") or [])) for item in ordered]


def cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = norm_a = norm_b = 0.0
    for x, y in zip(a, b):
        dot += x * y
        norm_a += x * x
        norm_b += y * y
    if norm_a <= 0 or norm_b <= 0:
        return 0.0
    return dot / (norm_a**0.5 * norm_b**0.5)


class EmbeddingProbe(BaseModel):
    ok: bool
    dimension: int = 0
    error: str = ""
