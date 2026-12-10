"""Build LiveCodeBench problems + decoded tests (see cits.benchmarks.livecodebench).

Downloads are pinned in configs/pins.yaml (livecodebench); fetch them with
  curl -L -o data/external/livecodebench/<file> \
    https://huggingface.co/datasets/livecodebench/code_generation_lite/resolve/<revision>/<file>
then:
  uv run python scripts/build_livecodebench.py test6.jsonl [test5.jsonl ...]
"""
import argparse
from pathlib import Path

import yaml

from cits.benchmarks.livecodebench import DEFAULT_ROOT, ROOT, build

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+", help="file names under data/external/livecodebench/")
    ap.add_argument("--out", type=Path, default=DEFAULT_ROOT)
    a = ap.parse_args()
    pins = yaml.safe_load((ROOT / "configs/pins.yaml").read_text())["livecodebench"]
    info = build([ROOT / "data/external/livecodebench" / f for f in a.files], a.out,
                 revision=pins["revision"], expected_sha256=pins["files_sha256"])
    print(f"built {len(info['problems'])} problems into {a.out}")
