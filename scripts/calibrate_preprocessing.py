"""Identify the (unpublished) preprocessing used by Kapulkin & Kershaw.

The upstream repository ships the reasoning text of every Experiment-3 trace together with
its raw total persistence T (an exact integer, no randomness involved). For a candidate
preprocessing configuration we recompute T with the *unmodified upstream Julia code* and
count exact matches. We also check the inclusion rule ("traces with fewer than 100
sentences were discarded") against which traces appear in traces.csv.

Usage:
  uv run python scripts/calibrate_preprocessing.py --sample 60 --grid coarse
  uv run python scripts/calibrate_preprocessing.py --sample 0 --grid paper   # all traces
"""

from __future__ import annotations

import argparse
import itertools
import json
import random
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cits.topology.persistence import encode_sets, julia_h1_batch  # noqa: E402
from cits.topology.preprocessing import DEFAULT_CONFIG, PreprocessConfig, text_to_sets  # noqa: E402

EXP3 = ROOT / "data/external/Co-occurrence-reasoning-topology/experimental_results/3_llm_capability_vs_topology"
N_SENT = 100


def load_all():
    traces = pd.read_csv(EXP3 / "traces.csv")
    texts = {}
    for f in sorted((EXP3 / "model_responses").glob("*/*.json")):
        d = json.loads(f.read_text())
        texts[(d["model"], int(d["problem_id"]))] = d.get("reasoning") or ""
    return traces, texts


def grid(name: str):
    if name == "paper":
        yield DEFAULT_CONFIG
        return
    if name == "coarse":
        for sp, tk, ap, sw, em in itertools.product(
            ["punct_ws", "punct", "punct_nl", "punct_ws_nl", "punct_close_ws", "punct_ws_para"],
            ["alpha_apos", "alpha", "word", "word_apos", "alnum_apos", "ws_strip"],
            ["to_straight", "none"],
            ["both"],
            ["keep", "drop_after_stop", "drop_no_tokens"],
        ):
            yield PreprocessConfig(sp, tk, True, ap, sw, em)
        return
    raise ValueError(name)


def evaluate(cfgs, traces, texts, sample: int, seed: int = 0):
    rows = list(traces.itertuples(index=False))
    if sample:
        rows = random.Random(seed).sample(rows, min(sample, len(rows)))
    jobs, meta = {}, {}
    presence = {}
    for ci, cfg in enumerate(cfgs):
        for r in rows:
            sets = text_to_sets(texts[(r.model_id, r.problem)], cfg, max_sentences=N_SENT)
            key = f"c{ci}|{r.model_id}|{r.problem}"
            meta[key] = (ci, int(r.total_persistence), len(sets))
            if sets:
                jobs[key] = encode_sets(sets)
        # inclusion rule: which (model, problem) pairs have >= 100 sentences
        incl_pred = {k for k, t in texts.items() if len(text_to_sets(t, cfg, max_sentences=N_SENT)) >= N_SENT}
        incl_true = {(m, p) for m, p in zip(traces.model_id, traces.problem)}
        presence[ci] = (len(incl_pred & incl_true), len(incl_pred - incl_true), len(incl_true - incl_pred))
    res = julia_h1_batch(jobs)
    out = []
    for ci, cfg in enumerate(cfgs):
        n = exact = 0
        rel_err = []
        for key, (cj, T_true, nsets) in meta.items():
            if cj != ci:
                continue
            n += 1
            T = res[key].total_persistence if key in res else 0
            exact += int(T == T_true)
            rel_err.append(abs(T - T_true) / max(T_true, 1))
        tp, fp, fn = presence[ci]
        out.append({**cfg.as_dict(), "n": n, "exact": exact, "exact_frac": exact / n,
                    "median_rel_err": float(pd.Series(rel_err).median()),
                    "incl_tp": tp, "incl_fp": fp, "incl_fn": fn})
    return pd.DataFrame(out).sort_values(["exact", "median_rel_err"], ascending=[False, True])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", type=int, default=60, help="0 = all traces")
    ap.add_argument("--grid", default="coarse")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    traces, texts = load_all()
    df = evaluate(list(grid(a.grid)), traces, texts, a.sample)
    pd.set_option("display.width", 250)
    print(df.head(25).to_string(index=False))
    if a.out:
        df.to_csv(a.out, index=False)


if __name__ == "__main__":
    main()
