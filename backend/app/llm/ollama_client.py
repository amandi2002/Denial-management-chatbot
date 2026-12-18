"""Thin wrapper over the local Ollama service. Only loopback hosts are allowed
unless ALLOW_EXTERNAL_LLM=true (which this project never sets by default)."""
from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.config import Settings, assert_local_llm, get_app_config, get_settings

# One generation at a time: a CPU-only Ollama instance serves requests serially, so a second
# concurrent call only doubles everyone's latency. Callers queue here instead.
_GENERATION_SLOT = threading.BoundedSemaphore(1)


class OllamaUnavailable(RuntimeError):
    pass


class ModelMissing(RuntimeError):
    pass


class LLMBusy(RuntimeError):
    pass


@dataclass
class ChatResult:
    content: str
    model: str
    latency_ms: int
    prompt_tokens: int | None
    output_tokens: int | None
    tokens_per_second: float | None = None


def _names(models: Any) -> list[str]:
    items = getattr(models, "models", None)
    if items is None and isinstance(models, dict):
        items = models.get("models", [])
    out = []
    for m in items or []:
        name = getattr(m, "model", None) or (m.get("model") if isinstance(m, dict) else None) or (m.get("name") if isinstance(m, dict) else None)
        if name:
            out.append(name)
    return out


def _match(name: str, installed: list[str]) -> bool:
    if name in installed:
        return True
    return ":" not in name and f"{name}:latest" in installed


class OllamaService:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()
        assert_local_llm(self.settings)
        import ollama

        self._client = ollama.Client(host=self.settings.ollama_base_url, timeout=self.settings.ollama_timeout_seconds)

    # ---- discovery ----
    def installed_models(self) -> list[str]:
        try:
            return _names(self._client.list())
        except Exception as exc:
            raise OllamaUnavailable(f"Ollama not reachable at {self.settings.ollama_base_url}: {type(exc).__name__}") from exc

    def version(self) -> str | None:
        import httpx

        try:
            r = httpx.get(self.settings.ollama_base_url.rstrip("/") + "/api/version", timeout=5)
            return r.json().get("version")
        except Exception:
            return None

    def has_model(self, name: str) -> bool:
        return _match(name, self.installed_models())

    def require(self, name: str) -> None:
        installed = self.installed_models()
        if not _match(name, installed):
            raise ModelMissing(f"Model '{name}' is not installed in Ollama. Run: ollama pull {name}")

    # ---- generation ----
    def chat_json(self, system: str, user: str, schema: dict[str, Any], model: str | None = None, *,
                  on_token: Callable[[int], None] | None = None, on_wait: Callable[[], None] | None = None) -> ChatResult:
        """One schema-constrained generation. `on_token` receives a running token count only."""
        count = {"n": 0}

        def piece(_: str) -> None:
            count["n"] += 1
            if on_token and count["n"] % 8 == 0:
                on_token(count["n"])

        return self._generate([{"role": "system", "content": system}, {"role": "user", "content": user}], schema, model,
                              on_piece=piece, on_wait=on_wait)

    def chat_text(self, messages: list[dict[str, str]], model: str | None = None, *,
                  on_delta: Callable[[str], None] | None = None, on_wait: Callable[[], None] | None = None) -> ChatResult:
        """Free-text generation, streamed. `on_delta` receives each text piece as it arrives."""
        return self._generate(messages, None, model, on_piece=on_delta, on_wait=on_wait)

    def _generate(self, messages: list[dict[str, str]], schema: dict[str, Any] | None, model: str | None, *,
                  on_piece: Callable[[str], None] | None, on_wait: Callable[[], None] | None) -> ChatResult:
        """Streams from Ollama so the timeout covers the whole generation, not just the first byte."""
        model = model or self.settings.ollama_chat_model
        self.require(model)
        cfg = get_app_config().get("llm", {})
        if not _GENERATION_SLOT.acquire(blocking=False):
            if on_wait:
                on_wait()
            if not _GENERATION_SLOT.acquire(timeout=float(cfg.get("queue_wait_seconds", 240))):
                raise LLMBusy("The local model is busy with another analysis; try again shortly.")
        try:
            t0 = time.perf_counter()
            deadline = t0 + float(self.settings.ollama_timeout_seconds)
            options = {
                "temperature": self.settings.ollama_temperature,
                "num_ctx": self.settings.ollama_num_ctx,
                "num_predict": self.settings.ollama_num_predict,
            }
            if cfg.get("seed") is not None:
                options["seed"] = int(cfg["seed"])  # repeatable output for identical prompts
            kwargs: dict[str, Any] = {"format": schema} if schema is not None else {}
            stream = self._client.chat(
                model=model,
                messages=messages,
                think=bool(cfg.get("think", False)),  # chain-of-thought is never requested or stored
                stream=True,
                keep_alive=self.settings.ollama_keep_alive,  # keep weights in memory between questions
                options=options,
                **kwargs,
            )
            parts: list[str] = []
            last: Any = None
            for chunk in stream:
                last = chunk
                msg = getattr(chunk, "message", None) or (chunk.get("message", {}) if isinstance(chunk, dict) else {})
                piece = getattr(msg, "content", None) or (msg.get("content") if isinstance(msg, dict) else "") or ""
                if piece:
                    parts.append(piece)
                    if on_piece:
                        on_piece(piece)
                if time.perf_counter() > deadline:
                    close = getattr(stream, "close", None)
                    if close:
                        close()
                    raise TimeoutError(f"generation exceeded {self.settings.ollama_timeout_seconds:.0f}s")
            latency = int((time.perf_counter() - t0) * 1000)

            def stat(name: str) -> Any:
                return getattr(last, name, None) if last is not None and not isinstance(last, dict) else (last or {}).get(name)

            out_tokens, eval_ns = stat("eval_count"), stat("eval_duration")
            tps = round(out_tokens / (eval_ns / 1e9), 2) if out_tokens and eval_ns else None
            return ChatResult(content="".join(parts), model=model, latency_ms=latency, prompt_tokens=stat("prompt_eval_count"),
                              output_tokens=out_tokens, tokens_per_second=tps)
        finally:
            _GENERATION_SLOT.release()

    # ---- embeddings ----
    def embed(self, texts: list[str], model: str | None = None) -> list[list[float]]:
        model = model or self.settings.ollama_embed_model
        self.require(model)
        resp = self._client.embed(model=model, input=texts)
        vecs = getattr(resp, "embeddings", None) or resp.get("embeddings")
        return [list(map(float, v)) for v in vecs]


class Embedder:
    """Interface used by ingestion and retrieval."""

    name: str = "none"

    def available(self) -> bool:
        return False

    def embed(self, texts: list[str]) -> list[list[float]]:
        raise NotImplementedError


class OllamaEmbedder(Embedder):
    def __init__(self, service: OllamaService | None = None):
        self.service = service or OllamaService()
        self.name = self.service.settings.ollama_embed_model

    def available(self) -> bool:
        try:
            return self.service.has_model(self.name)
        except OllamaUnavailable:
            return False

    def embed(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), 16):
            out.extend(self.service.embed(texts[i : i + 16], self.name))
        return out
