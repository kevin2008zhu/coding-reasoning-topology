# Vendored from LiveCodeBench (MIT)

`testing_util.py` is copied **unmodified** from
<https://github.com/LiveCodeBench/LiveCodeBench> at commit
`28fef95ea8c9f7a547c8329f2cd3d32b92c1fa24` (`lcb_runner/evaluation/testing_util.py`).
It defines LiveCodeBench's grading semantics: stdin programs and LeetCode-style `Solution`
methods, 6 s per-test timeout, line-wise output comparison with Decimal tolerance, stop at the
first failing test.

LiveCodeBench runs this in-process and warns that `reliability_guard` "is NOT a security
sandbox". We call it only from `src/cits/verification/lcb_harness.py`, inside a separate
interpreter confined by macOS `sandbox-exec` (see `src/cits/verification/code_verifier.py`).
