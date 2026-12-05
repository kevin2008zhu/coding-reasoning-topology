"""Confirmatory and supporting statistics for  H1: E[T̄ | solved] < E[T̄ | unsolved].

Design: repeated attempts within (model, problem) groups. Attempts are NOT treated as
independent: the primary test permutes outcome labels only within groups, and confidence
intervals resample problems (clusters).

Primary statistic (to be pre-registered after the pilot):
    D̄ = (1/G) Σ_g D_g,   D_g = mean(T̄ | solved, g) − mean(T̄ | unsolved, g)
over the G "eligible" groups that contain at least one solved and one unsolved attempt.
H1 predicts D̄ < 0; the permutation p-value is one-sided (lower tail).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd
from scipy import stats

VALUE = "normalized_total_persistence"
OUTCOME = "solved"
GROUP = ("model_id", "problem_id")


def analysis_frame(df: pd.DataFrame, value: str = VALUE, *, allow_fixtures: bool = False,
                   allow_dev_verification: bool = False) -> pd.DataFrame:
    """Rows usable for the primary analysis: verified outcome and defined topology score.

    By default only outcomes from the OFFICIAL (sandboxed, Linux) comparator are used.
    """
    if "is_fixture" in df and df["is_fixture"].fillna(False).astype(bool).any() and not allow_fixtures:
        raise ValueError("dataset contains fixture (non-model) records; refusing to analyse them as data")
    keep = df[OUTCOME].isin([True, False]) & df[value].notna()
    if not allow_dev_verification and "verification_mode" in df:
        # attempts without an extracted solution are unsolved regardless of mode (no comparator run)
        keep &= (df["verification_mode"] == "official") | (df.get("verification_status") == "no_solution_extracted")
    d = df[keep].copy()
    d[OUTCOME] = d[OUTCOME].astype(bool)
    return d


def descriptives(df: pd.DataFrame, value: str = VALUE) -> pd.DataFrame:
    def q(x, p):
        return float(np.quantile(x, p)) if len(x) else np.nan
    rows = []
    for (outcome), g in df.groupby(OUTCOME):
        x = g[value].to_numpy(float)
        rows.append({"solved": outcome, "n": len(x), "mean": x.mean() if len(x) else np.nan,
                     "median": np.median(x) if len(x) else np.nan, "sd": x.std(ddof=1) if len(x) > 1 else np.nan,
                     "q1": q(x, .25), "q3": q(x, .75)})
    return pd.DataFrame(rows)


def success_rates(df: pd.DataFrame) -> pd.DataFrame:
    g = df.groupby("model_id")[OUTCOME]
    return pd.DataFrame({"attempts": g.size(), "solved": g.sum(), "success_rate": g.mean()})


def group_differences(df: pd.DataFrame, value: str = VALUE) -> tuple[pd.DataFrame, dict]:
    rows = []
    for key, g in df.groupby(list(GROUP)):
        s, u = g.loc[g[OUTCOME], value], g.loc[~g[OUTCOME], value]
        rows.append({"model_id": key[0], "problem_id": key[1], "n_solved": len(s), "n_unsolved": len(u),
                     "mean_solved": s.mean() if len(s) else np.nan,
                     "mean_unsolved": u.mean() if len(u) else np.nan,
                     "D": (s.mean() - u.mean()) if len(s) and len(u) else np.nan,
                     "eligible": bool(len(s) and len(u))})
    gd = pd.DataFrame(rows)
    summary = {"groups_total": len(gd), "groups_eligible": int(gd.eligible.sum()) if len(gd) else 0,
               "groups_all_solved": int(((gd.n_unsolved == 0) & (gd.n_solved > 0)).sum()) if len(gd) else 0,
               "groups_all_unsolved": int(((gd.n_solved == 0) & (gd.n_unsolved > 0)).sum()) if len(gd) else 0}
    return gd, summary


@dataclass
class PermutationResult:
    statistic: float | None
    p_one_sided: float | None
    n_groups: int
    n_permutations: int
    null_mean: float | None
    null_sd: float | None


def stratified_permutation_test(df: pd.DataFrame, value: str = VALUE, n_perm: int = 10000,
                                seed: int = 0) -> PermutationResult:
    """Permute solved/unsolved labels within each eligible (model, problem) group."""
    rng = np.random.default_rng(seed)
    groups = []
    for _, g in df.groupby(list(GROUP)):
        y = g[OUTCOME].to_numpy(bool)
        if y.any() and (~y).any():
            groups.append((g[value].to_numpy(float), y))
    if not groups:
        return PermutationResult(None, None, 0, n_perm, None, None)

    def stat(labels):
        return float(np.mean([x[l].mean() - x[~l].mean() for (x, _), l in zip(groups, labels)]))

    obs = stat([y for _, y in groups])
    null = np.empty(n_perm)
    for i in range(n_perm):
        null[i] = stat([rng.permutation(y) for _, y in groups])
    p = (1 + np.sum(null <= obs)) / (n_perm + 1)
    return PermutationResult(obs, float(p), len(groups), n_perm, float(null.mean()), float(null.std(ddof=1)))


def cluster_bootstrap_ci(df: pd.DataFrame, value: str = VALUE, n_boot: int = 5000, seed: int = 0,
                         level: float = 0.95, cluster: str = "problem_id") -> dict:
    """Percentile CI for D̄, resampling clusters (problems) with replacement."""
    gd, _ = group_differences(df, value)
    gd = gd[gd.eligible]
    if gd.empty:
        return {"estimate": None, "ci_low": None, "ci_high": None, "n_clusters": 0}
    by_cluster = {c: g["D"].to_numpy(float) for c, g in gd.groupby(cluster)}
    keys = list(by_cluster)
    rng = np.random.default_rng(seed)
    boots = np.empty(n_boot)
    for i in range(n_boot):
        pick = rng.choice(len(keys), size=len(keys), replace=True)
        boots[i] = np.concatenate([by_cluster[keys[j]] for j in pick]).mean()
    a = (1 - level) / 2
    return {"estimate": float(gd["D"].mean()), "ci_low": float(np.quantile(boots, a)),
            "ci_high": float(np.quantile(boots, 1 - a)), "n_clusters": len(keys), "level": level}


def effect_sizes(df: pd.DataFrame, value: str = VALUE) -> dict:
    """Pooled effect sizes (descriptive; ignore clustering)."""
    s = df.loc[df[OUTCOME], value].to_numpy(float)
    u = df.loc[~df[OUTCOME], value].to_numpy(float)
    if len(s) < 2 or len(u) < 2:
        return {"cohens_d": None, "cliffs_delta": None, "brunner_munzel_p_less": None}
    sp = np.sqrt(((len(s) - 1) * s.var(ddof=1) + (len(u) - 1) * u.var(ddof=1)) / (len(s) + len(u) - 2))
    d = (s.mean() - u.mean()) / sp if sp > 0 else None
    gt = (s[:, None] > u[None, :]).mean()
    lt = (s[:, None] < u[None, :]).mean()
    bm = stats.brunnermunzel(s, u, alternative="less")
    return {"cohens_d": d, "cliffs_delta": float(gt - lt), "brunner_munzel_p_less": float(bm.pvalue)}


def within_group_standardized(df: pd.DataFrame, value: str = VALUE) -> pd.DataFrame:
    """T̄ standardised within each (model, problem) group (for plots / sensitivity)."""
    z = df.copy()
    grp = z.groupby(list(GROUP))[value]
    z[value + "_z"] = (z[value] - grp.transform("mean")) / grp.transform("std").replace(0, np.nan)
    return z


def conditional_logit(df: pd.DataFrame, value: str = VALUE,
                      covariates: tuple[str, ...] = ("log_reasoning_tokens",)) -> dict:
    """logit P(solved) = α_(model,problem) + β1·T̄ + β·covariates  (conditional likelihood).

    Group intercepts are conditioned out; only groups with outcome variation contribute.
    T̄ and covariates are z-scored over the analysed rows so β is per SD.
    """
    from statsmodels.discrete.conditional_models import ConditionalLogit
    d = df.copy()
    if "log_reasoning_tokens" in covariates and "log_reasoning_tokens" not in d:
        tok = d["reasoning_tokens"].fillna(d.get("reasoning_word_count"))
        d["log_reasoning_tokens"] = np.log1p(tok.astype(float))
    d["_g"] = d["model_id"].astype(str) + "||" + d["problem_id"].astype(str)
    var = d.groupby("_g")[OUTCOME].transform(lambda y: y.any() and (~y).any())
    d = d[var.astype(bool)].dropna(subset=[value, *covariates])
    if d["_g"].nunique() < 2:
        return {"status": "insufficient_groups", "n_groups": int(d["_g"].nunique()), "n": len(d)}
    cols = [value, *covariates]
    X = (d[cols] - d[cols].mean()) / d[cols].std(ddof=0).replace(0, np.nan)
    X = X.dropna(axis=1)
    model = ConditionalLogit(d[OUTCOME].astype(int).to_numpy(), X.to_numpy(), groups=d["_g"].to_numpy())
    res = model.fit(disp=False)
    ci = res.conf_int()
    out = {"status": "ok", "n": len(d), "n_groups": int(d["_g"].nunique()), "terms": {}}
    for i, c in enumerate(X.columns):
        out["terms"][c] = {"beta_per_sd": float(res.params[i]), "se": float(res.bse[i]),
                           "ci_low": float(ci[i][0]), "ci_high": float(ci[i][1]), "p_two_sided": float(res.pvalues[i])}
    return out


def primary_report(df: pd.DataFrame, value: str = VALUE, n_perm: int = 10000, n_boot: int = 5000,
                   seed: int = 0, allow_fixtures: bool = False, allow_dev_verification: bool = False) -> dict:
    d = analysis_frame(df, value, allow_fixtures=allow_fixtures, allow_dev_verification=allow_dev_verification)
    gd, gsum = group_differences(d, value)
    return {
        "n_attempts_analysed": len(d),
        "n_attempts_total": len(df),
        "descriptives": descriptives(d, value).to_dict("records"),
        "success_rates": success_rates(d).reset_index().to_dict("records"),
        "groups": gsum,
        "permutation": asdict(stratified_permutation_test(d, value, n_perm, seed)),
        "cluster_bootstrap": cluster_bootstrap_ci(d, value, n_boot, seed),
        "effect_sizes": effect_sizes(d, value),
        "conditional_logit": conditional_logit(d, value) if gsum["groups_eligible"] >= 2 else {"status": "insufficient_groups"},
    }
