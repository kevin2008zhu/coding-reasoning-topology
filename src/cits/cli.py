"""Command-line entry point:  uv run cits <command> ...

  cits run        CONFIG            all stages (generate, verify, topology, assemble)
  cits generate   CONFIG [--force] [--limit N]
  cits reparse    CONFIG            re-derive reasoning/answer/Lean from saved raw responses
  cits verify     CONFIG [--force]
  cits topology   CONFIG [--force]
  cits assemble   CONFIG
  cits analyze    CONFIG [--allow-fixtures]   primary statistics + figures from dataset.csv
"""
from __future__ import annotations

import argparse
import json
import logging
import os
from pathlib import Path

from .experiments.config import ExperimentConfig
from .experiments.runner import Runner


ROOT = Path(__file__).resolve().parents[2]


def load_dotenv(path: Path) -> list[str]:
    """Set variables from a KEY=VALUE file without overriding the real environment.

    Used for API keys kept in the git-ignored ``.env``. Returns the names loaded (never values).
    The Lean verifier strips *KEY*/*TOKEN*/*SECRET* variables before running submitted code.
    """
    loaded = []
    if not path.is_file():
        return loaded
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.removeprefix("export ").strip()
        v = v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v
            loaded.append(k)
    return loaded


def main(argv=None):
    ap = argparse.ArgumentParser(prog="cits")
    ap.add_argument("command", choices=["run", "generate", "reparse", "verify", "topology", "assemble", "analyze"])
    ap.add_argument("config")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--limit", type=int, default=None,
                    help="generate: send at most this many new requests (probe runs, free-tier daily caps)")
    ap.add_argument("--allow-fixtures", action="store_true",
                    help="analyse fixture records (pipeline testing only; never for results)")
    ap.add_argument("--allow-dev-verification", action="store_true",
                    help="include outcomes from the unsandboxed macOS dev verifier (never for confirmatory results)")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO if a.verbose else logging.WARNING,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    loaded = load_dotenv(ROOT / ".env")
    if loaded:
        logging.getLogger("cits").info("loaded from .env: %s", ", ".join(loaded))
    cfg = ExperimentConfig.load(a.config)
    r = Runner(cfg)
    if a.command == "run":
        df = r.run_all()
        print(f"assembled {len(df)} attempts -> {cfg.output_dir / 'dataset.csv'}")
    elif a.command == "generate":
        r.generate(force=a.force, limit=a.limit)
    elif a.command == "reparse":
        r.reparse()
    elif a.command == "verify":
        r.verify(force=a.force)
    elif a.command == "topology":
        r.topology(force=a.force)
    elif a.command == "assemble":
        df = r.assemble()
        print(f"assembled {len(df)} attempts -> {cfg.output_dir / 'dataset.csv'}")
    elif a.command == "analyze":
        from .analysis.report import analyze_run
        rep = analyze_run(cfg.output_dir, allow_fixtures=a.allow_fixtures,
                          allow_dev_verification=a.allow_dev_verification)
        print(json.dumps(rep, indent=1, default=str))


if __name__ == "__main__":
    main()
