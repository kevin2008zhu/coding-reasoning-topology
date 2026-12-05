"""Validate our topology pipeline against Kapulkin & Kershaw's published Experiment 3.

For a (sub)sample of the 1,340 published traces, recompute raw T, the null mean (200
shuffles) and T̄ with our pipeline, and compare with traces.csv. Optionally, recompute the
per-model medians and the Spearman correlation with ECI on the full set.

  uv run python scripts/validate_against_upstream.py --sample 150 --modes pool pool_with_replacement
  uv run python scripts/validate_against_upstream.py --sample 0 --modes pool   # all traces (~minutes)
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from cits.topology.normalization import compute_topology_batch  # noqa: E402
from cits.topology.preprocessing import DEFAULT_CONFIG, config_id, text_to_sets  # noqa: E402

EXP3 = ROOT / "data/external/Co-occurrence-reasoning-topology/experimental_results/3_llm_capability_vs_topology"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", type=int, default=150)
    ap.add_argument("--samples", type=int, default=200, help="null samples per trace")
    ap.add_argument("--modes", nargs="+", default=["pool"])
    ap.add_argument("--seed", type=int, default=20261204)
    ap.add_argument("--out", default=str(ROOT / "results/tables/upstream_validation.csv"))
    a = ap.parse_args()

    traces = pd.read_csv(EXP3 / "traces.csv")
    models = pd.read_csv(EXP3 / "models.csv")
    texts = {}
    for f in (EXP3 / "model_responses").glob("*/*.json"):
        d = json.loads(f.read_text())
        texts[(d["model"], int(d["problem_id"]))] = d.get("reasoning") or ""
    rows = list(traces.itertuples(index=False))
    if a.sample:
        rows = random.Random(0).sample(rows, a.sample)
    sets = {f"{r.model_id}|{r.problem}": text_to_sets(texts[(r.model_id, r.problem)], DEFAULT_CONFIG, 100)
            for r in rows}
    recs = []
    for mode in a.modes:
        t0 = time.time()
        res = compute_topology_batch(sets, n_samples=a.samples, seed=a.seed, mode=mode)
        print(f"[{mode}] {len(rows)} traces x {a.samples} samples in {time.time()-t0:.1f}s")
        for r in rows:
            x = res[f"{r.model_id}|{r.problem}"]
            recs.append(dict(mode=mode, model_id=r.model_id, problem=r.problem, correct=r.correct,
                             T_pub=r.total_persistence, null_pub=r.null_total_persistence,
                             Tbar_pub=r.total_persistence_over_null,
                             T=x.raw_total_persistence, null=x.randomized_mean_persistence,
                             null_sd=x.randomized_sd_persistence, Tbar=x.normalized_total_persistence,
                             Tbar_se=x.normalized_mc_se, n_steps=x.n_steps,
                             ph_seconds=x.runtime_seconds))
    df = pd.DataFrame(recs)
    df["preprocess_config_id"] = config_id(DEFAULT_CONFIG)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(a.out, index=False)
    for mode, g in df.groupby("mode"):
        relT = (g["T"] - g.T_pub) / g.T_pub
        reln = (g["null"] - g.null_pub) / g.null_pub
        relb = (g.Tbar - g.Tbar_pub) / g.Tbar_pub
        print(f"\n== null mode: {mode}  (n={len(g)})")
        print(f"raw T     : exact {int((g['T'] == g.T_pub).sum())}, median|rel| {relT.abs().median():.4f}, mean rel {relT.mean():+.4f}, spearman {stats.spearmanr(g['T'], g.T_pub)[0]:.4f}")
        print(f"null mean : median|rel| {reln.abs().median():.4f}, mean rel {reln.mean():+.4f}, spearman {stats.spearmanr(g['null'], g.null_pub)[0]:.4f}")
        print(f"T-bar     : median|rel| {relb.abs().median():.4f}, mean rel {relb.mean():+.4f}, spearman {stats.spearmanr(g.Tbar, g.Tbar_pub)[0]:.4f}, pearson {np.corrcoef(g.Tbar, g.Tbar_pub)[0,1]:.4f}")
        print(f"median MC s.e. of T-bar: {g.Tbar_se.median():.4f};  median PH seconds/trace (201 filtrations): {g.ph_seconds.median():.3f}")
        if not a.sample:
            med = g.groupby("model_id").Tbar.median().rename("Tbar_median_ours")
            m = models.merge(med, left_on="model_id", right_index=True)
            rho_pub = stats.spearmanr(m.eci, m.median_total_persistence_over_null)[0]
            rho_ours = stats.spearmanr(m.eci, m.Tbar_median_ours)
            print(f"model medians: spearman(ours, published) {stats.spearmanr(m.Tbar_median_ours, m.median_total_persistence_over_null)[0]:.4f}")
            print(f"ECI vs median T-bar: published rho {rho_pub:.4f}; ours rho {rho_ours[0]:.4f} (two-sided p {rho_ours[1]:.2g})")


if __name__ == "__main__":
    main()
