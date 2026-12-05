"""Lean FRO comparator verification of a generated Submission.lean.

Acceptance is decided ONLY by the official comparator (`lake comparator`, bundled with the
pinned Lean toolchain), which checks that every challenge theorem/definition in Solution
matches Challenge exactly, that only permitted axioms are used (so `sorry`, new axioms and
`native_decide` fail), and that the kernel (plus NanoDa, as in the official driver) accepts it.

Workspace construction mirrors the official submission service: a pristine copy of
``generated/<problem_id>/`` with ONLY ``Submission.lean`` replaced by the model output; all
trusted files (Challenge.lean, Solution.lean, config.json, lakefile.toml, WorkspaceTest.lean)
come from the pinned benchmark checkout. Dependencies (.lake/packages) are shared, read-only,
from a prepared base workspace.

Modes
-----
``official`` (Linux only): runs ``lake test`` (the benchmark's trusted driver, which invokes
    ``lake comparator`` with the bubblewrap sandbox and NanoDa). Exit 0 = accepted,
    2 = comparator could not run (infrastructure), other = rejected. Use for all results.
``dev_unsandboxed`` (macOS development only): runs the same ``lake comparator`` checks with
    ``--inadvisably-no-sandbox`` and the same enforced config as the official driver, wrapped in
    macOS ``sandbox-exec`` (no network; writes only to the attempt workspace and its tmp dir).
    Because the comparator's own sandbox is off, a malicious solution could in principle subvert
    the check; results are labelled ``verification_mode = dev_unsandboxed`` and are excluded from
    confirmatory analyses by default. Solutions containing compile-time code execution constructs
    are not built at all in this mode (status ``blocked_dev_safety``, solved = None).
"""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import signal
import subprocess
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_BASE = ROOT / "data" / "lean" / "base_latest"
DEFAULT_WORK = ROOT / "data" / "lean" / "attempt_workspaces"

# Diagnostic flags (never decide acceptance by themselves).
_FLAG_PATTERNS = {
    "sorry": r"\bsorry\b",
    "admit": r"\badmit\b",
    "axiom_decl": r"^\s*(private\s+|protected\s+)?axiom\s",
    "native_decide": r"\bnative_decide\b",
    "ofReduceBool": r"ofReduceBool|ofReduceNat",
    "implemented_by_or_extern": r"@\[\s*(implemented_by|extern)",
    "unsafe": r"\bunsafe\b",
    "debug_option": r"set_option\s+debug\.",
    "missing_namespace_submission": None,  # computed
}
# Constructs that execute code at elaboration/compile time; blocked in dev (unsandboxed) mode.
_DEV_UNSAFE = [r"#eval\b", r"\brun_cmd\b", r"\brun_elab\b", r"\brun_meta\b", r"\bIO\.", r"\binitialize\b",
               r"builtin_initialize", r"@\[\s*(implemented_by|extern|init)", r"\bunsafe\b", r"\bSystem\.",
               r"\belab\b", r"\belab_rules\b", r"\bmacro_rules\b", r"\bsyntax\b.*:=", r"#exit", r"\bimport\s+Lean\b",
               r"\bEvalM\b|\bCoreM\b|\bMetaM\b|\bTermElabM\b|\bCommandElabM\b"]


def precheck_flags(sub: str) -> list[str]:
    code = re.sub(r"/-.*?-/", " ", sub, flags=re.S)
    code = re.sub(r"--[^\n]*", " ", code)
    flags = [k for k, p in _FLAG_PATTERNS.items() if p and re.search(p, code, flags=re.M)]
    if not re.search(r"\bnamespace\s+Submission\b", code):
        flags.append("missing_namespace_submission")
    return flags


def dev_unsafe_constructs(sub: str) -> list[str]:
    code = re.sub(r"/-.*?-/", " ", sub, flags=re.S)
    code = re.sub(r"--[^\n]*", " ", code)
    return [p for p in _DEV_UNSAFE if re.search(p, code)]


@dataclass
class VerificationResult:
    verification_mode: str
    verification_status: str          # accepted | rejected | timeout | infrastructure_error | blocked_dev_safety
    solved: bool | None
    verification_exit_code: int | None
    verification_runtime_seconds: float
    precheck_flags: list[str] = field(default_factory=list)
    comparator_report: dict | list | None = None
    failure_summary: str | None = None
    toolchain: str | None = None
    comparator_steps: dict | None = None   # step -> judgement (dev mode JSON report)
    failed_step: str | None = None          # first failing comparator step, if any

    def as_record(self) -> dict:
        d = asdict(self)
        d["comparator_report"] = None  # kept in the log file, not in the JSONL row
        return d


