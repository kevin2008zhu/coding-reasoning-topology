# Experimental protocol

## Phase A — smoke test (software) — DONE with fixtures

`configs/smoke_test.yaml`: 3 problems × 3 attempts using **hand-written fixture responses**
(`tests/fixtures/smoke_responses.json`, tagged `is_fixture`), exercising every parser path,
verifier outcomes (accept / sorry / changed statement / non-compiling / missing code / truncated)
and all topology variants. Real model inference is **not yet tested** (needs an API key or GPU).

## Phase B — capability check + feasibility pilot (proposed; needs approval)

**B0. Capability check (cheap, first).** One model, the 12 most-solved non-trivial problems plus
2 trivial controls, 4 attempts each (≈56 attempts). Goal: is the single-shot success rate on
non-trivial problems > 0? If it is ~0, stop and decide (below) before spending more.

**B1. Pilot.** 1–2 models × 15–20 problems × 8 attempts, consistent sampling. Measure success
rates, number of mixed (eligible) groups, trace lengths, truncation, cost, verification time,
undefined-score frequency. Then fix sample size and pre-register the analysis.

Proposed pilot problem pool (ordered by number of distinct accepted solvers on the leaderboard,
a proxy for tractability; all `formalization-evaluation`, short statements):

| problem_id | solvers | notes |
|---|---|---|
| `two_plus_two`, `list_append_singleton_length` | 31, 17 | trivial controls (infrastructure only; exclude from H1 tests) |
| `bvp_comparison` | 24 | ODE comparison |
| `finite_graph_ramsey_theorem` | 23 | solved by DeepSeek V4 Flash (scaffolded) |
| `substInv_X_sub_X_sq_eq_catalan` | 23 | power series / Catalan |
| `cubic_decay_asymptotic` | 22 | ODE asymptotics |
| `mulCayley_connected_iff_closure_eq_top` | 21 | Cayley graphs |
| `sturm_separation` | 20 | ODE |
| `posSemidef_map_exp` | 20 | linear algebra |
| `brauer_character_in_cyclotomic` | 19 | representation theory |
| `dirichlet_eigenvalues_eq_nat_sq` | 19 | ODE eigenvalues |
| `oppenheim_inequality` | 17 | linear algebra |
| `pi1_circle_mulEquiv_int` | 17 | topology |
| `mem_convexHull_finset_extremePoints_of_mem_compact_convex` | 16 | convexity |
| `heat_kernel_solves_heat_equation` | 15 | PDE |
| `rouche_zero_count_eq`, `banach_alaoglu_bourbaki`, `lp_maximum_principle`, `pell_solution_convergent`, `symplectic_matrix_det` | 13 each | |

Caveat: most of these are `archived`; accepted sources become public two months after acceptance,
so contamination risk is real for models released later. Record model release dates.

**If B0 shows ~0 successes** (likely for 8–32B models single-shot), options for the researcher:
1. stronger open-weight models (e.g. DeepSeek V4 Pro / Kimi K3 / Qwen3.8 class via API);
2. larger budgets / Lean-specialised provers (OProver-32B, Pythagoras-Prover-32B);
3. a **supplementary** easier Lean benchmark with fixed formal statements and the same
   comparator-style check (miniF2F, ProofNet, PutnamBench), reported separately;
4. (later, separate study) agentic attempts with compiler feedback.
The primary benchmark is not changed without the researcher's decision.

## Phase C — main experiment (after pilot)

Sample size from pilot success rates (target ≥ 30–50 eligible groups) and compute budget.
Within each (model, problem) group keep constant: prompt template (`lean_eval_single_shot_v1`),
checkpoint/provider, sampling parameters (model's documented recommendation), max tokens,
no tools, Lean environment, comparator. Vary only the seed (base_seed + k). Preserve all attempts.

## Controls / exclusions (decided before seeing outcomes)

- Trivial controls excluded from H1 tests.
- Attempts with `solved = None` (infra errors, timeouts, generation infra failures) excluded from
  the primary test and reported; sensitivity analysis treats timeouts as unsolved.
- Truncated generations (no final answer) are unsolved attempts and are included; sensitivity
  analysis excludes them.
- Fixture records can never enter analyses (`analysis_frame` raises).
