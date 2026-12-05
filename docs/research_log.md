# Research log

Chronological record of work, decisions and findings. Newest entries last.

## 2026-12-04 — Project setup and infrastructure (Claude, research engineering)

**Sources read.** Kapulkin & Kershaw arXiv:2611.03739v1 (main text, App. A/B); upstream repo
`nkershaw01/Co-occurrence-reasoning-topology@b8d6983`; `leanprover/lean-eval@800441a` (README,
manifests, generated workspaces, `EvalTools/RunEval.lean`); `lean-eval-submissions@2b29d4e`
(accepted results); `lake comparator --help` (Lean v4.37.0-rc1). Details: `docs/findings.md`.

**Finding 1 — upstream code is the PH kernel only.** No preprocessing or null-model code is
published. Decision: call the Julia kernel unmodified (batch driver), and reconstruct the rest.

**Finding 2 — PH kernel validated exactly.** Wrote an independent naive implementation from the
paper's definition; 0 diagram mismatches vs upstream on 900 random filtrations.

**Finding 3 — preprocessing reconstructed approximately.** Used the 1,340 published Exp-3 traces
(text + exact raw T) as a calibration set; searched ~4k tokeniser/splitter configurations. No exact
match exists in our search space; best config reproduces raw T within 2.4% (median), T̄ with
r = 0.978, and the paper's ECI correlation (ρ = −0.41 vs −0.44). Decision: adopt it as
`RECONSTRUCTED_CONFIG`, label all results as using a reconstruction, and ask the authors for the
script. *Note: the calibration searched only over preprocessing choices, using published numbers
unrelated to our hypothesis; no Lean outcomes exist yet, so this cannot bias the H1 test.*

**Finding 4 — null model.** "Pool permutation" reading fits published null means better than
sampling with replacement (+1.1% vs +5.1% bias). Adopted as default.

**Finding 5 — benchmark is very hard for single-shot open models.** Lean-eval is proof (and some
definition) synthesis against fixed formal statements. Of 321 problems, 277 have accepted
solutions, almost all from agentic frontier systems; open-weight declared models solved only
trivial or a few easier problems. Capability is the main scientific risk → proposed Phase B0.

**Finding 6 — official verification needs Linux.** `lake comparator` requires bubblewrap.
On macOS we implemented a clearly-labelled dev mode (`--inadvisably-no-sandbox` inside
`sandbox-exec`: no network, writes confined to the attempt directory, code-execution constructs
refused). Dev-mode outcomes are excluded from confirmatory analyses by design.

**Environment changes made on this Mac** (all removable): Julia 1.13.4 in `.tools/`; elan +
Lean v4.37.0-rc1 in `~/.elan` (no PATH modification); Lean dependencies (~35 GB) in
`data/lean/base_latest`; uv venv in `.venv`; temporary `nltk`/`pysbd` in the venv for the
preprocessing search only (not project dependencies; removed by `uv sync`).

**Decisions pending the researcher** — see `docs/STATUS.md` §Questions.

**Smoke tests (same day).** Fixture run and a real-inference run (Qwen3-0.6B-4bit, MLX, local) both
completed end to end; results in `docs/STATUS.md`. Evaluator fixtures: 12/12 pass after one
correction. A "changed statement" fixture that I expected to be rejected was accepted because the
restated lemma is definitionally equal to the original, and the trusted Solution.lean re-states the
original theorem. The comparator was right and the fixture was wrong. Bug caught by tests: the
comparator's top-level verdict for success is "accepted", not "success"; fixed.

**Prompt template v1** now takes the permitted-axiom list from each problem's config.json (all 319
formalization problems currently permit propext / Quot.sound / Classical.choice). The smoke runs
used the earlier wording; each record stores the prompt's sha256.

**Free models and token cap (same day).** ACCRE is down (Vanderbilt cyberattack), so we looked
for free open-weight models with full reasoning. Checked against the authors' own Exp-3 records:
Nemotron 3 Ultra and Gemma 4 return complete raw reasoning (`reasoning.text`; characters per
billed reasoning token similar to Qwen), but shorter than Qwen3.6-27B (median 13.5k and 6.8k vs
27.5k reasoning tokens). Plan: run B0 with Nemotron 3 Ultra on OpenRouter's free
tier (`configs/pilot_b0_nemotron_free.yaml`) — proposed, awaiting the researcher's API key and
go-ahead; final model choice after Dr. Kapulkin replies.
Correction: the authors' cap was 60,000 tokens for 1,380/1,440 traces (not ~37k as first noted).
At my original 32,768 cap, 12/30 Qwen3.6-27B and 7/30 Nemotron traces would have been cut off,
turning "ran out of room" into "failed". Cap raised to 60,000 everywhere (researcher approved).
Engineering: `cits generate --limit N`; the generate stage now stops cleanly at a provider's
rate limit (no failed rows) and resumes on re-run; API keys are read from the git-ignored `.env`.

## 2026-12-05 — B0 capability check, Nemotron 3 Ultra (free tier), partial: 51/56 attempts

Run `b0_capability_nemotron3ultra_free` (config `configs/pilot_b0_nemotron_free.yaml`; 14 problems ×
4 attempts, T = 1.0, top_p = 0.95, 60k cap, single-shot, no compiler feedback). Generation stopped
cleanly at OpenRouter's free daily limit after 51 attempts (provider Nvidia for all 51; $0;
1.37 M completion tokens). Not yet run: `pi1_circle_mulEquiv_int` a003 and all four
`mem_convexHull_finset_extremePoints_of_mem_compact_convex` attempts.
Verification: **dev mode (macOS, unsandboxed comparator in `sandbox-exec`) — not official.**

| | attempts | accepted | rejected (comparator) | no Lean (hit 60k cap) |
|---|---|---|---|---|
| trivial controls (`two_plus_two`, `list_append_singleton_length`) | 8 | 7 | 1 | 0 |
| non-trivial problems (11 so far) | 43 | **0** | 32 | 11 |

* All 32 non-trivial rejections fail at `build_solution`, so the submission does not compile. Every
  failure summary is a Lean error in the submitted proof; none comes from the infrastructure.
  28/32 contain at least one "unknown constant/identifier", missing field or bad import (e.g.
  `Mathlib.Combinatorics.Ramsey`, `Mathlib.LinearAlgebra.Matrix.Determinant`, neither of which
  exists at the pinned Mathlib 31ce06ea). The other 4 have only proof errors (unsolved goals,
  tactic failures).
* Truncation at 60k: `sturm_separation` 4/4, `cubic_decay_asymptotic` 3/4,
  `dirichlet_eigenvalues_eq_nat_sq` 2/4, `mulCayley…` 1/4, `oppenheim_inequality` 1/4. Two
  truncated traces are flagged degenerate (repetition).
* Consequence for H1: within-group comparisons need groups with both solved and unsolved
  attempts. So far there is exactly one (`list_append_singleton_length`, 3/4, a trivial control).
  **Single-shot Nemotron 3 Ultra cannot support the H1 test on lean-eval.** This is the
  "B0 ≈ 0% on non-trivial problems" case (STATUS.md, question 3), and it needs the researcher's
  decision. The primary benchmark is unchanged.
* Topology was not computed for this run. With one eligible group it could not test H1.
