# Status report (milestone 1: 2026-12-04; B0 added 2026-12-05)

## Summary

The experimental system is built and tested on this Mac: topology metric (validated against the
paper's published data), Lean comparator verification (validated on known accepted/rejected
submissions), reasoning extraction (validated on real model output), resumable configuration-driven
runner, and statistical analysis. The B0 capability check has now run with a capable open-weight
model (Nemotron 3 Ultra, free tier): **0 of 43 attempts on non-trivial problems were accepted**, so
the hypothesis (H1) cannot be tested on lean-eval with single-shot generation. **No H1 result
exists.** Official (sandboxed) Lean verification still needs a Linux host.

Three findings matter most for planning:

1. **The topology metric can only be reproduced approximately** from public material: the paper's
   text preprocessing and null-model code are unpublished. Our reconstruction reproduces the
   paper's Experiment-3 conclusion (ρ = −0.41 vs published −0.44) and per-trace T̄ (r = 0.978),
   but not the exact numbers.
2. **Lean FRO problems are very hard for single-shot open-weight models.** Almost every accepted
   leaderboard solution comes from agentic frontier systems. A cheap capability check (B0) should
   come before any larger spend.
3. **B0 confirmed it.** Nemotron 3 Ultra solved 7/8 trivial-control attempts and 0/43 non-trivial
   ones (dev-mode verification; 51 of 56 attempts run). Most failed proofs refer to Mathlib names
   or modules that do not exist, and 11 attempts hit the 60k-token cap. Next step needs your decision
   (Questions 1–2).

## What is implemented and how it was tested

| component | state | evidence |
|---|---|---|
| PH kernel (authors' Julia, unmodified) | ✅ | Fig. 1 example; 0 mismatches vs our naive implementation on 900 random filtrations |
| Preprocessing + null model + T̄ | ✅ (reconstruction) | 1,340 published traces: T̄ r = 0.978; ECI ρ −0.41 vs −0.44 (`docs/topology_validation.md`) |
| Topology variants (`group_min` / `full` / `first_100`) | ✅ | fixture + real-model smoke runs; not yet run on long B0 traces |
| lean-eval loader (pinned) | ✅ | all 14 B0 problems load |
| Comparator verification | ✅ dev mode (macOS); ⏳ official mode untested (needs Linux) | known-answer fixtures (below); 40 real B0 proofs |
| Reasoning extraction | ✅ | unit tests; real Qwen3-0.6B output via `mlx_lm.server`; 51 Nemotron 3 Ultra traces via OpenRouter (`reasoning.text`, up to 60k tokens) |
| Inference backends | ✅ OpenAI-compatible (OpenRouter, local MLX), ✅ fixture; ⚠️ vLLM and Transformers untested | B0: 51 OpenRouter requests; clean stop at the free daily limit (HTTP 429), no failed rows |
| Runner (generate/verify/topology/assemble, resumable) | ✅ | two smoke runs; B0 generate + verify |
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

### B0 capability check — `b0_capability_nemotron3ultra_free` (2026-12-05)

Nemotron 3 Ultra (550B-A55B, open weights) via OpenRouter's free tier (provider Nvidia; $0).
14 problems × 4 attempts, single-shot (no compiler feedback), temperature 1.0, top_p 0.95,
60,000-token cap. 51 of 56 attempts run; the free daily limit stopped the run before
`pi1_circle_mulEquiv_int` a003 and the four `mem_convexHull_…` attempts, and the researcher
decided not to run them (they would not change the conclusion).
**Verification is dev mode (macOS), not official.**

| | attempts | accepted | rejected (comparator) | no Lean (hit 60k cap) |
|---|---|---|---|---|
| trivial controls (`two_plus_two`, `list_append_singleton_length`) | 8 | 7 | 1 | 0 |
| non-trivial problems (11 so far) | 43 | **0** | 32 | 11 |

- All 32 non-trivial rejections fail at `build_solution`: the submission does not compile. In every
  case the failure summary is a Lean error in the submitted proof, never an infrastructure fault.
  28/32 contain at least one "unknown constant/identifier", missing field or bad import, e.g.
  `Mathlib.Combinatorics.Ramsey`, which does not exist at the pinned Mathlib (`31ce06ea`).
- Truncated at 60k: `sturm_separation` 4/4, `cubic_decay_asymptotic` 3/4,
  `dirichlet_eigenvalues_eq_nat_sq` 2/4, `mulCayley_connected_iff_closure_eq_top` 1/4,
  `oppenheim_inequality` 1/4; two truncated traces are flagged degenerate (repetition).
- Groups with both a solved and an unsolved attempt (needed for the within-group H1 test): **1**
  (`list_append_singleton_length`, a trivial control). Topology was not computed for this run.

Not yet tested: the vLLM and Transformers backends, official (Linux) verification, and topology
on long real traces.

## Reproduce

```bash
uv sync --python 3.12 --extra mlx && ./scripts/fetch_external.sh && ./scripts/setup_lean.sh
uv run pytest -q                                              # all tests (Lean fixtures ~15 min)
uv run python scripts/validate_against_upstream.py --sample 0  # paper Exp-3 comparison
uv run cits run configs/smoke_test.yaml                       # fixture pipeline run
# B0 (needs OPENROUTER_API_KEY in .env; free tier = 50 requests/day, re-run to resume)
uv run cits generate configs/pilot_b0_nemotron_free.yaml -v
uv run cits verify   configs/pilot_b0_nemotron_free.yaml -v   # dev mode on macOS, ~1 h
```

## Remaining blockers

1. **Model capability.** Single-shot open-weight models do not solve non-trivial lean-eval
   problems (B0), so H1 cannot be tested in the current design.
2. **Compute.** ACCRE is down (Vanderbilt cyberattack). Only OpenRouter's free tier (50
   requests/day) is in use; paid inference or a GPU needs approval or funding.
3. **Official verification host.** Linux with bubblewrap (ACCRE or cloud VM), ~40 GB disk.
4. **Exact preprocessing** from the authors (optional but needed for exact comparability).

## Questions requiring your decision

1. **Next step after B0: decided 2026-12-09.** Supplementary miniF2F pilot (option a), with lean-eval
   kept as the primary benchmark. Setup and launch: `docs/research_log.md` (2026-12-09) and
   `docs/experimental_protocol.md` (B1-miniF2F). Compiler-feedback retries (option b) are the
   proposed next step. Lean-specialised provers (option c) are dropped for now.
2. **Model and compute**: wait for Dr. Kapulkin's reply on compute/funding before any paid run.
3. **Truncated attempts** (hit the token cap with no answer): currently counted as unsolved.
   Keep that, or exclude them from the H1 comparison?
4. **Primary length control**: `group_min` (paper Exp-4 style; proposed) vs `full` vs `first_100`.
5. **Contact Nathan Kershaw** for the preprocessing + null-model code and seeds?
6. **Verification host**: is ACCRE access possible? Otherwise approve a small Linux VM.
7. **Coding benchmark (LiveCodeBench): which problems and which model?** The setup is built and
   tested (research log, 2026-12-09 night), and no requests have been sent. Every LiveCodeBench
   problem (newest: April 2025) predates Nemotron 3 Ultra's training data (to Sep 2025 / May
   2026), and every free reasoning model is from 2026. Options: (a) LiveCodeBench + Nemotron,
   free, accepting contamination; (b) LiveCodeBench + an older paid model (≈ $1–3 per 80
   attempts; cutoff to be confirmed); (c) fresh problems from contests after May 2026 (cleanest
   with free Nemotron; needs a test-data source and terms check).

