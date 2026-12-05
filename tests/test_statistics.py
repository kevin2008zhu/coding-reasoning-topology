"""Tests of the statistical machinery on SYNTHETIC data (tests only; never reported as results)."""
import numpy as np
import pandas as pd
import pytest

from cits.analysis.statistical_tests import (analysis_frame, cluster_bootstrap_ci, conditional_logit,
                                             group_differences, stratified_permutation_test)


def synth(effect: float, n_models=2, n_problems=12, n_attempts=8, seed=0):
    rng = np.random.default_rng(seed)
    rows = []
    for m in range(n_models):
        for p in range(n_problems):
            base = rng.normal(0.5, 0.1)           # problem/model-specific level (confounder)
            rate = rng.uniform(0.2, 0.8)
            for a in range(n_attempts):
                solved = rng.random() < rate
                rows.append({"model_id": f"m{m}", "problem_id": f"p{p}", "solved": solved,
                             "normalized_total_persistence": base + (effect if solved else 0) + rng.normal(0, 0.05),
                             "reasoning_tokens": rng.integers(2000, 20000), "is_fixture": False})
    return pd.DataFrame(rows)


def test_group_eligibility_counts():
    df = pd.DataFrame({"model_id": ["m"] * 6, "problem_id": ["a", "a", "b", "b", "c", "c"],
                       "solved": [True, False, True, True, False, False], "normalized_total_persistence": [1, 2, 3, 4, 5, 6]})
    gd, s = group_differences(df)
    assert s == {"groups_total": 3, "groups_eligible": 1, "groups_all_solved": 1, "groups_all_unsolved": 1}
    assert gd.loc[gd.problem_id == "a", "D"].item() == -1


def test_permutation_detects_planted_effect():
    r = stratified_permutation_test(synth(-0.04), n_perm=2000, seed=1)
    assert r.statistic < 0 and r.p_one_sided < 0.01


def test_permutation_calibrated_under_null():
    ps = [stratified_permutation_test(synth(0.0, seed=s), n_perm=400, seed=s).p_one_sided for s in range(40)]
    assert 0.25 < np.mean(ps) < 0.75 and np.mean(np.array(ps) < 0.05) < 0.2


def test_bootstrap_ci_covers_effect():
    ci = cluster_bootstrap_ci(synth(-0.04), n_boot=1000)
    assert ci["ci_low"] < -0.04 < ci["ci_high"] and ci["ci_high"] < 0


def test_conditional_logit_sign():
    out = conditional_logit(synth(-0.04, n_problems=20))
    assert out["status"] == "ok" and out["terms"]["normalized_total_persistence"]["beta_per_sd"] < 0


def test_refuses_fixture_data():
    df = synth(0.0)
    df.loc[0, "is_fixture"] = True
    with pytest.raises(ValueError):
        analysis_frame(df)


def test_dev_verification_excluded_by_default():
    df = synth(0.0)
    df["verification_mode"] = "dev_unsandboxed"
    df["verification_status"] = "rejected"
    assert len(analysis_frame(df)) == 0
    assert len(analysis_frame(df, allow_dev_verification=True)) == len(df)
    df.loc[:9, "verification_status"] = "no_solution_extracted"
    assert len(analysis_frame(df)) == 10
