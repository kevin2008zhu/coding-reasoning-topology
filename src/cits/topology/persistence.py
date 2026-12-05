"""H1 persistence of co-occurrence filtrations and total persistence.

Two independent backends compute the same object:

* ``julia`` (primary): the authors' optimised implementation
  (third_party/Co-occurrence-reasoning-topology/cooccurrence_ph.jl, unmodified), driven in
  batch through ``ph_batch.jl``. This is the authoritative computation.
* ``reference``: a deliberately naive pure-Python implementation written for this project
  from the mathematical definition (Kapulkin & Kershaw, Appendix A.1): build every simplex of
  dimension <= 2, give it the index of the first sentence containing all its vertices, and
  run the standard Z/2 column reduction. It exists only to cross-check the Julia code on
  small inputs; it is far too slow for production use.

Conventions (matching upstream and the paper):
  * steps (sentences) are numbered from 1; an empty set still occupies a step;
  * an interval that never dies is assigned death = m + 1, where m = number of steps
    ("if a hole is still present at the last step in the filtration, we view it as dying
    at the last step + 1");
  * total persistence T = sum over H1 intervals of (death - birth).
"""

from __future__ import annotations

import itertools
import os
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[3]
PH_BATCH_JL = Path(__file__).resolve().parent / "ph_batch.jl"
UPSTREAM_JL = REPO_ROOT / "third_party" / "Co-occurrence-reasoning-topology" / "cooccurrence_ph.jl"

Interval = tuple[int, int | None]  # (birth, death); death None = essential


@dataclass(frozen=True)
class H1Result:
    n_steps: int
    intervals: tuple[Interval, ...]
    seconds: float | None = None

    @property
    def total_persistence(self) -> int:
        return total_persistence(self.intervals, self.n_steps)

    @property
    def n_essential(self) -> int:
        return sum(1 for _, d in self.intervals if d is None)


def total_persistence(intervals: Iterable[Interval], n_steps: int) -> int:
    """Sum of H1 lifetimes; essential classes die at n_steps + 1 (paper convention)."""
    total = 0
    for b, d in intervals:
        death = n_steps + 1 if d is None else d
        if death < b:
            raise ValueError(f"interval with death before birth: {(b, d)}")
        total += death - b
    return total


# --------------------------------------------------------------------------------------
# Encoding of sets to integer vertex ids
# --------------------------------------------------------------------------------------

def encode_sets(sets: Sequence[Iterable[str]]) -> list[list[int]]:
    """Map arbitrary hashable labels to 1-based integer ids (sorted by label, as upstream does).

    Upstream relabels vertices by sorted label internally; relabelling here is only for the
    wire format, and the persistence diagram does not depend on vertex labels except through
    upstream's deterministic tie-breaking, which uses label order. Sorting labels here keeps
    the induced order identical to passing the strings directly to upstream.
    """
    labels = sorted({w for s in sets for w in s})
    index = {w: i + 1 for i, w in enumerate(labels)}
    return [sorted({index[w] for w in s}) for s in sets]


# --------------------------------------------------------------------------------------
# Julia backend (upstream implementation)
# --------------------------------------------------------------------------------------

def find_julia() -> str | None:
    env = os.environ.get("CITS_JULIA")
    if env:
        return env
    local = sorted((REPO_ROOT / ".tools").glob("julia-*/bin/julia"))
    if local:
        return str(local[-1])
    return shutil.which("julia")


class JuliaUnavailable(RuntimeError):
    pass


def julia_h1_batch(jobs: Mapping[str, Sequence[Sequence[int]]], *, julia: str | None = None,
                   timeout: float | None = None, chunk_size: int = 4000,
                   workers: int | None = None) -> dict[str, H1Result]:
    """Run upstream ``cooccurrence_persistence`` on many integer-labelled filtrations.

    Jobs are split into chunks; each chunk runs in its own Julia process (startup and
    compilation cost a few seconds per process), and up to ``workers`` processes run in
    parallel. Results do not depend on chunking or parallelism.
    """
    if len(jobs) <= chunk_size:
        return _julia_h1_chunk(jobs, julia=julia, timeout=timeout)
    from concurrent.futures import ThreadPoolExecutor
    items = list(jobs.items())
    chunks = [dict(items[i:i + chunk_size]) for i in range(0, len(items), chunk_size)]
    workers = workers or max(1, min(len(chunks), (os.cpu_count() or 2) - 1))
    out: dict[str, H1Result] = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for part in pool.map(lambda c: _julia_h1_chunk(c, julia=julia, timeout=timeout), chunks):
            out.update(part)
    return out


