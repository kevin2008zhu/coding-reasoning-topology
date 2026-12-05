import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cits.topology.persistence import find_julia  # noqa: E402

UPSTREAM_EXP3 = ROOT / "data/external/Co-occurrence-reasoning-topology/experimental_results/3_llm_capability_vs_topology"


def pytest_collection_modifyitems(config, items):
    skip_julia = pytest.mark.skip(reason="Julia runtime not found (set CITS_JULIA or install into .tools/)")
    skip_data = pytest.mark.skip(reason="upstream data missing; run scripts/fetch_external.sh")
    have_julia = find_julia() is not None
    have_data = UPSTREAM_EXP3.exists()
    for item in items:
        if "julia" in item.keywords and not have_julia:
            item.add_marker(skip_julia)
        if "upstream_data" in item.keywords and not have_data:
            item.add_marker(skip_data)
