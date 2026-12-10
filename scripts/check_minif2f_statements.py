"""Check that converted miniF2F statements elaborate at the pinned Lean/Mathlib.

For each split, writes one Lean file containing, per problem: the Challenge statement (with its
docstring, inside `namespace ChallengeCheck`), the Submission template (`sorry`), and the
Solution bridge (`exact Submission.<name> <args>`), then elaborates it once with
`lake env lean` in the shared base workspace. Errors are mapped back to problems by line range.
A problem passes only if all three of its declarations elaborate without errors.

Writes <bench>/statement_check.json: {"toolchain", "mathlib", "results": {id: {"ok", "errors"}}}.

Usage: uv run python scripts/check_minif2f_statements.py [--bench data/processed/minif2f_deepmind]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def strip_header(text: str) -> tuple[list[str], str]:
    """Split a generated file into its `open scoped` header lines and the declaration part."""
    lines = text.splitlines()
    opens = [ln for ln in lines if ln.startswith("open scoped ") and not ln.rstrip().endswith(" in")]
    body = [ln for ln in lines if not ln.startswith("import ") and ln not in opens]
    return opens, "\n".join(body).strip()


def build_batch(bench: Path, ids: list[str]) -> tuple[str, list[tuple[str, int, int]]]:
    parts, spans, header_opens = [], [], None
    line = 1
    for pid in ids:
        g = bench / "generated" / pid
        opens, chal = strip_header((g / "Challenge.lean").read_text())
        header_opens = header_opens or opens
        assert opens == header_opens, f"{pid}: header opens differ within a split"
        _, sub = strip_header((g / "Submission.lean").read_text())
        _, sol = strip_header((g / "Solution.lean").read_text())
        block = (f"-- ==== {pid}\nnamespace ChallengeCheck\n{chal}\nend ChallengeCheck\n\n{sub}\n\n{sol}\n\n")
        n = block.count("\n")
        spans.append((pid, line, line + n - 1))
        parts.append(block)
        line += n
    header = "import Mathlib\n\n" + "\n".join(header_opens or []) + "\n\n"
    shift = header.count("\n")
    return header + "".join(parts), [(p, a + shift, b + shift) for p, a, b in spans]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bench", type=Path, default=ROOT / "data/processed/minif2f_deepmind")
    ap.add_argument("--base", type=Path, default=ROOT / "data/lean/base_latest")
    a = ap.parse_args()
    meta = json.loads((a.bench / "benchmark.json").read_text())
    env = {**os.environ, "PATH": f"{Path.home() / '.elan' / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}"}
    env.pop("LEAN_PATH", None)
    work = a.bench / "statement_check"
    work.mkdir(exist_ok=True)
    results: dict[str, dict] = {}
    for split in ("valid", "test"):
        ids = [p["id"] for p in meta["problems"] if p["split"] == split]
        src, spans = build_batch(a.bench, ids)
        f = work / f"{split}.lean"
        f.write_text(src)
        t0 = time.perf_counter()
        p = subprocess.run(["lake", "env", "lean", str(f.resolve())], cwd=a.base, env=env, capture_output=True,
                           text=True)
        out = p.stdout + p.stderr
        (work / f"{split}.log").write_text(out)
        errs = [(int(m.group(1)), m.group(2)) for m in
                re.finditer(rf"^{re.escape(str(f.resolve()))}:(\d+):\d+: error: (.*)$", out, re.M)]
        for pid, lo, hi in spans:
            mine = [msg for ln, msg in errs if lo <= ln <= hi]
            results[pid] = {"split": split, "ok": not mine, "errors": mine}
        unmapped = [e for e in errs if not any(lo <= e[0] <= hi for _, lo, hi in spans)]
        print(f"{split}: {len(ids)} problems, {sum(results[i]['ok'] for i in ids)} ok, "
              f"{len(errs)} errors ({len(unmapped)} outside any problem), exit {p.returncode}, "
              f"{time.perf_counter() - t0:.0f}s")
    toolchain = (a.bench / "lean-toolchain").read_text().strip()
    (a.bench / "statement_check.json").write_text(json.dumps(
        {"toolchain": toolchain, "base_workspace": str(a.base.relative_to(ROOT)), "results": results},
        indent=2, ensure_ascii=False) + "\n")
    for pid, r in results.items():
        if not r["ok"]:
            print(f"  FAIL {r['split']:5s} {pid}: {r['errors'][0][:150]}")


if __name__ == "__main__":
    main()
