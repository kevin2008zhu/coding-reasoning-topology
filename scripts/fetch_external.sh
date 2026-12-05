#!/usr/bin/env bash
# Fetch pinned external sources used for validation into data/external/ (gitignored).
#   - Kapulkin–Kershaw upstream repo (code + experimental results incl. raw reasoning traces)
#   - Lean FRO lean-eval benchmark repo
# Pins are recorded in docs/findings.md and configs/pins.yaml.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
EXT="$ROOT/data/external"
mkdir -p "$EXT"

clone_pinned () {  # url dir commit
  local url="$1" dir="$2" commit="$3"
  if [ ! -d "$EXT/$dir/.git" ]; then
    git clone --quiet --filter=blob:none "$url" "$EXT/$dir"
  fi
  git -C "$EXT/$dir" fetch --quiet origin "$commit" 2>/dev/null || git -C "$EXT/$dir" fetch --quiet origin
  git -C "$EXT/$dir" -c advice.detachedHead=false checkout --quiet "$commit"
  echo "$dir @ $(git -C "$EXT/$dir" rev-parse HEAD)"
}

clone_pinned https://github.com/nkershaw01/Co-occurrence-reasoning-topology.git \
  Co-occurrence-reasoning-topology b8d6983d90d6762a1b36a551e19fe3b6c1762073
clone_pinned https://github.com/leanprover/lean-eval.git \
  lean-eval 800441abfa4fe5799d6a72db5cc19275aff61250
