"""Build comparator workspaces for miniF2F (see cits.benchmarks.minif2f for details).

  uv run python scripts/build_minif2f.py   # -> data/processed/minif2f_deepmind
"""
from cits.benchmarks.minif2f import main

if __name__ == "__main__":
    main()