def _julia_h1_chunk(jobs: Mapping[str, Sequence[Sequence[int]]], *, julia: str | None = None,
                    timeout: float | None = None) -> dict[str, H1Result]:
    julia = julia or find_julia()
    if not julia:
        raise JuliaUnavailable("Julia not found; set CITS_JULIA or install into .tools/")
    if not jobs:
        return {}
    lines = []
    for job_id, sets in jobs.items():
        if "\t" in job_id or "\n" in job_id:
            raise ValueError(f"invalid job id {job_id!r}")
        if len(sets) == 0:
            raise ValueError(f"job {job_id}: a filtration needs at least one step")
        enc = "|".join(",".join(str(int(v)) for v in sorted(set(s))) for s in sets)
        lines.append(f"{job_id}\t{enc}")
    payload = "\n".join(lines) + "\n"
    proc = subprocess.run(
        [julia, "--startup-file=no", "--history-file=no", "-O2", str(PH_BATCH_JL)],
        input=payload, capture_output=True, text=True, timeout=timeout,
        env={**os.environ, "CITS_UPSTREAM_JL": str(UPSTREAM_JL)},
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Julia PH batch failed (exit {proc.returncode}):\n{proc.stderr[-4000:]}")
    out: dict[str, H1Result] = {}
    done = None
    for line in proc.stdout.splitlines():
        if line.startswith("DONE\t"):
            done = int(line.split("\t")[1])
            continue
        parts = line.split("\t")
        job_id, m, secs = parts[0], int(parts[1]), float(parts[2])
        ivs: list[Interval] = []
        if len(parts) > 3 and parts[3].strip():
            for tok in parts[3].split(" "):
                b, d = tok.split(":")
                ivs.append((int(b), None if int(d) == -1 else int(d)))
        out[job_id] = H1Result(m, tuple(ivs), secs)
    if done != len(jobs) or len(out) != len(jobs):
        raise RuntimeError(f"Julia PH batch returned {len(out)} results for {len(jobs)} jobs")
    return out


def julia_h1(sets: Sequence[Iterable[str]] | Sequence[Sequence[int]]) -> H1Result:
    """Convenience single-filtration wrapper (slow: one Julia start per call)."""
    return julia_h1_batch({"job": encode_sets(sets)})["job"]


# --------------------------------------------------------------------------------------
# Naive reference backend (independent implementation, for validation only)
# --------------------------------------------------------------------------------------

def reference_h1(sets: Sequence[Iterable]) -> H1Result:
    """Naive H1 persistence over Z/2 of the co-occurrence filtration K_t = K_{t-1} ∪ Δ(S_t).

    Builds all vertices, edges and triangles with filtration value = first step whose set
    contains them, orders simplices by (value, dimension, vertices), and performs the
    standard column reduction. Exponential in sentence size only up to C(n, 3).
    """
    t0 = time.perf_counter()
    m = len(sets)
    birth: dict[tuple, int] = {}
    for t, s in enumerate(sets, start=1):
        verts = sorted(set(s))
        for k in (1, 2, 3):
            for simplex in itertools.combinations(verts, k):
                if simplex not in birth:
                    birth[simplex] = t
    order = sorted(birth, key=lambda sx: (birth[sx], len(sx), sx))
    pos = {sx: i for i, sx in enumerate(order)}

    def boundary(sx: tuple) -> set[int]:
        if len(sx) == 1:
            return set()
        return {pos[sx[:i] + sx[i + 1:]] for i in range(len(sx))}

    pivot_owner: dict[int, int] = {}   # low row -> column index
    reduced: dict[int, set[int]] = {}
    negative: set[int] = set()         # simplices whose reduced column is non-zero
    paired_rows: set[int] = set()
    intervals: list[Interval] = []
    for j, sx in enumerate(order):
        col = boundary(sx)
        while col:
            low = max(col)
            other = pivot_owner.get(low)
            if other is None:
                break
            col ^= reduced[other]
        if col:
            low = max(col)
            pivot_owner[low] = j
            reduced[j] = col
            negative.add(j)
            paired_rows.add(low)
            if len(order[low]) == 2:  # an edge (H1 class) killed by a triangle
                b, d = birth[order[low]], birth[sx]
                if d > b:
                    intervals.append((b, d))
    for j, sx in enumerate(order):
        if len(sx) == 2 and j not in negative and j not in paired_rows:
            intervals.append((birth[sx], None))
    intervals.sort(key=lambda iv: (iv[0], iv[1] if iv[1] is not None else 10**18))
    return H1Result(m, tuple(intervals), time.perf_counter() - t0)


def diagrams_equal(a: H1Result, b: H1Result) -> bool:
    key = lambda iv: (iv[0], -1 if iv[1] is None else iv[1])
    return a.n_steps == b.n_steps and sorted(a.intervals, key=key) == sorted(b.intervals, key=key)
