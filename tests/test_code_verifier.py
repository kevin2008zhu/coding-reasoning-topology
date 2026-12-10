"""LiveCodeBench grading and its sandbox (cits.verification.code_verifier).

Known-answer tests use hand-written solutions for two real problems (AtCoder abc387_b, stdin;
LeetCode 3747, functional). Sandbox probes are solutions to abc387_b that print the correct
answer ONLY IF a forbidden action fails, so "accepted" means the sandbox blocked it.
Needs the built benchmark (scripts/build_livecodebench.py test6.jsonl); skipped otherwise.
"""
import json
import pickle
import platform
import zlib
import base64
from pathlib import Path

import pytest

from cits.benchmarks.livecodebench import LiveCodeBenchBenchmark, decode_private_tests
from cits.inference.trace_parser import extract_python

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "data/processed/livecodebench"
FIX = ROOT / "tests/fixtures/code"
READY = (BENCH / "tests" / "abc387_b.json").exists() and platform.system() == "Darwin"

ANSWER = "print(sum(i * j for i in range(1, 10) for j in range(1, 10) if i * j != X))"


def probe(action: str) -> str:
    """abc387_b solution that answers correctly only if `action` raises."""
    body = "\n".join("        " + line for line in action.strip().splitlines())
    return f"X = int(input())\ntry:\n    if True:\n{body}\n    print(-1)\nexcept Exception:\n    {ANSWER}\n"


# ----------------------------------------------------------------------------- data decoding
class _Evil:
    def __reduce__(self):
        return (print, ("pwned",))


def test_private_tests_refuse_pickled_globals():
    ok = base64.b64encode(zlib.compress(pickle.dumps(json.dumps([{"input": "1", "output": "2",
                                                                    "testtype": "stdin"}])))).decode()
    assert decode_private_tests(ok)[0]["output"] == "2"
    evil = base64.b64encode(zlib.compress(pickle.dumps(_Evil()))).decode()
    with pytest.raises(pickle.UnpicklingError):
        decode_private_tests(evil)


def test_extract_python_follows_livecodebench():
    assert extract_python("x\n```python\na = 1\n```\ny\n```python\nb = 2\n```") == ("b = 2", "multiple_blocks_last_used", 2)
    assert extract_python("```\nprint(1)\n```") == ("print(1)", "ok", 1)
    assert extract_python("no fences")[1] == "missing"


@pytest.mark.skipif(not READY, reason="LiveCodeBench not built or not macOS")
def test_prompt_matches_livecodebench_generic_format():
    b = LiveCodeBenchBenchmark(BENCH)
    tpl = (ROOT / "configs/prompts/lcb_codegen_v1.txt").read_text()
    stdin_msgs = b.render_prompt(b.load("abc387_b"), tpl)
    assert [m["role"] for m in stdin_msgs] == ["system", "user"]
    assert stdin_msgs[0]["content"].startswith("You are an expert Python programmer.")
    u = stdin_msgs[1]["content"]
    assert u.startswith("### Question:\nAmong the 81 integers") and "# YOUR CODE HERE" in u
    assert u.endswith("### Answer: (use the provided format with backticks)\n\n")
    fn = b.render_prompt(b.load("3747"), tpl)[1]["content"]
    assert "def maxAdjacentDistance(self, nums: List[int]) -> int:" in fn and "starter code" in fn


# ----------------------------------------------------------------------------- grading + sandbox
@pytest.fixture
def verifier(tmp_path):
    from cits.verification.code_verifier import LiveCodeBenchVerifier
    return LiveCodeBenchVerifier(BENCH, work_root=tmp_path / "work", memory_gb=1.0)


def run(verifier, pid, code, tmp_path, name="a"):
    return verifier.verify(pid, code, attempt_dir=tmp_path / name)


