"""Experimental record schema and JSONL helpers.

Each pipeline stage writes its own append-only JSONL file keyed by ``attempt_id``:
  generations.jsonl        one row per attempt (prompt/response paths, parsing statuses, metadata)
  verifications.jsonl      one row per verified attempt
  topology_<variant>.jsonl one row per attempt and topology variant
The assembled analysis table (``dataset.csv``) joins them; missing measurements are null,
never filled with defaults. Later rows for the same key supersede earlier ones (re-runs).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Iterable

SCHEMA_VERSION = 1

# Columns of the assembled dataset (handoff schema + additions). Order is for readability.
DATASET_COLUMNS = [
    "experiment_id", "attempt_id", "attempt_index", "problem_id", "benchmark", "benchmark_revision",
    "problem_category", "model_id", "model_revision", "inference_backend", "is_fixture",
    "generation_seed", "temperature", "top_p", "top_k", "min_p", "max_new_tokens",
    "prompt_template", "prompt_sha256", "prompt_path", "raw_response_path", "reasoning_trace_path",
    "final_answer_path", "lean_solution_path", "code_solution_path",
    "generation_status", "finish_reason", "reasoning_source", "reasoning_status", "answer_status",
    "lean_status", "code_status", "completion_tokens", "reasoning_tokens", "reasoning_char_count",
    "reasoning_word_count", "reasoning_sentence_count", "unique_word_count", "compression_ratio",
    "tail_dup_line_frac", "degenerate_flag",
    "verification_mode", "verification_status", "solved", "verification_exit_code",
    "verification_output_path", "precheck_flags", "n_tests", "n_tests_passed",
    "topology_variant", "preprocess_config_id", "topology_n_steps", "raw_total_persistence",
    "randomized_mean_persistence", "randomized_sd_persistence", "normalized_total_persistence",
    "normalized_mc_se", "randomization_samples", "null_mode", "topology_seed", "topology_status",
    "generation_runtime_seconds", "verification_runtime_seconds", "topology_runtime_seconds",
    "schema_version",
]


def slug(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", s).strip("_")


def attempt_id(experiment_id: str, model_id: str, problem_id: str, k: int) -> str:
    return f"{slug(experiment_id)}__{slug(model_id)}__{slug(problem_id)}__a{k:03d}"


def append_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")


def read_jsonl(path: Path, key: str = "attempt_id") -> dict[str, dict[str, Any]]:
    """Latest row per key (later rows supersede earlier ones)."""
    out: dict[str, dict[str, Any]] = {}
    if not path.exists():
        return out
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                r = json.loads(line)
                out[r[key]] = r
    return out
