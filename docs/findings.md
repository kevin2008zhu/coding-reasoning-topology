# Step 1 — Technical findings (2026-12-04)

Verified facts are marked **[verified]** (checked directly in source code, data, or by running
it); claims taken from documentation without running them are **[documented]**; inferences are
**[inferred]**.

## 1. Kapulkin & Kershaw, *Reasoning is topologically simple*

- arXiv:2611.03739v1 (cs.AI), submitted 2 Nov 2026 by Chris (Krzysztof) Kapulkin; authors
  Krzysztof Kapulkin (Vanderbilt) and Nathan Kershaw (Western Ontario).
  <https://arxiv.org/abs/2611.03739>, <https://arxiv.org/html/2611.03739v1>
- **Construction [verified in paper text]:** a text is a sequence of sentences; each sentence is a
  *set* of words after removing a fixed list of common words (App. B.1: the Ranks NL default English
  stopword list plus "can", 175 entries, printed with ’). Step *t* adds the **full simplex** on the
  t-th set: K_t = K_{t−1} ∪ Δ(S_t). Not a clique/flag complex.
- **Homology [verified]:** H₁ over ℤ/2; total persistence T = Σ(death − birth) over H₁
  intervals; a class alive at the last step *m* dies at *m*+1.
- **Normalisation [verified in text; procedure under-specified]:** T̄ = T / E[T(S(K))] where the
  shuffled filtration S(K) is formed by "first shuffling the sentence lengths and then randomly
  distributing the words into these sentences"; E estimated from 200 samples.
- **Not specified anywhere (paper or code):** sentence splitter, word tokenizer, lower-casing,
  apostrophes/numbers/LaTeX, handling of empty sentences, precise null sampling scheme, RNG seeds.
- Experiment 3 (closest to ours): 48 open-weight models × 30 AIME-2026 problems via an API that
  returns reasoning text (the stored responses are OpenRouter-format), truncated to the first 100
  sentences; traces shorter than 100 sentences discarded. ECI vs median T̄: Spearman ρ = −0.444.
- Experiment 4 (SHADE-Arena; closest *design* to ours): within each task, runs are truncated to the
  sentence count of the task's shortest run, then benign vs sabotage compared within task.

## 2. Authors' implementation

- <https://github.com/nkershaw01/Co-occurrence-reasoning-topology>, **pinned at
  `b8d6983d90d6762a1b36a551e19fe3b6c1762073`** (2026-10-31). MIT licence (© 2026 Nathan Kershaw).
- Contents **[verified]:** one Julia file `cooccurrence_code/cooccurrence_ph.jl` (standard library
  only): dominated-vertex and contained-step reductions, filtered discrete-Morse matching, Z/2
  reduction with clearing. API `cooccurrence_persistence(sets; maxdim=1)` → `(dim, birth, death)`,
  death = −1 for essential classes. **It contains no preprocessing and no null-model code.**
- `experimental_results/` contains per-trace raw T, null mean and T̄ for all four experiments,
  and for Experiment 3 the full raw reasoning text of all 1,440 responses — which we use as a
  validation set.
- Vendored unmodified into `third_party/Co-occurrence-reasoning-topology/` (sha256 of the .jl:
  `6e0f9557…af34`).

## 3. Our validation of the topology metric (details: `docs/topology_validation.md`)

| Check | Result |
|---|---|
| Upstream README example (Fig. 1) | reproduced exactly **[verified]** |
| Upstream Julia vs our naive from-definition Python implementation, 900 random filtrations | 0 mismatches in persistence diagrams **[verified]** |
| Raw T on 1,340 published Exp-3 traces, our reconstructed preprocessing | exact on 21 (1.6%); median abs. rel. error 2.4%; Spearman 0.994 |
| Null mean (our "pool" null, 200 samples) | median abs. rel. error 5.3%, mean bias +0.9% |
| T̄ per trace | Pearson 0.978, Spearman 0.975, mean bias −3.3% |
| Paper's headline (ECI vs per-model median T̄, 48 models) | ours ρ = −0.412 (p = 0.004, two-sided) vs published ρ = −0.444 |

