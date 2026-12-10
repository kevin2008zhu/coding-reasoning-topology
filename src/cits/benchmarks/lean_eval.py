"""Loader for the Lean FRO evaluation benchmark (https://github.com/leanprover/lean-eval).

Problems are read from a pinned checkout (scripts/fetch_external.sh -> data/external/lean-eval):
  manifests/problems/<id>.toml   catalogue metadata (group, status, holes, informal_solution, ...)
  generated/<id>/                comparator workspace: Challenge.lean (trusted statement),
                                 Submission.lean (solver template), Solution.lean (bridge),
                                 config.json (theorem names + permitted axioms), holes.json, ...

The solver's task is to write Submission.lean (optionally Submission/**/*.lean) filling every
hole; acceptance is decided only by the official comparator (see cits.verification).
"""

from __future__ import annotations

import json
import subprocess
import tomllib
from pathlib import Path
from typing import Iterable

from .base import Problem

DEFAULT_ROOT = Path(__file__).resolve().parents[3] / "data" / "external" / "lean-eval"
FORMALIZATION_GROUP = "formalization-evaluation"


def git_revision(root: Path) -> str | None:
    try:
        return subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True,
                              text=True, check=True).stdout.strip()
    except Exception:
        return None


class LeanEvalBenchmark:
    name = "lean-eval"

    def __init__(self, root: str | Path = DEFAULT_ROOT):
        self.root = Path(root)
        if not (self.root / "manifests" / "problems").is_dir():
            raise FileNotFoundError(f"lean-eval checkout not found at {self.root}; run scripts/fetch_external.sh")
        # A converted benchmark in the same layout (e.g. miniF2F via scripts/build_minif2f.py) is not a
        # git checkout: it names itself and its source revision in benchmark.json.
        info_path = self.root / "benchmark.json"
        info = json.loads(info_path.read_text()) if info_path.exists() else {}
        self.name = info.get("name", LeanEvalBenchmark.name)
        self.revision = info.get("revision") or git_revision(self.root) or "unknown"
        self.toolchain = (self.root / "lean-toolchain").read_text().strip()

    def manifest(self, problem_id: str) -> dict:
        return tomllib.loads((self.root / "manifests" / "problems" / f"{problem_id}.toml").read_text())

    def all_manifests(self) -> list[dict]:
        return [tomllib.loads(p.read_text()) for p in sorted((self.root / "manifests" / "problems").glob("*.toml"))]

    def workspace_dir(self, problem_id: str) -> Path:
        return self.root / "generated" / problem_id

    def list_ids(self, *, group: str | None = FORMALIZATION_GROUP,
                 statuses: Iterable[str] | None = ("active", "archived"),
                 require_generated: bool = True) -> list[str]:
        out = []
        statuses = set(statuses) if statuses is not None else None
        for m in self.all_manifests():
            if group is not None and m.get("group") != group:
                continue
            if statuses is not None and m.get("status") not in statuses:
                continue
            if require_generated and not (self.workspace_dir(m["id"]) / "Challenge.lean").exists():
                continue
            out.append(m["id"])
        return out

    def load(self, problem_id: str) -> Problem:
        m = self.manifest(problem_id)
        ws = self.workspace_dir(problem_id)
        cfg = json.loads((ws / "config.json").read_text())
        holes = json.loads((ws / "holes.json").read_text())
        meta = {
            "group": m.get("group"),
            "status": m.get("status"),
            "visible": m.get("visible"),
            "tags": m.get("tags", []),
            "module": m.get("module"),
            "source": m.get("source"),
            "notes": m.get("notes"),
            "submitter": m.get("submitter"),
            "has_informal_solution": bool(m.get("informal_solution")),
            "informal_solution": m.get("informal_solution"),
            "informal_statement": m.get("informal_statement"),   # miniF2F (also in Challenge.lean docstring)
            "split": m.get("split"),                             # miniF2F valid / test
            "adaptations": m.get("adaptations", []),             # miniF2F conversion changes
            "supported_configurations": m.get("supported_configurations"),
            "status_history": m.get("status_history", []),
            "theorem_names": cfg.get("theorem_names", []),
            "permitted_axioms": cfg.get("permitted_axioms", []),
            "hole_kinds": [h.get("kind") for h in holes.get("holes", [])],
            "lean_toolchain": (ws / "lean-toolchain").read_text().strip(),
            "workspace_files": sorted(str(p.relative_to(ws)) for p in ws.rglob("*") if p.is_file()),
        }
        return Problem(
            problem_id=problem_id,
            benchmark=self.name,
            benchmark_revision=self.revision,
            category=m.get("group", ""),
            title=m.get("title", ""),
            statement_revision=m.get("statement_revision"),
            challenge_lean=(ws / "Challenge.lean").read_text(),
            submission_template=(ws / "Submission.lean").read_text(),
            holes=tuple(m.get("holes", [])),
            metadata=meta,
        )