class LeanEvalVerifier:
    def __init__(self, benchmark_root: str | Path, mode: str = "auto", base_workspace: str | Path = DEFAULT_BASE,
                 work_root: str | Path = DEFAULT_WORK, timeout_s: float = 1800, keep_workspaces: bool = False,
                 cpu_seconds: int | None = None, memory_gb: float | None = 16, elan_home: str | None = None):
        self.bench_root = Path(benchmark_root)
        self.base = Path(base_workspace)
        self.work_root = Path(work_root)
        self.timeout_s = float(timeout_s)
        self.keep = keep_workspaces
        self.cpu_seconds = cpu_seconds
        self.memory_gb = memory_gb
        self.elan_bin = Path(elan_home or Path.home() / ".elan") / "bin"
        if mode == "auto":
            mode = "official" if platform.system() == "Linux" else "dev_unsandboxed"
        if mode not in ("official", "dev_unsandboxed"):
            raise ValueError(mode)
        if mode == "official" and platform.system() != "Linux":
            raise RuntimeError("official comparator mode requires Linux with bubblewrap (see docs/compute_requirements.md)")
        self.mode = mode

    # -------------------------------------------------------------- workspace
    def _env(self, tmp: Path) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if not re.search(r"KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL", k, re.I)}
        env["PATH"] = f"{self.elan_bin}{os.pathsep}{env.get('PATH', '')}"
        env["TMPDIR"] = str(tmp)
        env.pop("LEAN_PATH", None)
        return env

    def prepare_workspace(self, problem_id: str, submission: str, attempt_key: str) -> Path:
        src = self.bench_root / "generated" / problem_id
        if not (src / "Challenge.lean").exists():
            raise FileNotFoundError(src)
        if not (self.base / ".lake" / "packages").is_dir() or not (self.base / "lake-manifest.json").exists():
            raise FileNotFoundError(f"base workspace not prepared: {self.base} (run scripts/setup_lean.sh)")
        ws = self.work_root / attempt_key / "ws"
        if ws.parent.exists():
            shutil.rmtree(ws.parent)
        shutil.copytree(src, ws, ignore=shutil.ignore_patterns(".lake", "lake-manifest.json"))
        (ws / "Submission.lean").write_text(submission)
        manifest = json.loads((self.base / "lake-manifest.json").read_text())
        if "name" in manifest:  # root package name differs per workspace; dependencies are identical
            manifest["name"] = re.search(r'^name\s*=\s*"([^"]+)"', (ws / "lakefile.toml").read_text(), re.M).group(1)
        (ws / "lake-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
        (ws / ".lake").mkdir()
        os.symlink((self.base / ".lake" / "packages").resolve(), ws / ".lake" / "packages")
        (ws.parent / "tmp").mkdir()
        return ws

    # -------------------------------------------------------------- run
    def _run(self, cmd: list[str], ws: Path, log_path: Path) -> tuple[int | None, float, bool, str]:
        tmp = ws.parent / "tmp"
        env = self._env(tmp)
        if self.mode == "dev_unsandboxed":
            home = str(Path.home())
            profile = f"""(version 1)
(allow default)
(deny network*)
(allow network* (local unix-socket))
(deny file-write*)
(allow file-write* (subpath "{ws.parent.resolve()}") (subpath "{ws.parent}") (literal "/dev/null") (literal "/dev/zero") (regex #"^/dev/tty") (regex #"^/dev/fd/") (literal "/dev/dtracehelper"))
(deny file-read* (subpath "{home}/.ssh") (subpath "{home}/.aws") (subpath "{home}/.gnupg") (subpath "{home}/Library/Keychains") (subpath "{home}/.config"))
"""
            (ws.parent / "sandbox.sb").write_text(profile)
            cmd = ["/usr/bin/sandbox-exec", "-f", str(ws.parent / "sandbox.sb"), *cmd]

        def limits():
            import resource
            if self.cpu_seconds:
                resource.setrlimit(resource.RLIMIT_CPU, (self.cpu_seconds, self.cpu_seconds))
            if self.memory_gb and platform.system() == "Linux":
                b = int(self.memory_gb * 2**30)
                resource.setrlimit(resource.RLIMIT_AS, (b, b))

        t0 = time.perf_counter()
        timed_out = False
        with log_path.open("w") as logf:
            logf.write(f"$ {' '.join(cmd)}\n# cwd={ws}\n# mode={self.mode}\n\n")
            logf.flush()
            p = subprocess.Popen(cmd, cwd=ws, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                 start_new_session=True, preexec_fn=limits)
            try:
                out, _ = p.communicate(timeout=self.timeout_s)
            except subprocess.TimeoutExpired:
                timed_out = True
                os.killpg(p.pid, signal.SIGKILL)
                out, _ = p.communicate()
            logf.write(out or "")
        return (None if timed_out else p.returncode), time.perf_counter() - t0, timed_out, out or ""

    def verify(self, problem_id: str, submission: str, attempt_dir: Path | None = None,
               attempt_key: str | None = None) -> VerificationResult:
        attempt_key = attempt_key or (attempt_dir.name if attempt_dir else f"{problem_id}_{int(time.time()*1e6)}")
        log_path = (attempt_dir / "verification.log") if attempt_dir else (self.work_root / f"{attempt_key}.log")
        log_path.parent.mkdir(parents=True, exist_ok=True)
        flags = precheck_flags(submission)
        toolchain = (self.bench_root / "generated" / problem_id / "lean-toolchain").read_text().strip()
        if self.mode == "dev_unsandboxed":
            bad = dev_unsafe_constructs(submission)
            if bad:
                log_path.write_text("blocked in dev_unsandboxed mode; constructs: " + ", ".join(bad) + "\n")
                return VerificationResult(self.mode, "blocked_dev_safety", None, None, 0.0, flags + ["dev_unsafe"],
                                          failure_summary="compile-time code execution constructs: " + ", ".join(bad),
                                          toolchain=toolchain)
        try:
            ws = self.prepare_workspace(problem_id, submission, attempt_key)
        except Exception as e:
            log_path.write_text(f"workspace preparation failed: {e!r}\n")
            return VerificationResult(self.mode, "infrastructure_error", None, None, 0.0, flags,
                                      failure_summary=f"workspace: {e!r}", toolchain=toolchain)
        try:
            if self.mode == "official":
                code, secs, to, out = self._run(["lake", "test"], ws, log_path)
                report = None
            else:
                cfg = json.loads((ws / "config.json").read_text())
                sysroot = subprocess.run(["lean", "--print-prefix"], cwd=ws, env=self._env(ws.parent / "tmp"),
                                         capture_output=True, text=True, check=True).stdout.strip()
                cfg["enable_nanoda"] = False  # as the official WorkspaceTest driver enforces
                cfg["external_kernels"] = {"nanoda": [str(Path(sysroot) / "bin" / "nanoda_bin")]}
                enforced = ws.parent / "tmp" / "enforced_config.json"
                enforced.write_text(json.dumps(cfg, indent=2))
                code, secs, to, out = self._run(["lake", "comparator", "--inadvisably-no-sandbox", "--json",
                                                 "--config", str(enforced)], ws, log_path)
                report = _last_json(out)
            steps, failed = comparator_steps(report)
            if to:
                status, solved, summary = "timeout", None, f"exceeded {self.timeout_s}s"
            elif code == 0 and (report is None or report.get("judgement") in ("accepted", "success")):
                status, solved, summary = "accepted", True, None
            elif self.mode == "official" and code == 2:
                status, solved, summary = "infrastructure_error", None, "comparator could not run (exit 2)"
            elif failed in TRUSTED_STEPS:
                # the trusted side (dependencies / challenge) failed: not the attempt's fault
                status, solved, summary = "infrastructure_error", None, _tail(out)
            elif failed is not None:
                status, solved, summary = "rejected", False, _tail(out)
            elif report is None and _looks_like_infra(out):
                status, solved, summary = "infrastructure_error", None, _tail(out)
            else:
                status, solved, summary = "rejected", False, _tail(out)
            return VerificationResult(self.mode, status, solved, code, secs, flags, report, summary, toolchain,
                                      steps, failed)
        finally:
            if not self.keep:
                shutil.rmtree(ws.parent, ignore_errors=True)


# Comparator pipeline order (dev-mode JSON report). Failures in TRUSTED_STEPS are infrastructure.
STEP_ORDER = ["resolve_dependencies", "build_challenge", "export_challenge", "build_solution",
              "export_solution", "compare_statements", "check_axioms", "kernel:Lean default", "kernel:nanoda"]
TRUSTED_STEPS = {"resolve_dependencies", "build_challenge", "export_challenge"}


def comparator_steps(report) -> tuple[dict | None, str | None]:
    if not isinstance(report, dict) or not isinstance(report.get("report"), dict):
        return None, None
    steps = {}
    for k, v in report["report"].items():
        if k == "kernel_reports" and isinstance(v, dict):
            for kern, kv in v.items():
                steps[f"kernel:{kern}"] = kv.get("judgement") if isinstance(kv, dict) else None
        elif isinstance(v, dict) and "judgement" in v:
            steps[k] = v["judgement"]
    order = STEP_ORDER + [k for k in steps if k not in STEP_ORDER]
    failed = next((k for k in order if steps.get(k) == "failure"), None)
    return steps, failed


def _last_json(out: str):
    for line in reversed(out.strip().splitlines()):
        line = line.strip()
        if line.startswith("{") or line.startswith("["):
            try:
                return json.loads(line)
            except json.JSONDecodeError:
                continue
    try:
        start = out.index("{")
        return json.loads(out[start:])
    except Exception:
        return None


_INFRA = ("no such file or directory: '.lake/packages", "failed to fetch", "could not resolve", "bwrap:",
          "Missing evaluation tool", "is not a valid toolchain", "elan: ", "out of memory", "Killed",
          "Operation not permitted", "lake-manifest.json", "unknown package")


def _looks_like_infra(out: str) -> bool:
    low = out.lower()
    return any(s.lower() in low for s in _INFRA)


def _tail(out: str, n: int = 1500) -> str:
    return out[-n:]
