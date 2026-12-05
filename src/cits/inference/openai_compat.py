"""OpenAI-compatible chat-completions backend.

Covers: a vLLM server (``vllm serve <model> --reasoning-parser ...``), OpenRouter, other hosted
providers with an OpenAI-compatible API, and local servers (``mlx_lm.server``, llama.cpp).
Reasoning is read from ``message.reasoning`` (OpenRouter) or ``message.reasoning_content``
(vLLM, DeepSeek); otherwise it is parsed from ``<think>`` tags in ``content`` downstream.

The API key is read from the environment variable named in the config (never stored).
Hosted endpoints may silently route to different providers/quantisations and may ignore
``seed``; the provider reported in the response is stored in ``backend_metadata``.
"""

from __future__ import annotations

import os
import time
from typing import Any

import httpx

from .base import GenerationRequest, GenerationResult

_CONTEXT_ERR = ("context length", "context_length", "maximum context", "too many tokens", "max_tokens")


class GenerationStopped(RuntimeError):
    """A condition that would fail every remaining request, so the generate stage should stop
    without recording failed attempts. Re-running the stage later resumes where it stopped."""


class AuthError(GenerationStopped):
    """The API key is missing, or the provider refused it (HTTP 401/402/403)."""


class RateLimited(GenerationStopped):
    """The provider kept answering HTTP 429 after all retries (e.g. a free-tier daily request cap).

    Raised instead of returning an error result, so the runner can stop without recording a failed
    attempt; re-running the stage later resumes where it stopped.
    """


class OpenAICompatBackend:
    name = "openai_compat"

    def __init__(self, base_url: str, api_key_env: str | None = None, timeout_s: float = 3600.0,
                 max_retries: int = 3, extra_body: dict[str, Any] | None = None,
                 headers: dict[str, str] | None = None, seed_honoured: bool | None = None):
        self.base_url = base_url.rstrip("/")
        self.api_key_env = api_key_env
        self.timeout_s = timeout_s
        self.max_retries = max_retries
        self.extra_body = extra_body or {}
        self.headers = headers or {}
        self.seed_honoured = seed_honoured

    def describe(self) -> dict[str, Any]:
        return {"backend": self.name, "base_url": self.base_url, "extra_body": self.extra_body,
                "timeout_s": self.timeout_s, "max_retries": self.max_retries}

    def _body(self, req: GenerationRequest) -> dict[str, Any]:
        sp = req.sampling
        body: dict[str, Any] = {
            "model": req.model,
            "messages": req.messages,
            "temperature": sp.temperature,
            "top_p": sp.top_p,
            "max_tokens": sp.max_new_tokens,
        }
        if req.seed is not None:
            body["seed"] = req.seed
        for k in ("top_k", "min_p", "presence_penalty", "repetition_penalty"):
            v = getattr(sp, k)
            if v is not None:
                body[k] = v
        body.update(self.extra_body)
        body.update(sp.extra)
        return body

    def generate(self, req: GenerationRequest) -> GenerationResult:
        headers = {"Content-Type": "application/json", **self.headers}
        if self.api_key_env:
            key = os.environ.get(self.api_key_env)
            if not key:
                raise AuthError(f"no API key: set {self.api_key_env} in the environment or in .env")
            headers["Authorization"] = f"Bearer {key}"
        body = self._body(req)
        last_err = None
        rate_limited = False
        t0 = time.perf_counter()
        for attempt in range(self.max_retries + 1):
            try:
                with httpx.Client(timeout=self.timeout_s) as client:
                    r = client.post(f"{self.base_url}/chat/completions", json=body, headers=headers)
                if r.status_code >= 500 or r.status_code == 429:
                    rate_limited = r.status_code == 429
                    last_err = f"HTTP {r.status_code}: {r.text[:500]}"
                    time.sleep(min(60, 2 ** attempt * 5))
                    continue
                if r.status_code in (401, 402, 403):
                    raise AuthError(f"HTTP {r.status_code}: {r.text[:500]}")
                if r.status_code >= 400:
                    txt = r.text[:2000]
                    status = "error_context_length" if any(s in txt.lower() for s in _CONTEXT_ERR) else "error_other"
                    return GenerationResult(req.request_id, status, None, None, None, {"http_status": r.status_code, "body": txt},
                                            latency_seconds=time.perf_counter() - t0, backend=self.name, error=txt)
                data = r.json()
                return self._parse(req, data, time.perf_counter() - t0)
            except (httpx.TransportError, httpx.TimeoutException) as e:
                rate_limited = False
                last_err = f"{type(e).__name__}: {e}"
                time.sleep(min(60, 2 ** attempt * 5))
        if rate_limited:
            raise RateLimited(last_err)
        return GenerationResult(req.request_id, "error_infra", None, None, None, None,
                                latency_seconds=time.perf_counter() - t0, backend=self.name, error=last_err)

    def _parse(self, req: GenerationRequest, data: dict, latency: float) -> GenerationResult:
        if "error" in data and not data.get("choices"):
            return GenerationResult(req.request_id, "error_other", None, None, None, data, latency_seconds=latency,
                                    backend=self.name, error=str(data["error"])[:2000])
        choice = (data.get("choices") or [{}])[0]
        msg = choice.get("message") or {}
        reasoning = msg.get("reasoning")
        if reasoning is None:
            reasoning = msg.get("reasoning_content")
        finish = choice.get("finish_reason") or choice.get("native_finish_reason")
        status = "truncated" if finish == "length" else "ok"
        meta = {k: data.get(k) for k in ("id", "model", "provider", "system_fingerprint", "created") if k in data}
        return GenerationResult(req.request_id, status, msg.get("content"), reasoning, finish, data,
                                usage=data.get("usage") or {}, latency_seconds=latency, backend=self.name,
                                backend_metadata=meta, seed_honoured=self.seed_honoured)
