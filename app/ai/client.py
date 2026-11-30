"""Local OpenAI-compatible LLM client with Qwen3 thinking separation and bounded timeouts."""

from __future__ import annotations

from dataclasses import dataclass, field
import re
import time
from typing import Any

import httpx

from app.config import Settings
from app.domain.exceptions import ModelOutputError, ModelUnavailableError

_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", flags=re.DOTALL | re.IGNORECASE)
_UNCLOSED_THINK_RE = re.compile(r"<think>.*$", flags=re.DOTALL | re.IGNORECASE)


@dataclass
class LLMCallResult:
    """Raw completion content and telemetry metadata from a local model call."""

    content: str
    raw_content: str
    thinking_text: str | None
    model: str
    endpoint: str
    latency_ms: float
    prompt_chars: int
    usage: dict[str, Any] = field(default_factory=dict)


def extract_qwen_content(raw_text: str) -> tuple[str, str | None]:
    """Separate any Qwen3 <think>...</think> or implicit-open ...</think> reasoning."""
    thinking_parts = re.findall(r"<think>(.*?)</think>", raw_text, flags=re.DOTALL | re.IGNORECASE)
    cleaned = _THINK_BLOCK_RE.sub("", raw_text)
    if "</think>" in cleaned.lower():
        idx = cleaned.lower().rfind("</think>")
        prefix_thought = cleaned[:idx].strip()
        if prefix_thought:
            thinking_parts.append(prefix_thought)
        cleaned = cleaned[idx + len("</think>") :]
    if "<think>" in cleaned.lower():
        unclosed_match = _UNCLOSED_THINK_RE.search(cleaned)
        if unclosed_match:
            thinking_parts.append(unclosed_match.group(0)[len("<think>"):])
        cleaned = _UNCLOSED_THINK_RE.sub("", cleaned)
    thinking = "\n".join(p.strip() for p in thinking_parts if p.strip()) or None
    return cleaned.strip(), thinking


class LocalLLMClient:
    """Synchronous client for local OpenAI-compatible endpoints (e.g. Ollama + qwen3:4b)."""

    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None) -> None:
        self._settings = settings
        self._transport = transport

    def chat_completion(
        self,
        *,
        messages: list[dict[str, str]],
        json_mode: bool = False,
        max_tokens: int = 512,
    ) -> LLMCallResult:
        """Send a bounded chat completion request to the local OpenAI-compatible server."""
        endpoint = f"{self._settings.llm_base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._settings.llm_api_key}",
            "Content-Type": "application/json",
        }
        payload: dict[str, Any] = {
            "model": self._settings.llm_model,
            "messages": messages,
            "temperature": self._settings.llm_temperature,
            "max_tokens": max_tokens,
        }
        if self._settings.llm_disable_thinking:
            payload["think"] = False
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        prompt_chars = sum(len(m.get("content", "")) for m in messages)
        started = time.perf_counter()

        try:
            with httpx.Client(
                timeout=self._settings.llm_timeout_seconds,
                transport=self._transport,
            ) as client:
                response = client.post(endpoint, headers=headers, json=payload)
                if response.status_code == 400 and "think" in payload and "think" in response.text.lower():
                    fallback_payload = dict(payload)
                    fallback_payload.pop("think", None)
                    response = client.post(endpoint, headers=headers, json=fallback_payload)
        except (httpx.TimeoutException, httpx.ConnectError, httpx.NetworkError) as exc:
            raise ModelUnavailableError(f"Local LLM endpoint unavailable or timed out: {exc}") from exc
        except httpx.HTTPError as exc:
            raise ModelUnavailableError(f"HTTP error communicating with local LLM: {exc}") from exc

        latency_ms = round((time.perf_counter() - started) * 1000.0, 2)

        if len(response.content) > self._settings.llm_max_response_bytes:
            raise ModelOutputError(
                f"Model response exceeded {self._settings.llm_max_response_bytes} bytes limit."
            )

        if response.status_code >= 500 or response.status_code == 429:
            raise ModelUnavailableError(
                f"Local LLM returned status {response.status_code}."
            )
        if response.status_code >= 400:
            raise ModelOutputError(
                f"Local LLM rejected request with status {response.status_code}: {response.text[:300]}"
            )

        try:
            body = response.json()
        except ValueError as exc:
            raise ModelOutputError("Local LLM returned non-JSON HTTP body.") from exc

        choices = body.get("choices")
        if not isinstance(choices, list) or not choices:
            raise ModelOutputError("Local LLM response missing 'choices'.")

        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        if not isinstance(message, dict) or not isinstance(message.get("content"), str):
            raise ModelOutputError("Local LLM response missing string message content.")

        raw_content = message["content"]
        cleaned, thinking = extract_qwen_content(raw_content)
        reasoning_field = message.get("reasoning") or message.get("reasoning_content")
        if isinstance(reasoning_field, str) and reasoning_field.strip():
            thinking = f"{thinking}\n{reasoning_field.strip()}".strip() if thinking else reasoning_field.strip()

        usage = body.get("usage") if isinstance(body.get("usage"), dict) else {}

        return LLMCallResult(
            content=cleaned,
            raw_content=raw_content,
            thinking_text=thinking,
            model=str(body.get("model") or self._settings.llm_model),
            endpoint=endpoint,
            latency_ms=latency_ms,
            prompt_chars=prompt_chars,
            usage=usage,
        )
