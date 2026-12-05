"""Predictive evaluation with problem-held-out cross-validation.

Compares (1) text-feature baseline, (2) topology-only, (3) text + topology, using logistic
regression and GroupKFold over ``problem_id`` (no problem appears in both train and test).
Also reports a within-group ranking metric (mean per-group AUROC of −T̄), which is what matters
for topology-guided candidate selection.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

TEXT_FEATURES = ["log_reasoning_tokens", "reasoning_sentence_count", "unique_word_count", "compression_ratio"]
TOPO_FEATURES = ["normalized_total_persistence"]


def _prep(df: pd.DataFrame) -> pd.DataFrame:
    d = df[df["solved"].isin([True, False])].copy()
    tok = d.get("reasoning_tokens")
    if tok is None or tok.isna().all():
        tok = d["reasoning_word_count"]
    d["log_reasoning_tokens"] = np.log1p(tok.astype(float))
    return d


def cross_validated(df: pd.DataFrame, n_splits: int = 5, seed: int = 0) -> pd.DataFrame:
    d = _prep(df)
    feature_sets = {"text": TEXT_FEATURES, "topology": TOPO_FEATURES, "text+topology": TEXT_FEATURES + TOPO_FEATURES}
    d = d.dropna(subset=list(set(TEXT_FEATURES + TOPO_FEATURES)))
    y = d["solved"].astype(int).to_numpy()
    groups = d["problem_id"].to_numpy()
    n_groups = len(np.unique(groups))
    rows = []
    if n_groups < 2 or y.min() == y.max():
        return pd.DataFrame([{"features": k, "status": "insufficient_data"} for k in feature_sets])
    cv = GroupKFold(n_splits=min(n_splits, n_groups))
    for name, feats in feature_sets.items():
        pred = np.full(len(d), np.nan)
        for tr, te in cv.split(d, y, groups):
            if y[tr].min() == y[tr].max():
                pred[te] = y[tr].mean()
                continue
            m = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000))
            m.fit(d.iloc[tr][feats], y[tr])
            pred[te] = m.predict_proba(d.iloc[te][feats])[:, 1]
        rows.append({"features": name, "n": len(d), "n_problems": n_groups, "prevalence": y.mean(),
                     "auroc": roc_auc_score(y, pred), "average_precision": average_precision_score(y, pred),
                     "brier": brier_score_loss(y, pred), "status": "ok"})
    return pd.DataFrame(rows)


def within_group_ranking_auc(df: pd.DataFrame, score: str = "normalized_total_persistence") -> dict:
    """Mean over eligible (model, problem) groups of AUROC(solved, −score)."""
    aucs = []
    for _, g in df[df["solved"].isin([True, False])].dropna(subset=[score]).groupby(["model_id", "problem_id"]):
        y = g["solved"].astype(int)
        if 0 < y.sum() < len(y):
            aucs.append(roc_auc_score(y, -g[score]))
    return {"n_groups": len(aucs), "mean_auc": float(np.mean(aucs)) if aucs else None}


def calibration_table(y: np.ndarray, p: np.ndarray, bins: int = 10) -> pd.DataFrame:
    edges = np.linspace(0, 1, bins + 1)
    idx = np.clip(np.digitize(p, edges) - 1, 0, bins - 1)
    return pd.DataFrame({"bin": idx, "y": y, "p": p}).groupby("bin").agg(n=("y", "size"), mean_pred=("p", "mean"),
                                                                       frac_pos=("y", "mean")).reset_index()
