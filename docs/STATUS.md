# Status report — milestone 1 (2026-12-04)

## Summary

The experimental system is built and tested on this Mac: topology metric (validated against the
paper's published data), Lean comparator verification (validated on known accepted/rejected
submissions), reasoning extraction (validated on real model output), resumable configuration-driven
runner, and statistical analysis. **No scientific result exists yet** — no capable model has been
run, and official (sandboxed) Lean verification needs a Linux host.

Two findings matter most for planning:

1. **The topology metric can only be reproduced approximately** from public material: the paper's
   text preprocessing and null-model code are unpublished. Our reconstruction reproduces the
   paper's Experiment-3 conclusion (ρ = −0.41 vs published −0.44) and per-trace T̄ (r = 0.978),
   but not the exact numbers.
2. **Lean FRO problems are very hard for single-shot open-weight models.** Almost every accepted
   leaderboard solution comes from agentic frontier systems. A cheap capability check (B0) should
   come before any larger spend.

## What is implemented and how it was tested

| component | state | evidence |
|---|---|---|
| PH kernel (authors' Julia, unmodified) | ✅ | Fig. 1 example; 0 mismatches vs our naive implementation on 900 random filtrations |
| Preprocessing + null model + T̄ | ✅ (reconstruction) | 1,340 published traces: T̄ r = 0.978; ECI ρ −0.41 vs −0.44 (`docs/topology_validation.md`) |
| Topology variants (`group_min` / `full` / `first_100`) | ✅ | fixture + real-model smoke runs |
| lean-eval loader (pinned) | ✅ | all 14 B0 problems load |
| Comparator verification | ✅ dev mode (macOS); ⏳ official mode untested (needs Linux) | known-answer fixtures — see below |
| Reasoning extraction | ✅ | unit tests + real Qwen3-0.6B output via `mlx_lm.server` (reasoning field) |
| Inference backends | ✅ OpenAI-compatible (vLLM/OpenRouter/local), ✅ fixture; ⚠️ Transformers written, untested | |
| Runner (generate/verify/topology/assemble, resumable) | ✅ | two smoke runs |
| Statistics (stratified permutation, cluster bootstrap, conditional logit, grouped-CV prediction) | ✅ | synthetic-data unit tests (detect planted effect; calibrated under null) |
| Figures | ✅ | generated from smoke data, stamped "FIXTURE" |

### Lean verification — known-answer fixtures (`two_plus_two`, dev mode on macOS, ~100 s each)

| fixture | expected | got | failing comparator step |
|---|---|---|---|
| `decide` proof; helper-lemma proof | accepted | ✅ accepted | — |
| defeq restatement in Submission (`2+2 = 2+2`) | accepted* | ✅ accepted | — |
| `sorry` | rejected | ✅ rejected | `check_axioms` |
| new `axiom` | rejected | ✅ rejected | `check_axioms` |
| `native_decide` | rejected | ✅ rejected | `check_axioms` |
| weakened statement (`≤`) | rejected | ✅ rejected | `build_solution` |
| wrong namespace; non-existent lemma | rejected | ✅ rejected | `build_solution` |
| `#eval` side effect | blocked in dev mode | ✅ blocked_dev_safety | — |

\* My first version of this fixture expected rejection; the comparator accepted it, correctly:
the trusted `Solution.lean` re-states the original theorem, so a definitionally equal restatement
in `Submission.lean` is a genuine proof. Changing statements in `Submission.lean` cannot create a
false success. The fixture was corrected and a non-defeq weakened statement added.

### Smoke runs

| run | what | outcome |
|---|---|---|
| `smoke_fixture_001` (fixtures) | 3 problems × 3 hand-written responses | all 9 outcomes as designed (3 accepted; sorry → check_axioms; changed statement / hallucinated lemma → build_solution; truncated / no code → no_solution_extracted); topology, assembly, statistics, figures all run |
| `smoke_real_qwen3_0p6b_mlx` (**real inference**) | Qwen3-0.6B-4bit via `mlx_lm.server`, 3 problems × 2 attempts, 4,096-token cap | reasoning returned in a separate field and extracted for 6/6; 5/6 hit the token cap (no answer); 1 produced Lean (`by classical`) → rejected at `build_solution`; 0 solved, so 0 eligible groups and the analysis reports "insufficient", as it should |

Real inference with a capable model, the Transformers backend, and official (Linux) verification
are **not yet tested**.

## Reproduce

```bash
uv sync --python 3.12 --extra mlx && ./scripts/fetch_external.sh && ./scripts/setup_lean.sh
uv run pytest -q                                              # all tests (Lean fixtures ~15 min)
uv run python scripts/validate_against_upstream.py --sample 0  # paper Exp-3 comparison
uv run cits run configs/smoke_test.yaml                       # fixture pipeline run
```

## Remaining blockers

1. **No inference budget/credentials yet.** Needs an API key (e.g. OpenRouter) or GPU access.
2. **Official verification host.** Linux with bubblewrap (ACCRE or cloud VM), ~40 GB disk.
3. **Exact preprocessing** from the authors (optional but needed for exact comparability).

## Questions requiring your decision

1. **Approve B0 capability check** (Qwen3.6-27B via OpenRouter, 14 problems × 4 attempts,
   est. $3–5)? Alternative: Vanderbilt GPU via vLLM.
2. **Primary length control**: `group_min` (paper Exp-4 style; proposed) vs `full` vs `first_100`.
3. **Fallback if B0 ≈ 0% on non-trivial problems**: stronger/Lean-specialised models, or a
   supplementary benchmark (miniF2F/ProofNet/PutnamBench, reported separately)? The primary
   benchmark stays unchanged until you decide.
4. **Contact Nathan Kershaw** for the preprocessing + null-model code and seeds?
5. **Verification host**: is ACCRE access possible? Otherwise approve a small Linux VM.
