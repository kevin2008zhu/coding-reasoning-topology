"""Replay backend for pipeline tests. Outputs are FIXTURES, not model generations.

Every result is tagged ``backend = "fixture"`` and ``backend_metadata.is_fixture = True``; the
runner propagates this into each record (``is_fixture``) and analysis code refuses to mix
fixture records with real ones.

Fixture file format (JSON): {"responses": [{"content": ..., "reasoning": ...,
"finish_reason": "stop", "label": "..."} , ...]}. Responses are assigned deterministically
by hashing (request_id) so reruns are stable.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from .base import GenerationRequest, GenerationResult


class FixtureBackend:
    name = "fixture"

    def __init__(self, path: str | Path, by_problem: bool = True):
        self.path = Path(path)
        self.data = json.loads(self.path.read_text())
        self.by_problem = by_problem

    def describe(self) -> dict[str, Any]:
        return {"backend": self.name, "fixture_file": str(self.path), "is_fixture": True}

    def _pick(self, req: GenerationRequest) -> dict:
        pool = self.data["responses"]
        # request ids look like "<problem_id>__a<k>"; optional per-problem pools
        pid = req.request_id.split("__")[0]
        per = self.data.get("by_problem", {}).get(pid)
        if self.by_problem and per:
            pool = per
        tail = req.request_id.rsplit("__a", 1)
        if len(tail) == 2 and tail[1].isdigit():
            return pool[int(tail[1]) % len(pool)]
        h = int(hashlib.sha256(req.request_id.encode()).hexdigest(), 16)
        return pool[h % len(pool)]

    def generate(self, req: GenerationRequest) -> GenerationResult:
        r = self._pick(req)
        finish = r.get("finish_reason", "stop")
        return GenerationResult(req.request_id, "truncated" if finish == "length" else "ok", r.get("content"),
                                r.get("reasoning"), finish, {"fixture": r}, usage={},
                                latency_seconds=0.0, backend=self.name,
                                backend_metadata={"is_fixture": True, "fixture_label": r.get("label")},
                                seed_honoured=None)
