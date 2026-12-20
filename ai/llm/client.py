"""
JARVIS — Local LLM Backend Manager (Ollama — 100% Free & Offline)
═════════════════════════════════════════════════════════════════

Unified interface for local LLM inference via Ollama.
Automatically detects locally installed models if the configured model
isn't pulled yet, and fails gracefully with clear actionable feedback
if the Ollama service is offline.

No paid APIs or mandatory cloud services are used.
"""

from __future__ import annotations

import time
from typing import Iterator, Optional

from config.settings import settings
from core.logger import get_logger

log = get_logger(__name__)


def _extract_model_names(models_response) -> list[str]:
    """Handle both ollama>=0.4 object responses and legacy dict responses."""
    raw = getattr(models_response, "models", None)
    if raw is None and isinstance(models_response, dict):
        raw = models_response.get("models", [])
    names: list[str] = []
    for item in raw or []:
        name = getattr(item, "model", None) or getattr(item, "name", None)
        if name is None and isinstance(item, dict):
            name = item.get("model") or item.get("name")
        if name:
            names.append(str(name))
    return names


class OllamaClient:
    """Wrapper around the official Ollama Python client."""

    def __init__(
        self,
        model: str = "llama3.2:3b",
        base_url: str = "http://localhost:11434",
        timeout: int = 120,
    ) -> None:
        self.model = model
        self.base_url = base_url
        self.timeout = timeout
        self._client = None

    def _get_client(self):
        if self._client is None:
            try:
                import ollama  # type: ignore
                self._client = ollama.Client(host=self.base_url, timeout=self.timeout)
            except ImportError as exc:
                raise RuntimeError("ollama package not installed. Run: pip install ollama") from exc
        return self._client

    def list_models(self) -> list[str]:
        """Return names of models currently pulled in the local Ollama instance."""
        try:
            client = self._get_client()
            return _extract_model_names(client.list())
        except Exception as exc:
            log.debug(f"Could not list Ollama models: {exc}")
            return []

    def resolve_model(self, preferred: Optional[str] = None) -> str:
        """
        Return the preferred model if available, else fall back to another
        locally installed model (preferring smaller/faster quantized models).
        """
        target = preferred or self.model
        available = self.list_models()
        if not available:
            return target
        if target in available:
            return target
        base = target.split(":")[0]
        for m in available:
            if m.startswith(base + ":"):
                return m
        # Fallback priority suited for CPU/16GB RAM laptops
        for candidate in ("llama3.2:3b", "qwen3:4b", "qwen2.5:7b", "llama3.2:latest"):
            if candidate in available:
                log.info(f"Ollama model '{target}' not found — using '{candidate}'")
                return candidate
        return available[0]

    def chat(
        self,
        prompt: str,
        system: Optional[str] = None,
        history: Optional[list[dict]] = None,
        temperature: float = 0.7,
        max_tokens: int = 1024,
        model: Optional[str] = None,
    ) -> str:
        """Send a chat request to Ollama and return the complete text response."""
        messages = self._build_messages(prompt, system, history)
        active_model = self.resolve_model(model)
        log.debug(f"LLM chat → model={active_model}, prompt_len={len(prompt)}")

        t0 = time.monotonic()
        client = self._get_client()
        response = client.chat(
            model=active_model,
            messages=messages,
            options={
                "temperature": temperature,
                "num_predict": max_tokens,
            },
        )
        msg = getattr(response, "message", None)
        if msg is not None:
            text = getattr(msg, "content", "")
        else:
            text = response["message"]["content"]
        elapsed = time.monotonic() - t0
        log.debug(f"LLM response in {elapsed:.2f}s ({len(text)} chars)")
        return (text or "").strip()

    def stream(
        self,
        prompt: str,
        system: Optional[str] = None,
        history: Optional[list[dict]] = None,
        temperature: float = 0.7,
        max_tokens: int = 1024,
        model: Optional[str] = None,
    ) -> Iterator[str]:
        """Stream LLM response token by token."""
        messages = self._build_messages(prompt, system, history)
        active_model = self.resolve_model(model)
        log.debug(f"LLM stream → model={active_model}")

        client = self._get_client()
        stream = client.chat(
            model=active_model,
            messages=messages,
            stream=True,
            options={
                "temperature": temperature,
                "num_predict": max_tokens,
            },
        )
        for chunk in stream:
            msg = getattr(chunk, "message", None)
            content = (
                getattr(msg, "content", "")
                if msg is not None
                else chunk.get("message", {}).get("content", "")
            )
            if content:
                yield content

    def is_available(self) -> bool:
        """Return True if Ollama server is reachable and has at least one model."""
        models = self.list_models()
        return len(models) > 0

    def switch_model(self, model_name: str) -> None:
        """Switch the active local Ollama model at runtime."""
        log.info(f"LLM: switching model {self.model} → {model_name}")
        self.model = model_name

    @staticmethod
    def _build_messages(
        prompt: str,
        system: Optional[str],
        history: Optional[list[dict]],
    ) -> list[dict]:
        messages: list[dict] = []
        if system:
            messages.append({"role": "system", "content": system})
        if history:
            messages.extend(history)
        messages.append({"role": "user", "content": prompt})
        return messages


class LLMManager:
    """High-level local-only LLM manager backed by Ollama."""

    def __init__(self) -> None:
        self._ollama = OllamaClient(
            model=settings.ollama_model,
            base_url=settings.ollama_base_url,
            timeout=settings.ollama_timeout,
        )
        self._backend = settings.llm_backend

    def chat(
        self,
        prompt: str,
        system: Optional[str] = None,
        history: Optional[list[dict]] = None,
        temperature: float = 0.7,
        max_tokens: int = 1024,
        model: Optional[str] = None,
    ) -> str:
        """Execute a local LLM chat request with graceful offline error handling."""
        try:
            return self._ollama.chat(
                prompt,
                system=system,
                history=history,
                temperature=temperature,
                max_tokens=max_tokens,
                model=model,
            )
        except Exception as exc:
            log.error(f"Local Ollama chat failed: {exc}")
            return (
                "I cannot reach my local Ollama language model right now. "
                "Please ensure Ollama is running (`ollama serve`) and a model "
                f"such as '{self._ollama.model}' is available."
            )

    def stream(
        self,
        prompt: str,
        system: Optional[str] = None,
        history: Optional[list[dict]] = None,
        temperature: float = 0.7,
        max_tokens: int = 1024,
        model: Optional[str] = None,
    ) -> Iterator[str]:
        """Stream tokens from local Ollama."""
        try:
            yield from self._ollama.stream(
                prompt,
                system=system,
                history=history,
                temperature=temperature,
                max_tokens=max_tokens,
                model=model,
            )
        except Exception as exc:
            log.error(f"Local Ollama stream failed: {exc}")
            yield (
                "I cannot reach my local Ollama language model right now. "
                "Please start Ollama and try again."
            )

    def list_models(self) -> list[str]:
        return self._ollama.list_models()

    def switch_model(self, model_name: str) -> None:
        self._ollama.switch_model(model_name)

    def is_available(self) -> bool:
        return self._ollama.is_available()

    @property
    def current_model(self) -> str:
        return self._ollama.model


# ── Global Singleton ──────────────────────────────────────────────────────────
llm = LLMManager()