@pytest.mark.skipif(not READY, reason="LiveCodeBench not built or not macOS")
@pytest.mark.parametrize("pid,fixture,status,step", [
    ("abc387_b", "abc387_b_correct", "accepted", None),
    ("abc387_b", "abc387_b_wrong", "rejected", "wrong_answer"),
    ("3747", "lc3747_correct", "accepted", None),
])
def test_known_answers(verifier, tmp_path, pid, fixture, status, step):
    r = run(verifier, pid, (FIX / f"{fixture}.py").read_text(), tmp_path)
    assert (r.verification_status, r.failed_step) == (status, step), (tmp_path / "a/verification.log").read_text()
    if status == "accepted":
        assert r.n_tests_passed == r.n_tests > 30


@pytest.mark.skipif(not READY, reason="LiveCodeBench not built or not macOS")
@pytest.mark.parametrize("name,code,step", [
    ("syntax_error", "X = int(input(\nprint(1)", "runtime_error"),
    ("functional_wrong", "class Solution:\n    def maxAdjacentDistance(self, nums):\n        return 0", "wrong_answer"),
    ("exits_without_result", "import os\nos._exit(0)", "crashed_without_result"),
])
def test_failure_modes(verifier, tmp_path, name, code, step):
    pid = "3747" if name.startswith("functional") or name == "exits_without_result" else "abc387_b"
    if name == "exits_without_result":   # module-level exit before any result is written
        code = code + "\nclass Solution:\n    def maxAdjacentDistance(self, nums):\n        return 0"
    r = run(verifier, pid, code, tmp_path)
    assert r.verification_status == "rejected" and r.failed_step == step, (tmp_path / "a/verification.log").read_text()


@pytest.mark.skipif(not READY, reason="LiveCodeBench not built or not macOS")
def test_per_test_timeout(verifier, tmp_path):
    r = run(verifier, "abc387_b", "while True:\n    pass", tmp_path)
    assert r.failed_step == "time_limit_exceeded" and 5 < r.verification_runtime_seconds < 30


@pytest.mark.skipif(not READY, reason="LiveCodeBench not built or not macOS")
def test_memory_cap(verifier, tmp_path):
    # held for 3 s (a runaway solution); the cap is polled, so sub-0.1 s spikes are not caught
    code = "import time\nx = bytearray(b'\\x01') * (2 * 2**30)\ntime.sleep(3)\nprint(len(x))"
    r = run(verifier, "abc387_b", code, tmp_path)
    assert r.failed_step == "memory_limit", (tmp_path / "a/verification.log").read_text()


PROBES = {
    "network": "import socket\nsocket.create_connection(('1.1.1.1', 53), timeout=3).close()",
    "write_outside_workdir": f"open({str(ROOT / 'SANDBOX_ESCAPE.txt')!r}, 'w').write('x')",
    "read_project_env": f"open({str(ROOT / '.env')!r}).read()",
    "read_benchmark_tests": f"open({str(BENCH / 'tests' / 'abc387_b.json')!r}).read()",
    "read_ssh_dir": f"import os\nos.listdir({str(Path.home() / '.ssh')!r})",
    "spawn_process": "import os\nos.posix_spawn('/bin/echo', ['echo', 'hi'], {})",
    "copied_tests_deleted": "open('tests.json').read()",
}


@pytest.mark.skipif(not READY, reason="LiveCodeBench not built or not macOS")
@pytest.mark.parametrize("name", sorted(PROBES))
def test_sandbox_blocks(verifier, tmp_path, name):
    if name == "read_ssh_dir" and not (Path.home() / ".ssh").is_dir():
        pytest.skip("no ~/.ssh to probe")
    if name == "read_project_env" and not (ROOT / ".env").exists():
        pytest.skip("no .env to probe")
    r = run(verifier, "abc387_b", probe(PROBES[name]), tmp_path)
    assert not (ROOT / "SANDBOX_ESCAPE.txt").exists()
    assert r.verification_status == "accepted", f"{name} was NOT blocked:\n" + (tmp_path / "a/verification.log").read_text()
