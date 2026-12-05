# Compute requirements and cost estimates (2026-12-04)

All costs are **estimates for planning**; nothing has been purchased or launched.

## What runs where

| component | this Mac (M4, 24 GB) | needs |
|---|---|---|
| topology (Julia PH + 200 shuffles) | ✅ ~0.1 s per 100-sentence trace; longer traces scale superlinearly (paper: up to ~0.07 s per PH call on long AIME traces) | CPU only |
| statistics, figures | ✅ | CPU only |
| Lean comparator, **official** (sandboxed) | ❌ bubblewrap is Linux-only | Linux x86-64/arm64, user namespaces, ~40 GB disk, 8–16 GB RAM per concurrent check |
| Lean comparator, dev (unsandboxed, macOS `sandbox-exec`) | ✅ for development only | — |
| model inference | ⚠️ only small models, slowly | API key or GPU |

## Lean environment footprint (measured)

Pinned workspace dependencies (`lake update` of a generated workspace, config `latest`):
CFSG ≈ 18 GB (incl. 9 GB git history), Stacks 1.3 GB, Mathlib sources + build cache ≈ 5–6 GB,
plus TauCeti/batteries/etc. **≈ 33 GB+ total**, once, shared read-only by all attempt workspaces.
Per-attempt verification: seconds to minutes (Mathlib import dominates).

## Inference options

Reasoning traces for Lean problems are long: assume ~15–40k output tokens per attempt
(max_new_tokens 60,000, matching the authors' Exp-3 records: 60,000 for 1,380 of 1,440 traces,
36,960 for the rest. At 32,768, 12/30 Qwen3.6-27B and 7/30 Nemotron 3 Ultra Exp-3 traces would
have been cut off.)

**A. Hosted API exposing reasoning (recommended for B0/B1).** OpenRouter returns
`message.reasoning` for open-weight thinking models (the authors' Exp-3 traces were collected this
way). Example price (Qwen3.6-27B, OpenRouter listing on 2026-12-04): $0.25/M input, $2.00/M output.
With the 60k cap, B0's worst case (every attempt hits the cap) is ≈ $7.

| run | attempts | output tokens (assume 30k) | est. cost @ $2/M |
|---|---|---|---|
| B0 capability check | 56 | 1.7 M | **≈ $3–5** |
| B1 pilot (2 models × 20 problems × 8) | 320 | 9.6 M | **≈ $20–40** |
| C main (2–3 models × 40 problems × 16) | 1,280–1,920 | 38–58 M | **≈ $80–200** |

Caveats: providers may route to different quantisations and may ignore `seed`; pin providers
(`provider: {order: [...], allow_fallbacks: false}` in `extra_body`) and record the provider
returned in each response. Larger models (DeepSeek V4 Pro, Kimi K3) cost several × more.

**A′. Free hosted models (chosen for B0, 2026-12-04).** OpenRouter's free variants of open-weight
models cost nothing but allow 50 requests/day (20/min) until $10 of credit has ever been bought.
Nemotron 3 Ultra (550B-A55B, open weights) is the strongest; in the authors' Exp-3 records it
returned full raw reasoning (`reasoning.text`, 2.7 chars per billed reasoning token vs Qwen's
2.4) with median 13.5k reasoning tokens (~half of Qwen3.6-27B). Config:
`configs/pilot_b0_nemotron_free.yaml` (56 requests → two days). No free provider offers Qwen
with long traces: Groq's free Qwen3.8-27B rejects requests above ~8k tokens per minute.

**B. vLLM on a Linux GPU (best reproducibility; e.g. Vanderbilt ACCRE).** Our
`openai_compat` backend talks to `vllm serve`. Approximate memory (weights only, bf16):
8B ≈ 16 GB, 14B ≈ 28 GB, 27–32B ≈ 55–64 GB (1×H100/A100-80GB; KV cache for 60k-token traces needs
headroom → 1×80 GB tight, 2×80 GB comfortable), 30B-A3B MoE ≈ 60 GB. Throughput with batching on
1×H100 for a ~30B dense model: on the order of 1–3k output tokens/s aggregate → the B1 pilot
(~10 M tokens) ≈ 1–3 GPU-hours. Cloud H100 ≈ $2–4/hour if bought.

**C. Local on this Mac.** `mlx_lm.server` (OpenAI-compatible) can run ≤ 14B 4-bit models; at
~20–30 tok/s an 8B model needs ~20–30 min per 30k-token attempt (B1 ≈ 100+ hours). Useful only
for testing real trace parsing, not for experiments; 8B models are also unlikely to solve
non-trivial Lean FRO problems.

## Recommended initial model

For B0: **Qwen3.6-27B (thinking)** via an API that returns reasoning — open weights (Apache-2.0),
same family Dr. Kapulkin suggested, cheap, also re-hostable on vLLM later for exact
reproducibility. In parallel, consider one Lean-specialised prover with natural-language CoT
(OProver-32B / Pythagoras-Prover-32B — need to check availability and whether their reasoning is
natural language) as the "realistic chance of success" candidate. Final choice after B0.
