#!/usr/bin/env bash
# Prepare the shared, read-only Lean dependency workspace used by the verifier.
# Requires elan (https://github.com/leanprover/elan). Downloads ~33 GB (CFSG, Stacks, Mathlib cache...).
# On Linux, also install bubblewrap 0.12.0 for OFFICIAL comparator runs:
#   export COMPARATOR_BWRAP="$(bash data/external/lean-eval/scripts/install_bwrap.sh "$PWD/.tools/bubblewrap")"
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export PATH="$HOME/.elan/bin:$PATH"
BASE="$ROOT/data/lean/base_latest"
SRC="$ROOT/data/external/lean-eval/generated/two_plus_two"
TOOLCHAIN="$(cat "$SRC/lean-toolchain")"
elan toolchain install "$TOOLCHAIN"
if [ ! -f "$BASE/lake-manifest.json" ]; then
  rm -rf "$BASE"; cp -R "$SRC" "$BASE"
  (cd "$BASE" && lake update)          # resolves pinned deps; Mathlib's hook fetches its build cache
fi
(cd "$BASE" && lake exe cache get)     # idempotent: ensure Mathlib oleans are present
# Warm one-time build artefacts (e.g. ProofWidgets' widget lock hash) so that attempt workspaces can
# use the shared packages read-only. Builds only the trusted Challenge of the starter problem.
(cd "$BASE" && lake build Challenge)
# Note: "cfsg: repository has local changes" (two binary certificate files) is a benign checkout artefact.
echo "base workspace ready: $BASE"
echo "check: uv run pytest -q tests/test_lean_verifier.py"
