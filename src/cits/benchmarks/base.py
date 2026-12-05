"""Benchmark problem abstraction."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class Problem:
    problem_id: str
    benchmark: str
    benchmark_revision: str
    category: str
    title: str
    statement_revision: int | None
    # Lean text shown to the model / used by the verifier
    challenge_lean: str
    submission_template: str
    holes: tuple[str, ...]
    metadata: dict[str, Any] = field(default_factory=dict)

    def as_record(self) -> dict[str, Any]:
        d = asdict(self)
        d.pop("challenge_lean"); d.pop("submission_template")
        d["holes"] = list(self.holes)
        return d
