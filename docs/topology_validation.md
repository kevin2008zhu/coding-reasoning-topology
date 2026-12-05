# Validation of the co-occurrence topology metric against Kapulkin & Kershaw

Reproduce: `./scripts/fetch_external.sh`, then

```bash
uv run pytest -q tests/test_topology.py                              # kernel + null-model unit tests
uv run python scripts/validate_against_upstream.py --sample 0         # all 1,340 Exp-3 traces (~2 min)
uv run python scripts/calibrate_preprocessing.py --sample 60 --grid coarse   # preprocessing search
```

Output of the full run: `results/tables/upstream_validation.csv` (one row per published trace:
published T / null / T̄ and ours, MC standard error, PH runtime).

## 1. Persistent homology kernel — exact

We call the authors' Julia function `cooccurrence_persistence` **unmodified** through a batch
driver (`src/cits/topology/ph_batch.jl`). Checks:

- README/Figure-1 example → `[(0,1,−1),(1,3,4)]` exactly.
- Independent naive implementation (`reference_h1`: all simplices of dim ≤ 2, filtration value =
  first containing sentence, standard ℤ/2 column reduction), written from the paper's definition:
  identical H₁ diagrams on 600 + 300 random filtrations (uniform and heavy-tailed vertex
  frequencies, empty steps, up to 60 steps), 0 mismatches. This also closes a gap in the paper,
  which reports the optimised code's speed-up but not a numerical cross-check against a naive
  implementation.
- Essential classes: death := m + 1 (m = number of steps, empty steps included). Removing
  essentials changes T by −83% on published traces, and the m+1 convention matches best, so the
  convention is confirmed empirically.

## 2. Preprocessing — approximate (unpublished upstream)

The paper fixes the stopword list (App. B.1) and says words are used verbatim, but neither paper
nor repository gives the sentence splitter or tokenizer. Raw T is deterministic, so we searched
~4,000 candidate configurations (sentence splitters incl. regex variants, NLTK punkt, line/paragraph
splitting; tokenizers incl. alphabetic, alphanumeric, `\w`, Unicode, NLTK; case; apostrophe
normalisation; empty-sentence rules; LaTeX stripping) for exact agreement with published integers.

No configuration reproduces the published values exactly (best: ~1–2% of traces exact). The best
configuration overall (`RECONSTRUCTED_CONFIG`, `src/cits/topology/preprocessing.py`):

| choice | value |
|---|---|
| sentence split | after `.`/`!`/`?` followed by whitespace, **and** at newlines |
| tokens | lower-cased `[a-z0-9]+(?:['’][a-z0-9]+)*` (alphanumeric, internal apostrophes) |
| apostrophes | ’ → ' before tokenising; stopwords matched in both spellings |
| empty sentences | sentences with no words left after stopword removal are dropped |
| truncation | counts retained (non-empty) sentences |

Evidence for the newline split: with it, *every* published trace has ≥ 100 sentences (inclusion
rule of Exp. 3 satisfied, 0 false negatives); without it 21 published traces would have been
discarded.

| metric (1,340 traces, 200 null samples, seed 20261204) | value |
|---|---|
| raw T exact matches | 21 (1.6%) |
| raw T median abs. relative error / mean signed error | 2.4% / −3.0% |
| raw T Spearman with published | 0.994 |
| null mean median abs. rel. error / mean signed error | 5.3% / +0.9% |
| T̄ Pearson / Spearman with published | 0.978 / 0.975 |
| T̄ mean signed relative error | −3.3% (ours slightly lower) |
| median Monte-Carlo s.e. of T̄ (200 samples) | 0.0045 |
| per-model median T̄: Spearman ours vs published (48 models) | 0.929 |
| **ECI vs per-model median T̄** | **ours ρ = −0.412 (two-sided p = 0.0037); published ρ = −0.444** |

Interpretation: our pipeline measures essentially the same quantity and reproduces the paper's
Experiment-3 conclusion, but individual values can differ by a few percent. For within-study
comparisons (all our traces processed identically) this is adequate; for claims of the form "our
T̄ values are comparable to the paper's", it is not, until the exact preprocessing is obtained.

## 3. Null model

Our reading of "shuffle the sentence lengths, then randomly distribute the words": permute the
multiset union of the sentence sets (each word once per sentence containing it), cut into blocks
of the shuffled set sizes, collapse duplicates within a block. Compared with sampling the pool
**with** replacement, it fits the published null means better (mean signed error +1.1% vs +5.1%
on a 150-trace sample), so it is the default. Seeds: `sha256(base_seed:trace_id)`; 200 samples.

## 4. Performance

100-sentence traces: ~0.1 s per trace for 201 PH computations (single core). All 1,340 traces ×
201 filtrations: 95 s on 9 parallel Julia processes (M4). Longer traces (thousands of sentences)
are slower; the paper reports ~0.07 s per optimised PH call for long AIME traces.

## 5. Open items

- Obtain the authors' preprocessing + null code to replace the reconstruction (questions in
  `docs/findings.md` §7). The pipeline stores the full preprocessing config and its id on every
  topology record, so all scores can be recomputed from saved traces without regeneration.
