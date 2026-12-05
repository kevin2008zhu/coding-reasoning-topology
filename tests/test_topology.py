"""Tests of the co-occurrence persistence pipeline (preprocessing, PH, null model)."""
import json
import random
from collections import Counter

import numpy as np
import pytest

from cits.topology.normalization import compute_topology, compute_topology_batch, derive_seed, shuffled_filtration
from cits.topology.persistence import (H1Result, diagrams_equal, encode_sets, julia_h1_batch, reference_h1,
                                       total_persistence)
from cits.topology.preprocessing import (DEFAULT_CONFIG, STOPWORDS_CURLY, STOPWORDS_STRAIGHT, config_id,
                                         text_to_sets)

FIG1 = [["square", "odd"], ["square", "remainder"], ["odd", "remainder"], ["odd", "square", "remainder"]]


# ---------------------------------------------------------------- definitions / reference
def test_total_persistence_convention():
    # essential classes die at m + 1
    assert total_persistence([(3, 4)], 4) == 1
    assert total_persistence([(3, None)], 3) == 1
    assert total_persistence([(2, None), (1, 5)], 10) == 9 + 4


def test_reference_fig1():
    r = reference_h1(FIG1)
    assert r.intervals == ((3, 4),)
    assert r.total_persistence == 1


def test_reference_unfilled_triangle_is_essential():
    r = reference_h1([["a", "b"], ["b", "c"], ["a", "c"]])
    assert r.intervals == ((3, None),)
    assert r.total_persistence == 1  # dies at m + 1 = 4


def test_reference_empty_steps_count():
    r = reference_h1([["a", "b"], [], ["b", "c"], ["a", "c"], []])
    assert r.intervals == ((4, None),)
    assert r.total_persistence == 2  # m = 5, dies at 6


def test_square_cycle_and_filling():
    # 4-cycle a-b-c-d born at 4; filled only when a sentence covers it (step 6)
    sets = [["a", "b"], ["b", "c"], ["c", "d"], ["d", "a"], ["a", "x"], ["a", "b", "c", "d"]]
    r = reference_h1(sets)
    assert r.intervals == ((4, 6),)


# ---------------------------------------------------------------- upstream julia
@pytest.mark.julia
def test_julia_fig1_matches_upstream_readme():
    out = julia_h1_batch({"fig1": encode_sets(FIG1)})["fig1"]
    assert out.intervals == ((3, 4),)


@pytest.mark.julia
def test_julia_matches_reference_on_random_filtrations():
    rng = random.Random(2026)
    jobs = {}
    for i in range(300):
        nv, m = rng.randint(3, 30), rng.randint(1, 40)
        uniform = rng.random() < 0.5
        sets = []
        for _ in range(m):
            k = rng.choice([0, 1, 2, 3, 3, 4, 5, 7])
            if uniform:
                sets.append(sorted({rng.randint(1, nv) for _ in range(k)}))
            else:
                sets.append(sorted({min(nv, int(rng.paretovariate(1.0))) for _ in range(k)}))
        jobs[f"j{i}"] = sets
    out = julia_h1_batch(jobs)
    nonzero = 0
    for k, sets in jobs.items():
        ref = reference_h1(sets)
        assert diagrams_equal(out[k], ref), (k, sets, out[k].intervals, ref.intervals)
        nonzero += ref.total_persistence > 0
    assert nonzero > 50  # make sure the test exercises non-trivial H1


@pytest.mark.julia
def test_julia_chunking_is_invariant():
    rng = random.Random(1)
    jobs = {f"j{i}": [sorted({rng.randint(1, 12) for _ in range(rng.randint(0, 4))}) for _ in range(15)]
            for i in range(50)}
    a = julia_h1_batch(jobs, chunk_size=1000)
    b = julia_h1_batch(jobs, chunk_size=7, workers=3)
    assert all(a[k].intervals == b[k].intervals for k in jobs)


# ---------------------------------------------------------------- null model
def test_shuffle_preserves_pool_and_lengths_when_no_collisions():
    sets = [[1, 2, 3], [4, 5], [6], [7, 8, 9, 10]]
    rng = np.random.default_rng(0)
    for _ in range(20):
        sh = shuffled_filtration(sets, rng, "pool")
        assert sorted(len(s) for s in sh) == sorted(len(s) for s in sets)
        assert Counter(w for s in sh for w in s) == Counter(w for s in sets for w in s)
        assert len(sh) == len(sets)


def test_shuffle_collisions_collapse_to_sets():
    sets = [[1, 2], [1, 2], [1, 2]]
    rng = np.random.default_rng(3)
    for _ in range(50):
        sh = shuffled_filtration(sets, rng, "pool")
        assert all(len(s) == len(set(s)) for s in sh)
        assert sum(len(s) for s in sh) <= 6


