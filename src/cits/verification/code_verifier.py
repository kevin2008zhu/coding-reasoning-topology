"""Sandboxed grading of Python solutions to LiveCodeBench problems.

Grading semantics are LiveCodeBench's own (vendored ``third_party/livecodebench/testing_util.py``,
unmodified): 6 s per test, stop at the first failure, a global time limit of
(timeout + 1) x n_tests + 5 s, and a solution is accepted only if every public and private test
passes. LiveCodeBench runs model code in-process; here it runs in a separate interpreter confined
by macOS ``sandbox-exec``:

  * no network; no process creation (fork/exec) apart from the interpreter itself;
  * writes only inside the attempt's work directory; no reads of credential locations
    (~/.ssh, ~/.aws, ~/.gnupg, ~/.config, Keychains, ~/.netrc, the project's .env, ...) or of the
    project's data/ directory (benchmark tests, other runs) outside the work directory; the
    harness deletes the copied tests file before any solution code runs;
  * a minimal environment (no API keys), CPU-time limit, and a resident-memory cap enforced by
    polling (macOS does not enforce RLIMIT_AS). The memory cap is our addition: LiveCodeBench
    sets none. A solution killed for memory counts as failed (``memory_limit``). The cap is a
    safety net against runaway memory, not an exact limit: a spike shorter than the 0.1 s poll
    interval can pass unnoticed.

Outcomes (``verification_status``): accepted; rejected (``failed_step`` = wrong_answer,
time_limit_exceeded, runtime_error, global_timeout, memory_limit, crashed_without_result);
infrastructure_error (the harness itself failed before running the solution; solved = None).
Mode ``sandbox_exec`` (macOS). Linux needs another sandbox (e.g. bubblewrap): not implemented.
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from .lean_verifier import VerificationResult

ROOT = Path(__file__).resolve().parents[3]
VENDORED = ROOT / "third_party" / "livecodebench"
HARNESS = Path(__file__).resolve().parent / "lcb_harness.py"
DEFAULT_WORK = ROOT / "data" / "code_workspaces"
LCB_CODES = {-1: "global_timeout", -2: "wrong_answer", -3: "time_limit_exceeded", -4: "runtime_error"}


@dataclass
class CodeVerificationResult(VerificationResult):
    n_tests: int | None = None
    n_tests_passed: int | None = None


def _rss_bytes(pid: int) -> int:
    try:
        out = subprocess.run(["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
        return int(out) * 1024 if out else 0
    except Exception:
        return 0


class LiveCodeBenchVerifier:
    def __init__(self, benchmark_root: str | Path, mode: str = "auto", timeout_per_test_s: int = 6,
                 memory_gb: float = 4.0, work_root: str | Path = DEFAULT_WORK, keep_workspaces: bool = False,
                 python: str | None = None, **_ignored):
        self.bench_root = Path(benchmark_root)
        self.timeout = int(timeout_per_test_s)
        self.memory_bytes = int(memory_gb * 2**30)
        self.work_root = Path(work_root)
        self.keep = keep_workspaces
        self.python = python or sys.executable
        if mode == "auto":
            mode = "sandbox_exec" if platform.system() == "Darwin" else "unsupported"
        if mode != "sandbox_exec":
            raise RuntimeError("code verification is implemented only with macOS sandbox-exec (mode 'sandbox_exec')")
        self.mode = mode

    # -------------------------------------------------------------- sandbox
    def _profile(self, work: Path) -> str:
        home = str(Path.home())
        pys = sorted({self.python, os.path.realpath(self.python)})
        allow_exec = " ".join(f'(literal "{p}")' for p in pys)
        secrets = " ".join(f'(subpath "{home}/{d}")' for d in
                           (".ssh", ".aws", ".gnupg", ".config", "Library/Keychains", ".claude", ".docker", ".kube"))
        files = " ".join(f'(literal "{p}")' for p in
                         (f"{home}/.netrc", f"{home}/.git-credentials", f"{home}/.pypirc", str(ROOT / ".env")))
        w = work.resolve()
        return f"""(version 1)
