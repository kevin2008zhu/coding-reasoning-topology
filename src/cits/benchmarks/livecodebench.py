"""LiveCodeBench code-generation problems (https://livecodebench.github.io/), Python solutions.

Build step (``scripts/build_livecodebench.py``): read pinned ``code_generation_lite`` JSONL files
(Hugging Face ``livecodebench/code_generation_lite``; each file is checked against its published
sha256) and write one directory per problem:

  <root>/benchmark.json              name, source revision, file hashes, problem index
  <root>/problems/<id>.json          statement, starter code, platform, difficulty, date, ...
  <root>/tests/<id>.json             {"inputs": [...], "outputs": [...], "fn_name": str | None}
                                     public tests first, then private (LiveCodeBench's order)

Private tests are stored upstream either as JSON or as base64(zlib(pickle(json string))). They
are decoded with an unpickler that refuses every global, so loading the data cannot run code.

Prompt: LiveCodeBench's generic code-generation prompt (system message + "### Question / ###
Format / ### Answer"), from ``configs/prompts/lcb_codegen_v1.txt``. Grading:
``cits.verification.code_verifier``.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import pickle
import zlib
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_ROOT = ROOT / "data" / "processed" / "livecodebench"

# LiveCodeBench prompts/code_generation.py (commit 28fef95), PromptConstants
FORMAT_WITH_STARTER = ("You will use the following starter code to write the solution to the problem and enclose "
                       "your code within delimiters.")
FORMAT_STDIN = ("Read the inputs from stdin solve the problem and write the answer to stdout (do not directly test "
                "on the sample inputs). Enclose your code within delimiters as follows. Ensure that when the python "
                "program runs, it reads the inputs, runs the algorithm and writes output to STDOUT.")
SYSTEM_SPLIT = "\n---- USER ----\n"   # separates the system message from the user template in the prompt file


@dataclass(frozen=True)
class CodeProblem:
    problem_id: str
    benchmark: str
    benchmark_revision: str
    category: str                 # difficulty: easy | medium | hard
    title: str
    statement: str
    starter_code: str
    platform: str                 # atcoder | leetcode | codeforces
    contest_id: str
    contest_date: str             # ISO date
    test_type: str                # stdin | functional
    fn_name: str | None
    n_public_tests: int
    n_private_tests: int
    metadata: dict[str, Any] = field(default_factory=dict)

    def as_record(self) -> dict[str, Any]:
        d = asdict(self)
        d.pop("statement")
        return d


# ----------------------------------------------------------------------------- decoding
class _NoGlobalsUnpickler(pickle.Unpickler):
    def find_class(self, module, name):  # noqa: D401 - pickle API
        raise pickle.UnpicklingError(f"refusing to load global {module}.{name} from benchmark data")


def decode_private_tests(raw: str) -> list[dict]:
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        payload = zlib.decompress(base64.b64decode(raw.encode("utf-8")))
        inner = _NoGlobalsUnpickler(io.BytesIO(payload)).load()
        if not isinstance(inner, str):
            raise ValueError(f"unexpected private-test payload type {type(inner).__name__}")
        return json.loads(inner)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build(files: Iterable[Path], out: Path, *, revision: str, expected_sha256: dict[str, str]) -> dict:
    """Convert pinned LiveCodeBench JSONL files into ``out`` (see module docstring)."""
    out.mkdir(parents=True, exist_ok=True)
    (out / "problems").mkdir(exist_ok=True)
    (out / "tests").mkdir(exist_ok=True)
    index, hashes = [], {}
    for f in files:
        digest = sha256_file(f)
        want = expected_sha256.get(f.name)
        if want != digest:
            raise ValueError(f"{f.name}: sha256 {digest} does not match the pin {want} (configs/pins.yaml)")
        hashes[f.name] = digest
        with f.open(encoding="utf-8") as fh:
            for line in fh:
                r = json.loads(line)
                public = json.loads(r["public_test_cases"])
                private = decode_private_tests(r["private_test_cases"])
                tests = public + private
                types = {t["testtype"] for t in tests}
                if len(types) != 1:
                    raise ValueError(f"{r['question_id']}: mixed test types {types}")
                meta = json.loads(r["metadata"]) if r.get("metadata") else {}
                pid = r["question_id"]
                prob = {
                    "problem_id": pid, "title": r["question_title"], "statement": r["question_content"],
                    "starter_code": r["starter_code"], "platform": r["platform"], "contest_id": r["contest_id"],
                    "contest_date": r["contest_date"], "difficulty": r["difficulty"], "test_type": types.pop(),
                    "fn_name": meta.get("func_name"), "n_public_tests": len(public),
                    "n_private_tests": len(private), "source_file": f.name, "upstream_metadata": meta,
                }
                (out / "problems" / f"{pid}.json").write_text(json.dumps(prob, ensure_ascii=False, indent=1))
                (out / "tests" / f"{pid}.json").write_text(json.dumps(
                    {"inputs": [t["input"] for t in tests], "outputs": [t["output"] for t in tests],
                     "fn_name": meta.get("func_name")}, ensure_ascii=False))
                index.append({k: prob[k] for k in ("problem_id", "platform", "difficulty", "contest_date",
                                                    "test_type", "n_public_tests", "n_private_tests",
                                                    "source_file")})
    info = {"name": "livecodebench", "revision": revision,
            "source": f"https://huggingface.co/datasets/livecodebench/code_generation_lite@{revision}",
            "license": "see the dataset card (cc); problems from LeetCode/AtCoder/Codeforces",
            "files_sha256": hashes, "problems": sorted(index, key=lambda p: (p["contest_date"], p["problem_id"]))}
    (out / "benchmark.json").write_text(json.dumps(info, indent=1) + "\n")
    return info


# ----------------------------------------------------------------------------- loader
class LiveCodeBenchBenchmark:
    kind = "python"      # solutions are Python programs, graded by cits.verification.code_verifier

    def __init__(self, root: str | Path = DEFAULT_ROOT):
        self.root = Path(root)
        info_path = self.root / "benchmark.json"
        if not info_path.exists():
            raise FileNotFoundError(f"LiveCodeBench not built at {self.root}; run scripts/build_livecodebench.py")
        self.info = json.loads(info_path.read_text())
        self.name = self.info["name"]
        self.revision = self.info["revision"]
        self.toolchain = None

    def list_ids(self) -> list[str]:
        return [p["problem_id"] for p in self.info["problems"]]

    def tests_path(self, problem_id: str) -> Path:
        return self.root / "tests" / f"{problem_id}.json"

    def load(self, problem_id: str) -> CodeProblem:
        p = json.loads((self.root / "problems" / f"{problem_id}.json").read_text())
        return CodeProblem(
            problem_id=problem_id, benchmark=self.name, benchmark_revision=self.revision,
            category=p["difficulty"], title=p["title"], statement=p["statement"],
            starter_code=p["starter_code"], platform=p["platform"], contest_id=p["contest_id"],
            contest_date=p["contest_date"], test_type=p["test_type"], fn_name=p["fn_name"],
            n_public_tests=p["n_public_tests"], n_private_tests=p["n_private_tests"],
            metadata={"source_file": p["source_file"], "upstream_metadata": p["upstream_metadata"]},
        )

    @staticmethod
    def render_prompt(problem: CodeProblem, template: str) -> list[dict[str, str]]:
        """LiveCodeBench generic prompt (get_generic_question_template_answer + SYSTEM_MESSAGE_GENERIC)."""
        system, _, user_tpl = template.partition(SYSTEM_SPLIT)
        if problem.starter_code:
            fmt = f"### Format: {FORMAT_WITH_STARTER}\n```python\n{problem.starter_code}\n```\n\n"
        else:
            fmt = f"### Format: {FORMAT_STDIN}\n```python\n# YOUR CODE HERE\n```\n\n"
        user = user_tpl.format(question=problem.statement, format_block=fmt)
        msgs = [{"role": "system", "content": system.strip()}] if system.strip() else []
        return msgs + [{"role": "user", "content": user}]
