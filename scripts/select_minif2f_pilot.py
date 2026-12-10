"""Pre-specified selection of miniF2F pilot problems (fixed before any model output is seen).

Pool: validation split; statement, Submission template and Solution bridge elaborate at the
pinned toolchain (statement_check.json); no upstream TODO comment saying the formal statement
may differ from the problem. The test split is kept untouched for later confirmatory runs.
Sample: stratified by source category (mathd_algebra, mathd_numbertheory, amc12, aime, imo,
custom) with allocation proportional to category size (largest remainder), uniformly at random
within each category, with a fixed seed.

  uv run python scripts/select_minif2f_pilot.py --n 20 --seed 20261209
"""

from __future__ import annotations

import argparse
import json
import random
import tomllib
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bench", type=Path, default=ROOT / "data/processed/minif2f_deepmind")
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--seed", type=int, default=20261209)
    a = ap.parse_args()
    meta = json.loads((a.bench / "benchmark.json").read_text())
    check = json.loads((a.bench / "statement_check.json").read_text())["results"]
    pool: dict[str, list[str]] = defaultdict(list)
    excluded = []
    for p in meta["problems"]:
        if p["split"] != "valid":
            continue
        notes = tomllib.loads((a.bench / "manifests/problems" / f"{p['id']}.toml").read_text())["notes"]
        if not check[p["id"]]["ok"]:
            excluded.append((p["id"], "does not elaborate")); continue
        if "TODO" in notes:
            excluded.append((p["id"], "upstream TODO: " + notes.replace("\n", " ")[:80])); continue
        pool[p["category"]].append(p["id"])
    total = sum(len(v) for v in pool.values())
    quota = {c: a.n * len(v) / total for c, v in pool.items()}
    alloc = {c: int(q) for c, q in quota.items()}
    for c in sorted(quota, key=lambda c: (-(quota[c] - alloc[c]), c))[: a.n - sum(alloc.values())]:
        alloc[c] += 1
    rng = random.Random(a.seed)
    chosen = []
    for c in sorted(pool):
        chosen += [(c, pid) for pid in rng.sample(sorted(pool[c]), alloc[c])]
    print(f"pool {total} problems; excluded {len(excluded)}:")
    for e in excluded:
        print("  ", *e)
    print("allocation:", {c: f"{alloc[c]}/{len(pool[c])}" for c in sorted(pool)})
    for c, pid in chosen:
        print(f"    - {pid:45s} # {c}")
    out = {"seed": a.seed, "n": a.n, "pool_size": total, "allocation": alloc, "excluded": excluded,
           "problems": [pid for _, pid in chosen]}
    (a.bench / f"pilot_selection_seed{a.seed}_n{a.n}.json").write_text(json.dumps(out, indent=2) + "\n")


if __name__ == "__main__":
    main()