(allow default)
(deny network*)
(deny process-fork)
(deny process-exec)
(allow process-exec {allow_exec})
(deny file-write*)
(allow file-write* (subpath "{w}") (subpath "{work}") (literal "/dev/null") (literal "/dev/zero") (regex #"^/dev/fd/") (regex #"^/dev/tty"))
(deny file-read* {secrets} {files})
(deny file-read* (subpath "{ROOT / 'data'}"))
(allow file-read* (subpath "{w}") (subpath "{work}"))
"""

    def _env(self, work: Path) -> dict[str, str]:
        return {"PATH": "/usr/bin:/bin", "HOME": str(work), "TMPDIR": str(work / "tmp"), "LANG": "C.UTF-8",
                "PYTHONHASHSEED": "0", "OMP_NUM_THREADS": "1"}

    # -------------------------------------------------------------- verify
    def verify(self, problem_id: str, submission: str, attempt_dir: Path | None = None,
               attempt_key: str | None = None) -> CodeVerificationResult:
        attempt_key = attempt_key or (attempt_dir.name if attempt_dir else f"{problem_id}_{int(time.time() * 1e6)}")
        log_path = (attempt_dir / "verification.log") if attempt_dir else (self.work_root / f"{attempt_key}.log")
        log_path.parent.mkdir(parents=True, exist_ok=True)
        tests = json.loads((self.bench_root / "tests" / f"{problem_id}.json").read_text())
        n = len(tests["inputs"])
        work = self.work_root / attempt_key
        if work.exists():
            shutil.rmtree(work)
        (work / "tmp").mkdir(parents=True)
        (work / "solution.py").write_text(submission)
        (work / "tests.json").write_text(json.dumps(tests))
        (work / "job.json").write_text(json.dumps({"timeout": self.timeout}))
        (work / "sandbox.sb").write_text(self._profile(work))
        global_limit = (self.timeout + 1) * n + 5            # LiveCodeBench check_correctness
        cmd = ["/usr/bin/sandbox-exec", "-f", str(work / "sandbox.sb"), self.python, "-I", "-B", str(HARNESS),
               str(work.resolve()), str(VENDORED)]

        def limits():
            import resource
            cpu = global_limit + 10
            resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu))
            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

        t0 = time.perf_counter()
        p = subprocess.Popen(cmd, cwd=work, env=self._env(work), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True, start_new_session=True, preexec_fn=limits)
        peak = {"rss": 0, "killed_for_memory": False}

        def watch():
            while p.poll() is None:
                rss = _rss_bytes(p.pid)
                peak["rss"] = max(peak["rss"], rss)
                if rss > self.memory_bytes:
                    peak["killed_for_memory"] = True
                    os.killpg(p.pid, signal.SIGKILL)
                    return
                time.sleep(0.1)

        threading.Thread(target=watch, daemon=True).start()
        timed_out = False
        try:
            out, err = p.communicate(timeout=global_limit)
        except subprocess.TimeoutExpired:
            timed_out = True
            os.killpg(p.pid, signal.SIGKILL)
            out, err = p.communicate()
        secs = time.perf_counter() - t0
        started = (work / "started").exists()
        result = None
        if (work / "result.json").exists():
            try:
                result = json.loads((work / "result.json").read_text() or "null")
            except json.JSONDecodeError:
                result = None

        n_passed = None
        if peak["killed_for_memory"]:
            status, solved, step, summary = "rejected", False, "memory_limit", f"resident memory > {self.memory_bytes} B"
        elif timed_out:
            status, solved, step, summary = "rejected", False, "global_timeout", f"exceeded {global_limit}s for {n} tests"
        elif not started:
            status, solved, step, summary = "infrastructure_error", None, None, (err or "")[-1500:]
        elif result is None:
            status, solved, step, summary = ("rejected", False, "crashed_without_result",
                                             f"exit {p.returncode}; {(err or '')[-1000:]}")
        else:
            res = result["results"]
            n_passed = sum(1 for r in res if r is True)
            if len(res) == n and n_passed == n:
                status, solved, step, summary = "accepted", True, None, None
            else:
                bad = next((r for r in res if r is not True), None)
                code = result["metadata"].get("error_code")
                if code is not None and str(code).lstrip("-").isdigit():
                    step = LCB_CODES.get(int(code), f"error_code_{code}")
                elif bad is False:            # call-based grading records a wrong answer as False
                    step = "wrong_answer"
                elif isinstance(bad, int):
                    step = LCB_CODES.get(bad, f"error_code_{bad}")
                else:
                    step = "incomplete_results"
                status, solved = "rejected", False
                summary = json.dumps(result["metadata"])[:1500]
        with log_path.open("w") as f:
            f.write(f"$ {' '.join(cmd)}\n# mode={self.mode} tests={n} per_test_timeout={self.timeout}s "
                    f"global_limit={global_limit}s runtime={secs:.1f}s exit={p.returncode} peak_rss={peak['rss']}\n")
            f.write(f"# status={status} failed_step={step} passed={n_passed}/{n}\n\n")
            f.write("--- result.json ---\n" + json.dumps(result, indent=1)[:20000] + "\n")
            f.write("--- stdout (tail) ---\n" + (out or "")[-5000:] + "\n--- stderr (tail) ---\n" + (err or "")[-5000:])
        if not self.keep:
            shutil.rmtree(work, ignore_errors=True)
        return CodeVerificationResult(
            verification_mode=self.mode, verification_status=status, solved=solved,
            verification_exit_code=p.returncode, verification_runtime_seconds=secs, precheck_flags=[],
            comparator_report=None, failure_summary=summary, toolchain=f"python {platform.python_version()}",
            comparator_steps=None, failed_step=step, n_tests=n, n_tests_passed=n_passed)
