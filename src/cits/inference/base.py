"""Backend-independent generation interface.

Every backend returns a ``GenerationResult`` that keeps the complete raw response (as JSON)
so that parsing can be redone later without regenerating.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class SamplingParams:
    temperature: float = 0.6
    top_p: float = 0.95
    top_k: int | None = 20
    min_p: float | None = 0.0
    max_new_tokens: int = 60000   # matches the authors' Exp-3 cap (60,000 for 1,380 of 1,440 traces)
    presence_penalty: float | None = None
    repetition_penalty: float | None = None
    extra: dict[str, Any] = field(default_factory=dict)  # backend-specific passthrough

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class GenerationRequest:
    messages: list[dict[str, str]]
    sampling: SamplingParams
    seed: int | None
    model: str
    request_id: str


@dataclass
class GenerationResult:
    request_id: str
    status: str                        # ok | truncated | error_context_length | error_infra | error_other
    content: str | None                # answer channel (may include <think> for some backends)
    reasoning_field: str | None        # dedicated reasoning channel, if the backend has one
    finish_reason: str | None
    raw_response: Any                  # complete JSON-serialisable backend response
    usage: dict[str, Any] = field(default_factory=dict)
    latency_seconds: float | None = None
    backend: str = ""
    backend_metadata: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    seed_honoured: bool | None = None  # whether the backend is known to honour the seed


class Backend(Protocol):
    name: str

    def generate(self, req: GenerationRequest) -> GenerationResult: ...

    def describe(self) -> dict[str, Any]: ...
