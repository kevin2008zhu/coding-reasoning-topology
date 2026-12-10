"""miniF2F conversion (cits.benchmarks.minif2f) and its comparator workspaces.

Unit tests cover the Lean-header parsing. The slow tests run the real comparator on converted
workspaces (needs scripts/fetch_external.sh, scripts/build_minif2f.py and the Lean base
workspace): two upstream problems that ship with a proof must be accepted, and `sorry`
templates must be rejected at `check_axioms`, which shows that Challenge, Submission and the
Solution bridge all elaborate and that the statements compare equal.
"""
from pathlib import Path

import pytest

from cits.benchmarks.lean_eval import LeanEvalBenchmark
from cits.benchmarks.minif2f import explicit_binder_names, parse_source_file, replace_answer
from cits.verification.lean_verifier import DEFAULT_BASE, LeanEvalVerifier

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "data/processed/minif2f_deepmind"
READY = (DEFAULT_BASE / ".lake/packages/mathlib/.lake/build").is_dir() and (BENCH / "benchmark.json").exists()


def test_replace_answer_nested():
    assert replace_answer("x = answer(2 / Real.sqrt (3))") == ("x = (2 / Real.sqrt (3))", 1)
    assert replace_answer("answer(a) + answer((b))") == ("(a) + ((b))", 2)
    assert replace_answer("no marker") == ("no marker", 0)


def test_explicit_binder_names():
    assert explicit_binder_names("theorem t (a b : ℝ) (h₀ : ∀ x : ℝ, f x = (2 : ℝ)) : a = b") == ["a", "b", "h₀"]
    assert explicit_binder_names("theorem t {n : ℕ} [Fact (1 < n)] (h : n = 2) : True") == ["h"]
    assert explicit_binder_names("theorem t :\n    1 = 1") == []
    # comments between binders (as in amc12a_2020_p13)
    assert explicit_binder_names("theorem t (a : ℕ)\n    -- note (x : y)\n    (h : a = 1) : a = 1") == ["a", "h"]
    with pytest.raises(ValueError):
        explicit_binder_names("theorem t\n  (Nat.digits 10 5)[0]! = 5")   # no binder type: malformed header


def test_parse_source_let_and_docstrings(tmp_path):
    src = tmp_path / "Valid.lean"
    src.write_text(
        "import MiniF2F.ProblemImports\n\nopen scoped Real\n\n"
        "/-- First problem. -/\n"
        "theorem p1 (a : ℝ) (h : a = 1) : let b := answer(2); a + 1 = b := by\n  sorry\n\n"
        "-- a remark\n"
        "open scoped Polynomial in\n"
        "theorem p2 : (1 : ℕ) = 1 :=\n  rfl\n")
    opens, ths = parse_source_file(src, "valid")
    assert opens == ["open scoped Real"]
    assert [t.name for t in ths] == ["p1", "p2"]
    assert ths[0].statement.endswith("a + 1 = b") and ths[0].body == "by\n  sorry"
    assert ths[0].docstring == "First problem."
    assert ths[1].docstring is None and ths[1].open_in == ["open scoped Polynomial in"]
    assert ths[1].body == "rfl" and ths[1].comments == ["-- a remark"]


@pytest.mark.skipif(not READY, reason="miniF2F workspaces or Lean base workspace not prepared")
def test_loader_reads_converted_benchmark():
    b = LeanEvalBenchmark(BENCH)
    assert b.name == "minif2f-deepmind" and len(b.revision) == 40
    p = b.load("amc12b_2003_p6")
    assert p.benchmark == "minif2f-deepmind" and p.holes == ("amc12b_2003_p6",)
    assert "answer(" not in p.challenge_lean
    assert "/--" not in p.challenge_lean and "\n/- " in p.challenge_lean   # plain comment, not docstring
    assert p.metadata["split"] == "valid" and p.metadata["permitted_axioms"]


def _upstream_proof(pid: str) -> str:
    """Submission.lean = template with `sorry` replaced by the proof shipped upstream."""
    b = LeanEvalBenchmark(BENCH)
    body = b.manifest(pid)["source_body"]
    tpl = b.load(pid).submission_template
    return tpl.replace(":= by\n  sorry", ":=\n  " + body.replace("\n", "\n  ").strip(), 1)


CASES = {
    # (problem, how the submission is built) -> expected (status, failed_step)
    "mathd_numbertheory_66:upstream_proof": ("accepted", None),
    "mathd_algebra_302:upstream_proof": ("accepted", None),
    "mathd_algebra_206:sorry_template": ("rejected", "check_axioms"),
    "amc12b_2003_p6:sorry_template": ("rejected", "check_axioms"),     # `let` inside the statement
    "amc12a_2020_p13:sorry_template": ("rejected", "check_axioms"),    # comment between binders
    # models copy the informal-statement comment above `namespace Submission`; must still build
    "amc12a_2011_p18:copied_comment": ("rejected", "check_axioms"),
}


@pytest.mark.slow
@pytest.mark.skipif(not READY, reason="miniF2F workspaces or Lean base workspace not prepared")
@pytest.mark.parametrize("case", sorted(CASES))
def test_minif2f_comparator(case, tmp_path):
    pid, how = case.split(":")
    p = LeanEvalBenchmark(BENCH).load(pid)
    if how == "upstream_proof":
        sub = _upstream_proof(pid)
    elif how == "copied_comment":
        comment = p.challenge_lean[p.challenge_lean.index("/- "):p.challenge_lean.index("-/") + 2]
        sub = p.submission_template.replace("namespace Submission", comment + "\n\nnamespace Submission", 1)
    else:
        sub = p.submission_template
    v = LeanEvalVerifier(BENCH, mode="auto", work_root=tmp_path / "ws", timeout_s=900)
    res = v.verify(pid, sub, attempt_dir=tmp_path / pid)
    status, failed = CASES[case]
    log = (tmp_path / pid / "verification.log").read_text()[-3000:]
    assert res.verification_status == status, log
    if v.mode == "dev_unsandboxed":   # step-level report only in dev mode
        assert res.failed_step == failed, log
