# Methodology

## Measurement: normalised total persistence T̄ (Kapulkin & Kershaw, arXiv:2611.03739)

1. **Input** — the model's generated reasoning text only (the `<think>` block or the provider's
   reasoning field). Excluded: prompt, final answer, Lean code in the answer, verifier output.
   Nothing is summarised or rewritten.
2. **Preprocessing** — `RECONSTRUCTED_CONFIG` (see `docs/topology_validation.md` for why this is a
   reconstruction): split into sentences at `.!?`+whitespace and at newlines; lower-case;
   alphanumeric tokens with internal apostrophes; remove the paper's 175 common words (App. B.1);
   each sentence becomes a word **set**; sentences left empty are dropped. Lean snippets, tactic
   names and math symbols inside the reasoning are tokenised like any other text (paper-faithful;
   alternative preprocessing is a later, labelled sensitivity analysis).
3. **Filtration** — step t adds the full simplex Δ(S_t): K_t = K_{t−1} ∪ Δ(S_t).
4. **Persistent homology** — H₁ over ℤ/2 computed by the authors' unmodified Julia code
   (`third_party/…/cooccurrence_ph.jl`), which internally applies homology-preserving reductions.
5. **Total persistence** — T = Σ (death − birth) over H₁ intervals; essential classes die at m + 1.
6. **Null model** — 200 shuffled filtrations per trace ("pool" scheme, `normalization.py`): permute
   the per-sentence set sizes and the multiset of (word, sentence) incidences, refill sentences.
   Seeds derived deterministically from `(topology_seed, attempt_id)`.
7. **T̄ = T / mean(T_null)**. If mean(T_null) = 0 the score is **undefined** (`topology_status =
   undefined_zero_null_mean`), never smoothed. We also store the null SD and the delta-method
   Monte-Carlo standard error of T̄.

Saved per attempt and variant: raw T, all H₁ intervals, all 200 null values, null mean/SD, T̄,
MC s.e., number of steps, preprocessing config + id, seeds, runtime.

### Length control (topology variants)

| variant | definition | role (proposed) |
|---|---|---|
| `group_min` | every attempt in a (model, problem) group truncated to the sentence count of the group's shortest trace — paper Exp. 4 design | **primary** |
| `full` | whole reasoning trace | sensitivity |
| `first_100` | first 100 sentences; shorter traces ineligible — paper Exp. 3 design | sensitivity |

Rationale: our contrast is within (model, problem) groups, exactly like the paper's within-task
benign-vs-sabotage comparison; truncating within group equalises length without discarding
attempts. Caveat: `group_min` makes each attempt's score depend on its group's shortest trace,
and outcome-related differences in length (e.g. failing attempts ending early) are removed by
design — which is the point, but the `full` variant plus explicit length covariates show what
length itself explains.

## Outcome: official comparator acceptance

Single-shot attempt → extract the last ```lean block from the final answer → overlay it as
`Submission.lean` on a pristine copy of the pinned `generated/<problem_id>/` workspace → run the
official comparator. `solved = True` iff the comparator accepts. Missing code block = unsolved
(a genuine failure of the attempt). Generation/infra/timeouts = `solved = None` (not a reasoning
failure; reported separately). Only `verification_mode = official` (Linux, bubblewrap) outcomes
enter confirmatory analyses.

## Hypothesis and analysis (draft for pre-registration after the pilot)

H1: E[T̄ | solved] < E[T̄ | unsolved] within (model, problem).

- **Primary statistic:** D̄ = mean over eligible groups of D_g = mean T̄(solved) − mean T̄(unsolved);
  eligible = ≥1 solved and ≥1 unsolved attempt. One-sided stratified permutation test (labels
  permuted within groups, 10,000 permutations). 95% CI by bootstrap over problems.
- **Secondary:** conditional logistic regression, logit P(solved) = α_(model,problem) + β₁T̄ +
  β₂ log(reasoning tokens); H1 ⇒ β₁ < 0. Pooled effect sizes (Cohen's d, Cliff's δ,
  Brunner–Munzel as in the paper) reported descriptively only.
- **Predictive:** problem-held-out GroupKFold logistic models (text features / topology / both):
  AUROC, average precision, Brier, calibration; plus mean within-group AUROC of −T̄ (relevant to
  candidate selection). Exploratory.
- Always reported: number of attempts, success rates, eligible/excluded groups, truncation and
  undefined-score frequencies, all-solved/all-unsolved groups.