**Conclusion:** the persistent-homology kernel is reproduced exactly (we call the authors' code);
the end-to-end metric is reproduced closely but **not exactly**, because the paper's text
preprocessing is unpublished. Exact reproduction requires the authors' preprocessing script.

## 4. Lean FRO evaluation benchmark

- Site <https://lean-lang.org/eval/>; problems <https://github.com/leanprover/lean-eval>,
  **pinned at `800441abfa4fe5799d6a72db5cc19275aff61250`** (2026-12-03). Results:
  <https://github.com/leanprover/lean-eval-submissions> (inspected at `2b29d4e2…`).
  Standalone comparator <https://github.com/leanprover/comparator> is archived; comparator now ships
  in the Lean toolchain as `lake comparator` (since v4.35.0) **[documented]**.
- Catalogue at the pin **[verified]:** 321 manifests — 319 `formalization-evaluation` (134 active,
  179 archived, 6 draft) and 2 `software-verification` (draft). 231 manifests carry an optional
  `informal_solution` hint (we do **not** show it to models by default).
- **Task format [verified]:** the trusted `Challenge.lean` states theorem(s)/definition(s) with
  `sorry`; the solver writes `Submission.lean` (+ optional `Submission/**`) filling every hole in
  `namespace Submission`; trusted `Solution.lean` bridges `Submission.X` to `X`. The solver never
  writes the statement — this is proof (and occasionally definition) synthesis against fixed formal
  statements, not autoformalisation of informal text.
- **Toolchain [verified]:** default config `latest` = Lean `v4.37.0-rc1`, Mathlib `31ce06ea`;
  `stable` = `v4.36.0`/Mathlib `fc4f59e5`. Workspaces also require lean-pool, CFSG, Stacks (pinned revs).
- **Comparator [verified via `lake comparator --help`]:** checks that each named theorem in Solution
  has the same statement as in Challenge, that only `propext`, `Quot.sound`, `Classical.choice` are
  used (so `sorry`→`sorryAx`, new axioms, `native_decide`→`ofReduceBool` fail), and kernel acceptance;
  the official driver (`lake test` → `WorkspaceTest.lean`) additionally enforces the NanoDa kernel.
  Official scoring: solved ⟺ `lake test` exits 0; exit 2 = comparator could not run.
- **Platform:** the comparator's sandbox requires **bubblewrap on Linux**. On macOS only
  `--inadvisably-no-sandbox` is possible ("can compromise the result fully").
- **Difficulty [verified from results repo]:** 277/321 problems have ≥1 accepted solution, almost
  all from agentic, long-running frontier systems (e.g. "Humanifa + GPT 5.6 sol", Axiom Prover,
  Aristotle, Seed Prover). Open-weight declared models solved only trivial/sandbox problems
  (`two_plus_two`, `list_append_singleton_length`, hole examples) plus a handful (e.g.
  `finite_graph_ramsey_theorem`, `cubic_decay_asymptotic`, `substInv_X_sub_X_sq_eq_catalan`, and
  `annals_unit_conjecture` by DeepSeek V4/Kimi K2.7, almost certainly with agentic scaffolding).
- Runtime/memory limits for official scoring: **not documented** in the pages we read.
- Leaderboard submission is a separate authenticated web flow; our code never submits.

## 5. Local environment

- Apple M4, 10 cores, 24 GB unified memory, macOS 26.6.2, ~180 GB free disk. No NVIDIA GPU, no Docker.
- Installed by us: Julia 1.13.4 (project-local `.tools/`, checksum-verified), elan 4.5.0 +
  Lean v4.37.0-rc1 (`~/.elan`), Python 3.12 venv via uv.
- Lean dependencies for the pinned workspace: ~19 GB (CFSG checkout alone ≈ 18 GB incl. 9 GB git
  history) + Mathlib build cache.

## 6. Models (see `docs/compute_requirements.md`)

- The authors' Exp-3 model list (`models.csv`) is a vetted list of open-weight models whose
  reasoning text is retrievable through OpenRouter.
- Lean-specialised open-weight provers (2026): OProver-32B (reported 93.3% miniF2F, 11.3%
  PutnamBench pass@32; arXiv:2605.17283) and Pythagoras-Prover-32B (93.0% miniF2F; arXiv:2606.12594);
  older: DeepSeek-Prover-V2, Goedel-Prover-V2, Kimina-Prover. Self-reported numbers.
- General reasoning: Qwen3.6-27B (Apache-2.0, 262k context; OpenRouter ≈ $0.30/M input,
  $2.00/M output — prices vary by snapshot/provider), Qwen3.6-35B-A3B, DeepSeek V4 Flash, etc.

## 7. Unresolved questions

1. **Preprocessing** — can Nathan Kershaw share the exact script (sentence splitter, tokenizer,
   apostrophe/number handling, empty-sentence rule) and the null-sampling code + seeds?
2. **Null model** — is our "pool" reading (permute the multiset union of sentence sets; cut by
   shuffled set sizes) what was implemented? (It fits the published nulls best of the two we tried.)
3. **Truncation for our design** — paper Exp 3 uses first-100 sentences; Exp 4 truncates within task
   to the shortest run. We propose Exp-4-style within-group truncation as primary (decision needed).
4. **Benchmark capability risk** — single-shot open-weight attempts may solve ~0 non-trivial Lean FRO
   problems; we need a capability check before committing (decision needed on fallback benchmark).
5. **Official verification host** — a Linux machine (Vanderbilt ACCRE or a cloud VM) with
   bubblewrap is needed for official comparator results.
6. **Contamination** — archived problems' accepted sources are published (Apache-2.0) two months
   after acceptance; models released after those dates may have seen them.
