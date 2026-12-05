"""Experiment configuration (YAML)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from ..inference.base import SamplingParams

ROOT = Path(__file__).resolve().parents[3]


@dataclass
class ExperimentConfig:
    experiment_id: str
    output_dir: Path
    problems: list[str]
    benchmark_root: Path
    prompt_template: Path
    model_id: str
    model_revision: str | None
    backend: str
    backend_options: dict[str, Any]
    sampling: SamplingParams
    attempts_per_problem: int
    base_seed: int
    include_informal_solution: bool = False
    verification: dict[str, Any] = field(default_factory=dict)
    topology: dict[str, Any] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def load(cls, path: str | Path) -> "ExperimentConfig":
        d = yaml.safe_load(Path(path).read_text())
        d["_path"] = str(Path(path).resolve())
        rel = lambda p: (ROOT / p) if not Path(p).is_absolute() else Path(p)  # noqa: E731
        b, m = d["benchmark"], d["model"]
        return cls(
            experiment_id=d["experiment_id"],
            output_dir=rel(d.get("output_dir", f"data/runs/{d['experiment_id']}")),
            problems=list(b["problems"]),
            benchmark_root=rel(b.get("root", "data/external/lean-eval")),
            include_informal_solution=bool(b.get("include_informal_solution", False)),
            prompt_template=rel(d["prompt_template"]),
            model_id=m["id"],
            model_revision=m.get("revision"),
            backend=m["backend"],
            backend_options=m.get("backend_options", {}) or {},
            sampling=SamplingParams(**(m.get("sampling") or {})),
            attempts_per_problem=int(d["attempts_per_problem"]),
            base_seed=int(d.get("base_seed", 0)),
            verification=d.get("verification", {}) or {},
            topology=d.get("topology", {}) or {},
            raw=d,
        )
