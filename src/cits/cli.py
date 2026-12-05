"""Command-line entry point:  uv run cits <command> ...

  cits run        CONFIG            all stages (generate, verify, topology, assemble)
  cits generate   CONFIG [--force]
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

from .experiments.config import ExperimentConfig
from .experiments.runner import Runner


def main(argv=None):
    ap = argparse.ArgumentParser(prog="cits")
    ap.add_argument("command", choices=["run", "generate", "reparse", "verify", "topology", "assemble", "analyze"])
    ap.add_argument("config")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--allow-fixtures", action="store_true",
                    help="analyse fixture records (pipeline testing only; never for results)")
    ap.add_argument("--allow-dev-verification", action="store_true",
                    help="include outcomes from the unsandboxed macOS dev verifier (never for confirmatory results)")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO if a.verbose else logging.WARNING,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = ExperimentConfig.load(a.config)
    r = Runner(cfg)
    if a.command == "run":
        df = r.run_all()
        print(f"assembled {len(df)} attempts -> {cfg.output_dir / 'dataset.csv'}")
    elif a.command == "generate":
        r.generate(force=a.force)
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
