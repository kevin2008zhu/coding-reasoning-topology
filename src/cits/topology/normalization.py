"""Randomised null model and normalised total persistence  T̄ = T / E[T(S(K))].

Paper (arXiv:2611.03739v1, Sec. 1.1): "We can form a shuffled filtration S(K) by first
shuffling the sentence lengths and then randomly distributing the words into these
sentences ... we estimate [E[T(S(K))]] by taking 200 samples and computing the mean."

The upstream repository contains no code for the null model, so the sampling scheme below is
our reading of that sentence (documented in docs/methodology.md):

``"pool"`` (default)
    Let S_1..S_m be the sentence word-sets. The word pool is the multiset union of the S_t
    (word w appears once for every sentence containing it), and the length sequence is
    (|S_1|, ..., |S_m|). Permute the lengths uniformly, permute the pool uniformly, and cut it
    into consecutive blocks of those lengths. Each block becomes a set (a word drawn twice into
    one block collapses, as sentences are sets). Preserves every word's sentence frequency and
    the multiset of sentence sizes (up to such collisions) and the number of steps m.

``"pool_with_replacement"`` (sensitivity analysis only)
    As above but each slot is filled by sampling from the pool with replacement.

Every trace gets its own null baseline. Seeds are derived deterministically from a base seed
and the trace identifier, so results are reproducible and independent of processing order.
If the null mean is 0 the normalised score is undefined (None) and the status says so; no
smoothing is applied.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field
from typing import Mapping, Sequence

import numpy as np

from .persistence import H1Result, encode_sets, julia_h1_batch, reference_h1

DEFAULT_SAMPLES = 200
NULL_MODES = ("pool", "pool_with_replacement")


def derive_seed(base_seed: int, key: str) -> int:
    """Deterministic 63-bit seed from a base seed and a string key."""
    h = hashlib.sha256(f"{base_seed}:{key}".encode()).digest()
    return int.from_bytes(h[:8], "big") >> 1


def shuffled_filtration(sets: Sequence[Sequence[int]], rng: np.random.Generator,
                        mode: str = "pool") -> list[list[int]]:
    lengths = np.array([len(s) for s in sets], dtype=np.int64)
    pool = np.fromiter((w for s in sets for w in s), dtype=np.int64, count=int(lengths.sum()))
    lengths = rng.permutation(lengths)
    if mode == "pool":
        words = rng.permutation(pool)
    elif mode == "pool_with_replacement":
        words = rng.choice(pool, size=pool.size, replace=True) if pool.size else pool
    else:
        raise ValueError(f"unknown null mode {mode!r}")
    out, start = [], 0
    for L in lengths:
        out.append(sorted(set(words[start:start + L].tolist())))
        start += L
    return out


@dataclass
class TopologyResult:
    n_steps: int
    raw_total_persistence: int | None
    h1_intervals: list[tuple[int, int | None]] = field(default_factory=list)
    randomized_total_persistence: list[int] = field(default_factory=list)
    randomized_mean_persistence: float | None = None
    randomized_sd_persistence: float | None = None
    normalized_total_persistence: float | None = None
    normalized_mc_se: float | None = None   # delta-method MC standard error of T̄
    randomization_samples: int = 0
    null_mode: str = "pool"
    topology_seed: int | None = None
    derived_seed: int | None = None
    status: str = "pending"
    runtime_seconds: float | None = None

    def as_record(self) -> dict:
        return {
            "n_steps": self.n_steps,
            "raw_total_persistence": self.raw_total_persistence,
            "h1_n_intervals": len(self.h1_intervals),
            "h1_n_essential": sum(1 for _, d in self.h1_intervals if d is None),
            "randomized_mean_persistence": self.randomized_mean_persistence,
            "randomized_sd_persistence": self.randomized_sd_persistence,
            "normalized_total_persistence": self.normalized_total_persistence,
            "normalized_mc_se": self.normalized_mc_se,
            "randomization_samples": self.randomization_samples,
            "null_mode": self.null_mode,
            "topology_seed": self.topology_seed,
            "topology_derived_seed": self.derived_seed,
            "topology_status": self.status,
            "topology_runtime_seconds": self.runtime_seconds,
        }


def _finish(n_steps: int, orig: H1Result, null: list[H1Result], **kw) -> TopologyResult:
    T = orig.total_persistence
    vals = [r.total_persistence for r in null]
    res = TopologyResult(n_steps=n_steps, raw_total_persistence=T,
                         h1_intervals=list(orig.intervals),
                         randomized_total_persistence=vals, randomization_samples=len(vals), **kw)
    if vals:
        mean = float(np.mean(vals))
        sd = float(np.std(vals, ddof=1)) if len(vals) > 1 else 0.0
        res.randomized_mean_persistence = mean
        res.randomized_sd_persistence = sd
        if mean > 0:
            res.normalized_total_persistence = T / mean
            res.normalized_mc_se = (T / mean**2) * sd / math.sqrt(len(vals))
            res.status = "ok"
        else:
            res.status = "undefined_zero_null_mean"
    else:
        res.status = "ok_raw_only"
    return res


def compute_topology_batch(traces: Mapping[str, Sequence[Sequence[str]]], *,
                           n_samples: int = DEFAULT_SAMPLES, seed: int = 0,
                           mode: str = "pool", backend: str = "julia",
                           workers: int | None = None) -> dict[str, TopologyResult]:
    """Raw T, null samples and T̄ for many traces (keys = stable trace ids).

    ``traces`` maps trace id -> list of word sets (already preprocessed/truncated).
    An empty filtration (no sentences) gets status ``empty_trace`` and no scores.
    """
    if mode not in NULL_MODES:
        raise ValueError(mode)
    jobs: dict[str, list[list[int]]] = {}
    seeds: dict[str, int] = {}
    for tid, sets in traces.items():
        if len(sets) == 0:
            continue
        enc = encode_sets(sets)
        jobs[f"{tid}\x1forig"] = enc
        s = derive_seed(seed, tid)
        seeds[tid] = s
        rng = np.random.default_rng(s)
        for k in range(n_samples):
            jobs[f"{tid}\x1f{k}"] = shuffled_filtration(enc, rng, mode)
    safe = {k.replace("\x1f", "#"): v for k, v in jobs.items()}
    if backend == "julia":
        raw = julia_h1_batch(safe, workers=workers)
    elif backend == "reference":
        raw = {k: reference_h1(v) for k, v in safe.items()}
    else:
        raise ValueError(backend)
    out: dict[str, TopologyResult] = {}
    for tid, sets in traces.items():
        if len(sets) == 0:
            out[tid] = TopologyResult(n_steps=0, raw_total_persistence=None, status="empty_trace",
                                      null_mode=mode, topology_seed=seed)
            continue
        orig = raw[f"{tid}#orig"]
        null = [raw[f"{tid}#{k}"] for k in range(n_samples)]
        res = _finish(len(sets), orig, null, null_mode=mode, topology_seed=seed,
                      derived_seed=seeds[tid])
        # Per-trace runtime: sum of PH times for this trace (excludes process startup).
        res.runtime_seconds = sum((r.seconds or 0.0) for r in [orig, *null])
        out[tid] = res
    return out


def compute_topology(sets: Sequence[Sequence[str]], *, trace_id: str = "trace",
                     n_samples: int = DEFAULT_SAMPLES, seed: int = 0, mode: str = "pool",
                     backend: str = "julia") -> TopologyResult:
    return compute_topology_batch({trace_id: sets}, n_samples=n_samples, seed=seed, mode=mode,
                                  backend=backend)[trace_id]
