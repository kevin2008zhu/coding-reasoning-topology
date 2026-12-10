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
1.37 M completion tokens). Not run, by the researcher's decision (they would not change the
conclusion): `pi1_circle_mulEquiv_int` a003 and all four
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

## 2026-12-09 — Supplementary benchmark: miniF2F (setup and pilot launch)

**Decision (researcher).** After B0 (0/43 on non-trivial lean-eval problems), the researcher
received feedback that favoured easier benchmarks and compiler-error retries, and general-purpose
over Lean-specialised models. The researcher chose to try miniF2F first, as a **supplementary**
benchmark reported separately. lean-eval stays the primary benchmark. Retries are not
implemented yet.

**Source choice.** Two corrected Lean 4 versions were checked. Chosen:
`google-deepmind/miniF2F@f0a20e1` (Apache-2.0, maintained, the version used for AlphaProof,
known-false statements removed). Not chosen: miniF2F-v2 (`roozbeh-yz/miniF2F_v2@905eca8`). Its
`mathd_algebra_478` (v2s) is false as stated: with b = 30u and h = 13/2·u, v = (1/3)·b·h = 65u²,
not 65u. DeepMind's version states it correctly. The original miniF2F was not considered (known
misformalizations).

**Conversion** (`scripts/build_minif2f.py`, code in `cits.benchmarks.minif2f`). Each problem
becomes a lean-eval-style comparator workspace with the same Lean v4.37.0-rc1 / Mathlib 31ce06ea
pin. Build files come from lean-eval's `two_plus_two`, so the existing loader and verifier run
unchanged. Changes from the source: `answer(t)` → `(t)` (a FormalConjectures marker that
elaborates to `t`), the informal statement is kept as the Challenge docstring, 12 `*.variants.*`
restatements and `mathd_algebra_282` (uses `Real.nthRoot` from outside Mathlib) are skipped.
Kept: 243 validation and 244 test problems. Bugs found while converting, both fixed: a `:=`
inside a `let` was taken for the end of the statement (amc12b_2002_p11, amc12b_2003_p6), and a
comment between binders broke the header parser.

**Checks.** The statement, the `sorry` Submission template and the Solution bridge elaborate at
the pin for 243/243 validation and 242/244 test problems
(`scripts/check_minif2f_statements.py`, ~75 s). The test failures are
`imoshortlist_2007_algebra_p6` and `algebra_sum1onsqrt2to1onsqrt10000lt198` (maximum recursion
depth), not investigated yet. Real comparator, dev mode
(`tests/test_minif2f.py`, 5/5 pass, 10 min): two upstream problems that ship with a proof
(`mathd_numbertheory_66`, `mathd_algebra_302`) are **accepted**. `sorry` templates for
`mathd_algebra_206`, `amc12b_2003_p6` (`let` in the statement) and `amc12a_2020_p13` (comment
between binders) are **rejected at `check_axioms`**, so their Solution bridges build and the
statements compare equal.

**Pilot `b1_minif2f_pilot_nemotron3ultra_free`** (`configs/pilot_b1_minif2f_nemotron_free.yaml`).
Same model, prompt template, sampling and 60k cap as B0; single-shot. 20 validation problems ×
4 attempts. Problems were fixed before any output was seen:
`scripts/select_minif2f_pilot.py --n 20 --seed 20261209`, stratified by source category with
proportional allocation (aime 1, amc12 4, custom 3, imo 2, mathd_algebra 5,
mathd_numbertheory 5), from 239 eligible. Excluded: 4 with an upstream TODO saying the statement
may not match the problem. Generation started 21:12 CST on the free tier (50 requests/day, so 2
days). Caveat: miniF2F is old and public, so contamination is likely (see
`docs/experimental_protocol.md`, B1-miniF2F).

