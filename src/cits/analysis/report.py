"""Analysis entry point for one run directory: statistics (JSON) + figures (PNG)."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from . import figures
from .prediction import cross_validated, within_group_ranking_auc
from .statistical_tests import analysis_frame, group_differences, primary_report


def analyze_run(run_dir: Path, allow_fixtures: bool = False, out_dir: Path | None = None,
                allow_dev_verification: bool = False) -> dict:
    run_dir = Path(run_dir)
    out_dir = Path(out_dir or run_dir / "analysis")
    out_dir.mkdir(parents=True, exist_ok=True)
    df = pd.read_csv(run_dir / "dataset.csv")
    report = {
        "run_dir": str(run_dir),
        "is_fixture_data": bool(df.get("is_fixture", pd.Series([False])).fillna(False).astype(bool).any()),
        "status_counts": {c: df[c].value_counts(dropna=False).to_dict() for c in
                          ("generation_status", "reasoning_status", "lean_status", "code_status", "verification_status",
                           "topology_status")
                          if c in df},
    }
    report["primary"] = primary_report(df, allow_fixtures=allow_fixtures, allow_dev_verification=allow_dev_verification)
    report["verification_modes"] = df.get("verification_mode", pd.Series(dtype=object)).value_counts(dropna=False).to_dict()
    d = analysis_frame(df, allow_fixtures=allow_fixtures, allow_dev_verification=allow_dev_verification)
    gd, _ = group_differences(d)
    gd.to_csv(out_dir / "group_differences.csv", index=False)
    report["prediction"] = cross_validated(d).to_dict("records")
    report["within_group_ranking"] = within_group_ranking_auc(d)
    figures.outcome_distribution(df, out_dir / "fig_outcome_distribution.png")
    figures.within_group_differences(gd, out_dir / "fig_within_group_differences.png")
    figures.persistence_vs_length(df, out_dir / "fig_persistence_vs_length.png")
    figures.success_by_model(df, out_dir / "fig_success_by_model.png")
    (out_dir / "report.json").write_text(json.dumps(report, indent=1, default=str))
    return report
