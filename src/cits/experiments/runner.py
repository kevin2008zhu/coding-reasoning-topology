"""Configuration-driven, resumable experiment runner.

Stages (each independently re-runnable; each skips attempts it has already processed):
  generate  -> prompts, raw responses, parsed reasoning/answer/Lean, generations.jsonl
  verify    -> official comparator on extracted Submission.lean, verifications.jsonl
  topology  -> raw T, null samples, T̄ for each topology variant, topology_<variant>.jsonl
  assemble  -> dataset.csv (one row per attempt, primary topology variant)

Directory layout (under cfg.output_dir):
  config.yaml, run_manifest.json
  attempts/<attempt_id>/{prompt.json, raw_response.json, reasoning.txt, final_answer.txt,
                         Submission.lean, verification.log}
  generations.jsonl, verifications.jsonl, topology_<variant>.jsonl, null_samples_<variant>.jsonl
  dataset.csv
"""

from __future__ import annotations

import hashlib
import json
import logging
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pandas as pd

from ..benchmarks.lean_eval import LeanEvalBenchmark
from ..benchmarks.livecodebench import LiveCodeBenchBenchmark
from ..inference.base import GenerationRequest
from ..inference.openai_compat import GenerationStopped
from ..inference.trace_parser import parse_code_response, parse_response, repetition_metrics
from ..topology.normalization import compute_topology_batch
from ..topology.preprocessing import DEFAULT_CONFIG, PreprocessConfig, config_id, text_stats, text_to_sets
from .config import ROOT, ExperimentConfig
from .schema import (DATASET_COLUMNS, SCHEMA_VERSION, append_jsonl, attempt_id, read_jsonl)

log = logging.getLogger("cits.runner")


