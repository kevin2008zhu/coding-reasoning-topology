"""Grade one Python solution with LiveCodeBench's own testing_util (runs INSIDE the sandbox).

Invoked by cits.verification.code_verifier as
    python -I -B lcb_harness.py <workdir> <vendored_dir>
with <workdir>/job.json ({"timeout": s}), <workdir>/tests.json and <workdir>/solution.py.
Writes <workdir>/started before any solution code runs, then <workdir>/result.json:
    {"results": [...], "metadata": {...}}
where results follow LiveCodeBench: True = passed, -2 wrong answer, -3 time limit, -4 runtime or
compile error; grading stops at the first failing test. Standard library only besides the
vendored module (and the numpy it imports).
"""

import json
import os
import sys


def _plain(x):
    """LiveCodeBench's normalisation of result entries (compute_code_generation_metrics.py)."""
    if hasattr(x, "item") and not isinstance(x, (bool, int)):
        try:
            return _plain(x.item(0) if getattr(x, "ndim", 0) else x.item())
        except Exception:
            return str(x)
    if isinstance(x, bool) or isinstance(x, int):
        return x
    return str(x)


def main() -> None:
    work, vendored = sys.argv[1], sys.argv[2]
    sys.path.insert(0, vendored)
    sys.set_int_max_str_digits(50000)   # as in LiveCodeBench's evaluation entry point
    with open(os.path.join(work, "job.json")) as f:
        job = json.load(f)
    with open(os.path.join(work, "tests.json")) as f:
        tests = json.load(f)
    with open(os.path.join(work, "solution.py")) as f:
        code = f.read()
    # the solution must not be able to read the expected outputs from disk
    os.remove(os.path.join(work, "tests.json"))
    import testing_util  # noqa: E402 - vendored LiveCodeBench module

    # open the result file before the solution runs (reliability_guard disables os functions)
    out = open(os.path.join(work, "result.json"), "w")
    with open(os.path.join(work, "started"), "w") as f:
        f.write("1")
    sample = {"input_output": json.dumps(tests)}
    results, metadata = testing_util.run_test(sample, test=code, debug=False, timeout=int(job["timeout"]))
    out.write(json.dumps({"results": [_plain(r) for r in results],
                          "metadata": {k: str(v) for k, v in (metadata or {}).items()}}))
    out.close()


if __name__ == "__main__":
    main()