**Run r1 stopped and excluded (same evening).** The first 12 attempts (21:12–22:20 CST) showed a
problem I had introduced. Challenge.lean carried the informal statement as a docstring
(`/-- … -/`). In 8 of 12 attempts the model copied it into Submission.lean directly above
`namespace Submission`. A docstring there is a Lean parse error, and it breaks the whole file
whatever the proof. Of the 8 attempts verified so far, 2 were accepted (`aime_1984_p15` a000, a002)
and 6 rejected. In 5 of the 6, the first error was this parse error ("unexpected token
'namespace'; expected 'lemma'"). This is a prompt-format artifact, not a reasoning failure, so
those outcomes are invalid. Fix: the informal statement is now a plain `/- … -/` comment, which is
valid anywhere. A new slow test checks that a copied comment still builds (passes). The
statements were re-checked: still 243/243 validation. The pilot selection was regenerated with the
same seed and gives the same 20 problems. r1 is kept in
`data/runs/b1_minif2f_pilot_nemotron3ultra_free_r1_EXCLUDED` and excluded from analysis.
Generation restarted as `b1_minif2f_pilot_nemotron3ultra_free_r2` (about 13 of today's 50 free
requests went to r1).

**Scope clarification (researcher, same evening).** The question is about LLM reasoning for
coding in general. Lean (lean-eval) was the chosen starting point, not the scope. miniF2F is
competition math written as Lean proofs, so it only tests the Lean side of coding. It continues
as a free pilot while a general programming benchmark is considered as the next step (proposal
pending the researcher's decision).

## 2026-12-09 (night) — Coding benchmark: LiveCodeBench infrastructure (no model requests yet)

**Decision (researcher).** Build a general programming benchmark next. LiveCodeBench was chosen
to start: competitive-programming problems (LeetCode, AtCoder, Codeforces) checked by hidden
tests, with a spread of difficulty and dated problems.

**Contamination finding.** LiveCodeBench's data was last updated on 2025-04-21 (release_v6;
newest problems are from 2025-01-04 to 2025-04-06). Nemotron 3 Ultra's pre-training data runs to
September 2025 and its post-training data to May 2026 (model card), so every LiveCodeBench
problem predates its training data. All 11 free reasoning models on OpenRouter (checked
2026-12-09) were released in 2026, so they have the same problem. Older paid reasoning models are
cheap (DeepSeek R1-0528: $2.15 per million output tokens; Qwen3-32B: $0.28), but their cutoffs
are unconfirmed. Decision pending (STATUS question 7).

**Built.**
- Data: `code_generation_lite@0fe84c3` `test6.jsonl` (175 problems: 112 AtCoder stdin,
  63 LeetCode functional; easy/medium/hard). The sha256 is checked against the published LFS
  hash. `scripts/build_livecodebench.py` writes problem and test files to
  `data/processed/livecodebench`. Hidden tests are stored upstream as base64(zlib(pickle)); they
  are decoded with an unpickler that refuses every global, so the data cannot run code (unit
  test with a malicious pickle).
- Grading: LiveCodeBench's own `testing_util.py` (commit 28fef95, MIT), vendored unmodified in
  `third_party/livecodebench/`. Same semantics: 6 s per test, stop at the first failure, global
  limit (6+1)·n+5 s, accepted only if every public and private test passes.
- Sandbox (`cits.verification.code_verifier`, macOS `sandbox-exec`). Upstream runs model code
  in-process; here it runs in a separate interpreter with no network, no process creation,
  writes only in the attempt's work directory, and no reads of credential locations, the
  project's `.env` or the project's `data/`. The harness deletes its copy of the tests before
  any solution code runs. Also: a minimal environment, a CPU limit, and a polled 4 GB memory cap
  (our addition, a safety net that misses spikes under 0.1 s).
- Prompt: LiveCodeBench's generic code-generation prompt (system message + `### Question` /
  `### Format` / `### Answer`), `configs/prompts/lcb_codegen_v1.txt`. Code extraction follows
  LiveCodeBench: the text between the last two ``` lines.
- Runner: the benchmark name selects the problem loader, prompt, extraction and verifier. The
  Lean path is unchanged: regenerating the old Lean fixture run gives identical records, apart
  from the token cap and prompt wording, both changed on 2026-12-04.

**Tests** (`tests/test_code_verifier.py`, 17 pass + 1 skipped as not applicable).
- Hand-written solutions for abc387_b (stdin) and LeetCode 3747 (functional): correct ones are
  accepted (43/43, 33/33 tests) and a wrong one is rejected as `wrong_answer`.
- Failure modes: syntax error, wrong functional answer, exit before any result, infinite loop
  (per-test timeout) and memory cap.
- Sandbox probes, accepted only if the action is blocked: network, writing outside the work
  directory, reading `.env`, reading the benchmark's tests, spawning a process, reading the
  deleted tests copy. Control: run without the sandbox, the first five all succeed (the probes
  detect a leak); with it, all are blocked. Known gap: other ordinary files in the home folder
  are readable. Their contents could only reach local logs (no network).
- Bug caught: LiveCodeBench records a functional wrong answer as `False`, not `-2`; it was first
  labelled `runtime_error` (it still counted as failed). Fixed.
- Pipeline fixture run `configs/smoke_lcb_fixture.yaml` (hand-written responses): generate →
  verify → topology → assemble; all 8 outcomes as designed.
