"""The single real backend: any OpenAI-compatible /chat/completions endpoint.

Works unchanged with Ollama, llama.cpp server, vLLM, LM Studio, or a cloud
provider.  Only base_url, api_key and model differ.
"""

from __future__ import annotations

import httpx

from .base import BackendError


class OpenAICompatBackend:
    name = "openai-compat"

    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str = "",
        temperature: float = 0.2,
        timeout: float = 120.0,
        max_tokens: int | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key or "not-needed"
        self.temperature = temperature
        self.timeout = timeout
        self.max_tokens = max_tokens

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key and self.api_key != "not-needed":
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _endpoint(self) -> str:
        if self.base_url.endswith("/chat/completions"):
            return self.base_url
        return f"{self.base_url}/chat/completions"

    def _models_url(self) -> str:
        return f"{self.base_url}/models"

    def list_models(self) -> list[str]:
        try:
            response = httpx.get(
                self._models_url(), headers=self._headers(), timeout=min(self.timeout, 15.0)
            )
        except httpx.HTTPError as exc:
            raise BackendError(
                f"无法连接推理服务 {self.base_url}：{exc}。请确认 Ollama / llama.cpp / vLLM 已启动，"
                "且 base_url 指向 OpenAI 兼容端点（Ollama 默认 http://localhost:11434/v1）。"
            ) from exc
        if response.status_code >= 400:
            raise BackendError(
                f"推理服务返回 HTTP {response.status_code}：{response.text[:300]}。"
                "请检查 base_url 是否为 /v1 前缀、API Key 是否正确。"
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise BackendError("推理服务的 /models 返回的不是 JSON，请检查 base_url。") from exc
        data = payload.get("data", []) if isinstance(payload, dict) else []
        return [str(item.get("id")) for item in data if isinstance(item, dict) and item.get("id")]

    def complete(self, messages: list[dict[str, str]], **kwargs) -> str:
        body: dict = {
            "model": kwargs.get("model") or self.model,
            "messages": messages,
            "temperature": self.temperature,
            "stream": False,
        }
        if self.max_tokens:
            body["max_tokens"] = self.max_tokens
        try:
            response = httpx.post(
                self._endpoint(),
                headers=self._headers(),
                json=body,
                timeout=self.timeout,
            )
        except httpx.TimeoutException as exc:
            raise BackendError(
                f"推理服务在 {self.timeout:.0f} 秒内没有响应。模型可能仍在加载，"
                "或本地显存不足；可换更小的模型或调大超时。"
            ) from exc
        except httpx.HTTPError as exc:
            raise BackendError(
                f"无法连接推理服务 {self.base_url}：{exc}。请确认服务已启动且端口正确。"
            ) from exc
        if response.status_code >= 400:
            detail = response.text[:500]
            hint = ""
            if response.status_code == 401:
                hint = " API Key 无效或缺失。"
            elif response.status_code == 404:
                hint = " 模型名可能不存在，或 base_url 少了 /v1。"
            elif response.status_code == 400:
                hint = " 请求格式被拒绝，请检查模型是否支持 chat 接口。"
            raise BackendError(f"推理服务返回 HTTP {response.status_code}：{detail}{hint}")
        try:
            payload = response.json()
            content = payload["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise BackendError(
                f"推理服务返回了无法识别的响应：{response.text[:300]}"
            ) from exc
        if not isinstance(content, str) or not content.strip():
            raise BackendError("推理服务返回了空译文。请检查模型是否正常加载。")
        return content.strip()