# ----------------------------------------------------------------------------- helpers
def _sha256(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def _git_rev(path: Path) -> str | None:
    try:
        return subprocess.run(["git", "-C", str(path), "rev-parse", "HEAD"], capture_output=True, text=True,
                              check=True).stdout.strip() or None
    except Exception:
        return None


def make_backend(cfg: ExperimentConfig):
    opts = dict(cfg.backend_options)
    if cfg.backend == "openai_compat":
        from ..inference.openai_compat import OpenAICompatBackend
        return OpenAICompatBackend(**opts)
    if cfg.backend == "transformers":
        from ..inference.transformers_backend import TransformersBackend
        return TransformersBackend(cfg.model_id, revision=cfg.model_revision, **opts)
    if cfg.backend == "fixture":
        from ..inference.fixture_backend import FixtureBackend
        p = Path(opts.pop("path"))
        return FixtureBackend(p if p.is_absolute() else ROOT / p, **opts)
    raise ValueError(f"unknown backend {cfg.backend}")


def make_benchmark(cfg: ExperimentConfig):
    """Benchmark named in the config: ``livecodebench*`` -> Python problems; anything else is a
    Lean benchmark in lean-eval's layout (lean-eval itself, or miniF2F converted to it)."""
    name = (cfg.raw.get("benchmark") or {}).get("name", "lean-eval")
    if name.startswith("livecodebench"):
        return LiveCodeBenchBenchmark(cfg.benchmark_root)
    return LeanEvalBenchmark(cfg.benchmark_root)


def make_verifier(cfg: ExperimentConfig, bench):
    vcfg = dict(cfg.verification)
    mode = vcfg.pop("mode", "auto")
    if getattr(bench, "kind", "lean") == "python":
        from ..verification.code_verifier import LiveCodeBenchVerifier
        return LiveCodeBenchVerifier(cfg.benchmark_root, mode=mode, **vcfg)
    from ..verification.lean_verifier import LeanEvalVerifier
    return LeanEvalVerifier(cfg.benchmark_root, mode=mode, **vcfg)


def render_prompt(cfg: ExperimentConfig, problem, bench=None) -> list[dict[str, str]]:
    tpl = cfg.prompt_template.read_text()
    if bench is not None and getattr(bench, "kind", "lean") == "python":
        return bench.render_prompt(problem, tpl)
    text = tpl.format(challenge_lean=problem.challenge_lean.strip(),
                      submission_template=problem.submission_template.strip(),
                      holes=", ".join(f"`{h}`" for h in problem.holes),
                      lean_toolchain=problem.metadata.get("lean_toolchain", ""),
                      permitted_axioms=", ".join(f"`{a}`" for a in problem.metadata.get("permitted_axioms", [])))
    if cfg.include_informal_solution and problem.metadata.get("informal_solution"):
        text += "\n\nInformal proof sketch provided by the benchmark:\n" + problem.metadata["informal_solution"]
    return [{"role": "user", "content": text}]


class Runner:
    def __init__(self, cfg: ExperimentConfig):
        self.cfg = cfg
        self.out = cfg.output_dir
        self.out.mkdir(parents=True, exist_ok=True)
        self.attempts_dir = self.out / "attempts"
        self.bench = make_benchmark(cfg)
        self.kind = getattr(self.bench, "kind", "lean")
        self._write_manifest()

    # ------------------------------------------------------------------ provenance
    def _write_manifest(self) -> None:
        src = self.cfg.raw.get("_path")
        if src:
            shutil.copyfile(src, self.out / "config.yaml")
        m = {
            "experiment_id": self.cfg.experiment_id,
            "schema_version": SCHEMA_VERSION,
            "created_or_resumed_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "project_git_revision": _git_rev(ROOT),
            "benchmark_revision": self.bench.revision,
            "benchmark_toolchain": self.bench.toolchain,
            "python": sys.version,
            "platform": platform.platform(),
            "prompt_template": str(self.cfg.prompt_template.relative_to(ROOT)),
            "prompt_template_sha256": _sha256(self.cfg.prompt_template.read_text()),
            "preprocess_config": DEFAULT_CONFIG.as_dict(),
            "preprocess_config_id": config_id(DEFAULT_CONFIG),
        }
        with (self.out / "run_manifest.jsonl").open("a") as f:
            f.write(json.dumps(m) + "\n")

    def attempts(self):
        for pid in self.cfg.problems:
            for k in range(self.cfg.attempts_per_problem):
                yield pid, k, attempt_id(self.cfg.experiment_id, self.cfg.model_id, pid, k)

    # ------------------------------------------------------------------ stage 1: generate
    def generate(self, force: bool = False, limit: int | None = None) -> None:
        """Generate missing attempts. ``limit`` caps the number of new requests in this call
        (e.g. one probe request, or staying under a free tier's daily cap)."""
        done = read_jsonl(self.out / "generations.jsonl")
        backend = None
        sent = 0
        for pid, k, aid in self.attempts():
            if aid in done and not force and done[aid].get("generation_status") not in ("error_infra",):
                continue
            if limit is not None and sent >= limit:
                log.info("request limit %d reached; stopping", limit)
                return
            sent += 1
            backend = backend or make_backend(self.cfg)
            problem = self.bench.load(pid)
            messages = render_prompt(self.cfg, problem, self.bench)
            seed = self.cfg.base_seed + k
            req = GenerationRequest(messages=messages, sampling=self.cfg.sampling, seed=seed,
                                    model=self.cfg.model_id, request_id=f"{pid}__a{k:03d}")
            log.info("generate %s", aid)
            try:
                res = backend.generate(req)
            except GenerationStopped as e:
                log.warning("%s at %s; stopping without recording the attempt. "
                            "Fix the cause (or wait for the rate limit) and re-run `cits generate` to resume. (%s)",
                            type(e).__name__, aid, str(e)[:300])
                return
            adir = self.attempts_dir / aid
            adir.mkdir(parents=True, exist_ok=True)
            (adir / "prompt.json").write_text(json.dumps(messages, indent=1, ensure_ascii=False))
            (adir / "raw_response.json").write_text(json.dumps(
                {"status": res.status, "content": res.content, "reasoning_field": res.reasoning_field,
                 "finish_reason": res.finish_reason, "usage": res.usage, "error": res.error,
                 "backend": res.backend, "backend_metadata": res.backend_metadata, "raw": res.raw_response},
                indent=1, ensure_ascii=False, default=str))
            row = self._parse_row(pid, k, aid, seed, res.status, res.finish_reason, res.content, res.reasoning_field,
                                  res.usage, res.backend, res.backend_metadata, res.error, problem,
                                  _sha256(json.dumps(messages, ensure_ascii=False)), res.latency_seconds,
                                  res.seed_honoured)
            append_jsonl(self.out / "generations.jsonl", [row])

    def reparse(self) -> None:
        """Re-derive parsed fields from saved raw responses (no regeneration)."""
        done = read_jsonl(self.out / "generations.jsonl")
        rows = []
        for aid, old in done.items():
            raw = json.loads((self.attempts_dir / aid / "raw_response.json").read_text())
            problem = self.bench.load(old["problem_id"])
            rows.append(self._parse_row(old["problem_id"], old["attempt_index"], aid, old["generation_seed"], raw["status"],
                                        raw["finish_reason"], raw["content"], raw["reasoning_field"], raw["usage"],
                                        raw["backend"], raw["backend_metadata"], raw["error"], problem,
                                        old["prompt_sha256"], old.get("generation_runtime_seconds"),
                                        old.get("seed_honoured")))
        append_jsonl(self.out / "generations.jsonl", rows)

    def _parse_row(self, pid, k, aid, seed, status, finish, content, reasoning_field, usage, backend, bmeta, error,
                   problem, prompt_sha, latency, seed_honoured) -> dict[str, Any]:
        adir = self.attempts_dir / aid
        generated = status not in ("error_infra", "error_other", "error_context_length")
        parsed, code_fields = None, {}
        if generated and self.kind == "python":
            parsed, code, code_status, n_code = parse_code_response(content, reasoning_field)
            solution_name, solution_text = "solution.py", code
            code_fields = {"code_status": code_status, "n_code_blocks": n_code}
        elif generated:
            parsed = parse_response(content, reasoning_field)
            solution_name, solution_text = "Submission.lean", parsed.lean_solution
        paths = {}
        if parsed is not None:
            for name, txt in (("reasoning.txt", parsed.reasoning), ("final_answer.txt", parsed.final_answer),
                              (solution_name, solution_text)):
                if txt is not None:
                    (adir / name).write_text(txt)
                    paths[name] = str((adir / name).relative_to(self.out))
        parsed_rec = parsed.as_record() if parsed else (
            {"reasoning_source": None, "reasoning_status": "not_generated", "answer_status": "not_generated"}
            | ({"code_status": "not_generated", "n_code_blocks": 0} if self.kind == "python"
               else {"lean_status": "not_generated", "n_lean_blocks": 0}))
        if parsed and self.kind == "python":   # Lean extraction fields do not apply to Python answers
            parsed_rec = {k: v for k, v in parsed_rec.items() if k not in ("lean_status", "n_lean_blocks")}
            parsed_rec.update(code_fields)
        stats = text_stats(parsed.reasoning) if parsed and parsed.reasoning else {}
        rep = repetition_metrics(parsed.reasoning if parsed else None)
        details = (usage or {}).get("completion_tokens_details") or {}
        sp = self.cfg.sampling
        return {
            "experiment_id": self.cfg.experiment_id, "attempt_id": aid, "attempt_index": k, "problem_id": pid,
            "benchmark": problem.benchmark, "benchmark_revision": problem.benchmark_revision,
            "problem_category": problem.category, "model_id": self.cfg.model_id,
            "model_revision": self.cfg.model_revision, "inference_backend": backend,
            "is_fixture": bool((bmeta or {}).get("is_fixture", False)), "backend_metadata": bmeta,
            "generation_seed": seed, "seed_honoured": seed_honoured,
            "temperature": sp.temperature, "top_p": sp.top_p, "top_k": sp.top_k, "min_p": sp.min_p,
            "max_new_tokens": sp.max_new_tokens,
            "prompt_template": str(self.cfg.prompt_template.relative_to(ROOT)), "prompt_sha256": prompt_sha,
            "prompt_path": str((adir / "prompt.json").relative_to(self.out)),
            "raw_response_path": str((adir / "raw_response.json").relative_to(self.out)),
            "reasoning_trace_path": paths.get("reasoning.txt"), "final_answer_path": paths.get("final_answer.txt"),
            **({"code_solution_path": paths.get("solution.py")} if self.kind == "python"
               else {"lean_solution_path": paths.get("Submission.lean")}),
            "generation_status": status, "generation_error": error, "finish_reason": finish,
            **parsed_rec,
            "completion_tokens": (usage or {}).get("completion_tokens"),
            "reasoning_tokens": details.get("reasoning_tokens"),
            "reasoning_char_count": stats.get("char_count"), "reasoning_word_count": stats.get("token_count_words"),
            "reasoning_sentence_count": stats.get("sentence_count"),
            "unique_word_count": stats.get("unique_content_words"),
            **rep,
            "generation_runtime_seconds": latency,
            "schema_version": SCHEMA_VERSION,
        }

    # ------------------------------------------------------------------ stage 2: verify
    def verify(self, force: bool = False) -> None:
        gens = read_jsonl(self.out / "generations.jsonl")
        done = read_jsonl(self.out / "verifications.jsonl")
        if self.cfg.verification.get("mode") == "skip":
            log.warning("verification skipped by config")
            return
        verifier = make_verifier(self.cfg, self.bench)
        for aid, g in gens.items():
            if aid in done and not force and done[aid]["verification_status"] not in ("infrastructure_error",):
                continue
            adir = self.attempts_dir / aid
            sol_path = g.get("code_solution_path") or g.get("lean_solution_path")
            if not sol_path:
                row = {"attempt_id": aid, "verification_mode": None, "verification_status": "no_solution_extracted",
                       "solved": False, "verification_exit_code": None, "verification_output_path": None,
                       "precheck_flags": [], "verification_runtime_seconds": 0.0}
                # A missing solution is a genuine failure of the attempt (not infrastructure), *unless*
                # generation itself failed for infrastructure reasons:
                if g["generation_status"] in ("error_infra",):
                    row.update(verification_status="not_verifiable_generation_infra_error", solved=None)
                append_jsonl(self.out / "verifications.jsonl", [row])
                continue
            sub = (self.out / sol_path).read_text()
            log.info("verify %s", aid)
            v = verifier.verify(g["problem_id"], sub, attempt_dir=adir)
            row = {"attempt_id": aid, **v.as_record(),
                   "verification_output_path": str((adir / "verification.log").relative_to(self.out))}
            append_jsonl(self.out / "verifications.jsonl", [row])

    # ------------------------------------------------------------------ stage 3: topology
    def topology(self, force: bool = False) -> None:
        tcfg = self.cfg.topology
        gens = read_jsonl(self.out / "generations.jsonl")
        pp = PreprocessConfig(**tcfg["preprocess"]) if tcfg.get("preprocess") else DEFAULT_CONFIG
        n_samples = int(tcfg.get("n_samples", 200))
        seed = int(tcfg.get("seed", 42))
        mode = tcfg.get("null_mode", "pool")
        first_n = int(tcfg.get("first_n", 100))
        variants = tcfg.get("variants", ["group_min", "full", f"first_{first_n}"])
        full_sets = {}
        for aid, g in gens.items():
            if g.get("reasoning_trace_path"):
                full_sets[aid] = text_to_sets((self.out / g["reasoning_trace_path"]).read_text(), pp)
        for variant in variants:
            path = self.out / f"topology_{variant}.jsonl"
            done = read_jsonl(path)
            todo, extra = {}, {}
            if variant == "full":
                todo = dict(full_sets)
            elif variant.startswith("first_"):
                n = int(variant.split("_")[1])
                for aid, s in full_sets.items():
                    if len(s) >= n:
                        todo[aid] = s[:n]
                    else:
                        extra[aid] = {"topology_status": f"ineligible_fewer_than_{n}_sentences"}
            elif variant == "group_min":
                # Kapulkin–Kershaw Experiment 4: truncate every attempt in a (model, problem) group to the
                # sentence count of the group's shortest attempt with a reasoning trace.
                by_group: dict[tuple, list[str]] = {}
                for aid, g in gens.items():
                    if aid in full_sets:
                        by_group.setdefault((g["model_id"], g["problem_id"]), []).append(aid)
                for key, aids in by_group.items():
                    m = min(len(full_sets[a]) for a in aids)
                    for a in aids:
                        todo[a] = full_sets[a][:m]
                        extra[a] = {"group_min_sentences": m, "group_size_with_trace": len(aids)}
            else:
                raise ValueError(f"unknown topology variant {variant}")
            if not force:
                # group_min depends on the whole group: recompute if the truncation length changed
                todo = {a: s for a, s in todo.items()
                        if a not in done or done[a].get("topology_n_steps") != len(s)}
            for aid, g in gens.items():
                if aid not in full_sets and aid not in done:
                    extra[aid] = {"topology_status": "no_reasoning_trace"}
            log.info("topology[%s]: %d traces x %d samples", variant, len(todo), n_samples)
            res = compute_topology_batch(todo, n_samples=n_samples, seed=seed, mode=mode) if todo else {}
            rows, nulls = [], []
            for aid in set(res) | set(extra):
                if aid in done and aid not in res and not force:
                    continue
                r = {"attempt_id": aid, "topology_variant": variant, "preprocess_config_id": config_id(pp),
                     "preprocess_config": pp.as_dict()}
                if aid in res:
                    rec = res[aid].as_record()
                    r.update({("topology_n_steps" if k == "n_steps" else k): v for k, v in rec.items()})
                    nulls.append({"attempt_id": aid, "values": res[aid].randomized_total_persistence,
                                  "h1_intervals": res[aid].h1_intervals})
                r.update(extra.get(aid, {}))
                rows.append(r)
            append_jsonl(path, rows)
            append_jsonl(self.out / f"null_samples_{variant}.jsonl", nulls)

    # ------------------------------------------------------------------ stage 4: assemble
    def assemble(self, primary_variant: str | None = None) -> pd.DataFrame:
        primary_variant = primary_variant or self.cfg.topology.get("primary_variant", "group_min")
        gens = read_jsonl(self.out / "generations.jsonl")
        vers = read_jsonl(self.out / "verifications.jsonl")
        rows = []
        variants = sorted(p.stem.removeprefix("topology_") for p in self.out.glob("topology_*.jsonl"))
        topo = {v: read_jsonl(self.out / f"topology_{v}.jsonl") for v in variants}
        for aid, g in gens.items():
            r = dict(g)
            r.update(vers.get(aid, {"verification_status": "pending", "solved": None}))
            t = topo.get(primary_variant, {}).get(aid, {"topology_status": "pending"})
            r.update({k: v for k, v in t.items() if k != "preprocess_config"})
            r["topology_variant"] = primary_variant
            for v in variants:
                if v != primary_variant:
                    r[f"normalized_total_persistence__{v}"] = topo[v].get(aid, {}).get("normalized_total_persistence")
                    r[f"raw_total_persistence__{v}"] = topo[v].get(aid, {}).get("raw_total_persistence")
            rows.append(r)
        df = pd.DataFrame(rows)
        cols = [c for c in DATASET_COLUMNS if c in df] + [c for c in df.columns if c not in DATASET_COLUMNS]
        df = df[cols]
        df.to_csv(self.out / "dataset.csv", index=False)
        return df

    def run_all(self) -> pd.DataFrame:
        self.generate()
        self.verify()
        self.topology()
        return self.assemble()
