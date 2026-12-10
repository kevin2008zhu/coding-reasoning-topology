# Coding Is Topologically Simple

Does the co-occurrence topology of an LLM's generated reasoning trace predict whether its Lean
formalization attempt is accepted? This repository extends Kapulkin & Kershaw, *Reasoning is
topologically simple* (arXiv:2611.03739) to individual, formally verified outcomes on the Lean FRO
evaluation benchmark (<https://lean-lang.org/eval/>).

**Hypothesis.** Within the same (model, problem), solved attempts have lower normalised total
persistence T̄ than unsolved attempts. This is a statistical association study of *observable*
reasoning text, not a claim about models' internal computation.

**Status (2026-12-04):** infrastructure built and tested; no model has been run yet. Start with
[`docs/STATUS.md`](docs/STATUS.md).

## Layout

```
src/cits/
  topology/      preprocessing.py (text -> word sets), persistence.py (upstream Julia PH + naive
                 reference), normalization.py (null model, T̄), ph_batch.jl (batch driver)
  benchmarks/    lean_eval.py (pinned lean-eval loader), minif2f.py (miniF2F -> lean-eval layout),
                 livecodebench.py (coding problems + decoded tests)
  inference/     openai_compat.py (vLLM / OpenRouter / local servers), transformers_backend.py,
                 fixture_backend.py (tests only), trace_parser.py (reasoning / answer / Lean)
  verification/  lean_verifier.py (official `lake comparator`; macOS dev mode), code_verifier.py +
                 lcb_harness.py (LiveCodeBench grading in a macOS sandbox)
  experiments/   config.py, schema.py, runner.py (resumable stages)
  analysis/      statistical_tests.py, prediction.py, figures.py, report.py
third_party/Co-occurrence-reasoning-topology/   authors' Julia code (unmodified, MIT)
third_party/livecodebench/                      LiveCodeBench grader (unmodified, MIT)
configs/         smoke_test.yaml, pilot_b0_capability.yaml, models/, prompts/, pins.yaml
scripts/         fetch_external.sh, setup_lean.sh, validate_against_upstream.py, calibrate_preprocessing.py
docs/            STATUS, findings, methodology, topology_validation, experimental_protocol,
                 compute_requirements, research_log
data/, results/  generated artefacts (data/ is git-ignored)
```

## Install

```bash
uv sync --python 3.12                     # Python env
./scripts/fetch_external.sh               # pinned upstream topology repo + lean-eval -> data/external/
# Julia (runs the authors' PH code): put julia on PATH, set CITS_JULIA, or unpack into .tools/:
#   https://julialang-s3.julialang.org/bin/  (we use 1.13.4)
# Lean verifier (~35 GB of pinned dependencies; Linux + bubblewrap for OFFICIAL results):
./scripts/setup_lean.sh
```

## Use

```bash
uv run pytest -q                                          # unit tests (Lean fixture tests are slow)
uv run python scripts/validate_against_upstream.py --sample 0   # reproduce paper Exp-3 numbers
uv run cits run configs/smoke_test.yaml                   # pipeline smoke test with FIXTURES
uv run cits analyze configs/smoke_test.yaml --allow-fixtures
# real runs (after approval; needs OPENROUTER_API_KEY or a vLLM server):
uv run cits generate configs/pilot_b0_capability.yaml -v
uv run cits verify   configs/pilot_b0_capability.yaml -v  # on Linux for official outcomes
uv run cits topology configs/pilot_b0_capability.yaml -v
uv run cits assemble configs/pilot_b0_capability.yaml
uv run cits analyze  configs/pilot_b0_capability.yaml
```

Every stage is resumable and independent: re-running skips finished attempts; `cits reparse`
re-derives reasoning/answer/Lean from saved raw responses; topology can be recomputed with a
different preprocessing config without regenerating.

## Attribution

The persistent-homology computation is Nathan Kershaw's implementation
(<https://github.com/nkershaw01/Co-occurrence-reasoning-topology>, commit `b8d6983`, MIT licence),
vendored unmodified. Benchmark: Lean FRO `lean-eval` (pinned commit in `configs/pins.yaml`).