def test_derived_seed_is_deterministic_and_key_dependent():
    assert derive_seed(42, "a") == derive_seed(42, "a")
    assert derive_seed(42, "a") != derive_seed(42, "b")
    assert derive_seed(42, "a") != derive_seed(43, "a")


@pytest.mark.julia
def test_topology_reproducible_and_seed_sensitive():
    text = ("The square is odd. The remainder is one. The odd square has remainder one. "
            "Squares of odd numbers leave remainder one modulo eight. Hence the claim follows. "
            "Consider eight and odd numbers. The square of three is nine. Nine leaves remainder one.")
    sets = text_to_sets(text)
    a = compute_topology(sets, trace_id="t", n_samples=50, seed=7)
    b = compute_topology(sets, trace_id="t", n_samples=50, seed=7)
    c = compute_topology(sets, trace_id="t", n_samples=50, seed=8)
    assert a.randomized_total_persistence == b.randomized_total_persistence
    assert a.normalized_total_persistence == b.normalized_total_persistence
    assert a.raw_total_persistence == c.raw_total_persistence
    assert a.randomized_total_persistence != c.randomized_total_persistence


@pytest.mark.julia
def test_batch_matches_single():
    rng = random.Random(5)
    words = [f"w{i}" for i in range(25)]
    traces = {f"t{i}": [frozenset(rng.sample(words, rng.randint(1, 5))) for _ in range(30)] for i in range(4)}
    batch = compute_topology_batch(traces, n_samples=20, seed=11)
    for tid, sets in traces.items():
        single = compute_topology(sets, trace_id=tid, n_samples=20, seed=11)
        assert single.randomized_total_persistence == batch[tid].randomized_total_persistence


@pytest.mark.julia
def test_empty_trace_and_zero_null():
    res = compute_topology_batch({"empty": [], "points": [frozenset({"a"}), frozenset({"b"})]}, n_samples=10)
    assert res["empty"].status == "empty_trace" and res["empty"].normalized_total_persistence is None
    p = res["points"]
    assert p.raw_total_persistence == 0 and p.randomized_mean_persistence == 0
    assert p.status == "undefined_zero_null_mean" and p.normalized_total_persistence is None


def test_reference_backend_null():
    sets = [frozenset(s) for s in (["a", "b"], ["b", "c"], ["a", "c"], ["c", "d"], ["d", "e"], ["e", "c"])]
    r = compute_topology(sets, n_samples=30, seed=1, backend="reference")
    assert r.raw_total_persistence == reference_h1(sets).total_persistence
    assert r.randomization_samples == 30 and r.status in ("ok", "undefined_zero_null_mean")


# ---------------------------------------------------------------- preprocessing
def test_stopword_list():
    assert len(STOPWORDS_CURLY) == 175 and "can" in STOPWORDS_CURLY and "can’t" in STOPWORDS_CURLY
    assert "don't" in STOPWORDS_STRAIGHT


def test_preprocessing_basic():
    text = "We can't stop. The Square is ODD!\nLet’s compute 3.14 now?\n\nThe the the."
    sets = text_to_sets(text)
    assert sets[0] == frozenset({"stop"})
    assert sets[1] == frozenset({"square", "odd"})
    assert sets[2] == frozenset({"compute", "3", "14", "now"})
    assert len(sets) == 3  # last sentence is all stopwords -> dropped


def test_truncation_counts_retained_sentences():
    text = "The. Alpha beta. The. Gamma. Delta. Epsilon."
    assert text_to_sets(text, max_sentences=2) == [frozenset({"alpha", "beta"}), frozenset({"gamma"})]


def test_config_id_stable():
    assert config_id(DEFAULT_CONFIG) == config_id(DEFAULT_CONFIG)


# ---------------------------------------------------------------- regression vs published values
@pytest.mark.julia
@pytest.mark.upstream_data
def test_regression_against_published_experiment3():
    """Guards the approximate reconstruction: median |rel err| of raw T on 60 published traces."""
    import pandas as pd
    from conftest import UPSTREAM_EXP3
    tr = pd.read_csv(UPSTREAM_EXP3 / "traces.csv").sample(60, random_state=0)
    jobs, truth = {}, {}
    for r in tr.itertuples(index=False):
        f = UPSTREAM_EXP3 / "model_responses" / r.model_id.replace("/", "_") / f"p{r.problem:02d}.json"
        sets = text_to_sets(json.loads(f.read_text())["reasoning"], DEFAULT_CONFIG, 100)
        jobs[f"{r.model_id}|{r.problem}"] = encode_sets(sets)
        truth[f"{r.model_id}|{r.problem}"] = r.total_persistence
    out = julia_h1_batch(jobs)
    rel = np.array([abs(out[k].total_persistence - truth[k]) / truth[k] for k in jobs])
    assert np.median(rel) < 0.04, np.median(rel)
