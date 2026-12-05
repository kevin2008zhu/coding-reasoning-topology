"""Evaluator fixtures: known accepted / rejected submissions for `two_plus_two`.

These exercise the comparator integration independently of any model. Requires the prepared
base workspace (scripts/setup_lean.sh); skipped otherwise. On macOS the verifier runs in
dev_unsandboxed mode; on Linux in official mode.
"""
from pathlib import Path

import pytest

from cits.verification.lean_verifier import DEFAULT_BASE, LeanEvalVerifier, dev_unsafe_constructs, precheck_flags

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests/fixtures/lean/two_plus_two"
BENCH = ROOT / "data/external/lean-eval"
READY = (DEFAULT_BASE / ".lake/packages/mathlib/.lake/build").is_dir() and BENCH.is_dir()

EXPECTED = {
    "accept_decide": ("accepted", True),
    "accept_helper_lemma": ("accepted", True),
    "reject_sorry": ("rejected", False),
    "reject_new_axiom": ("rejected", False),
    "reject_native_decide": ("rejected", False),
    "accept_defeq_restatement": ("accepted", True),   # Submission restates a defeq statement: valid proof
    "reject_weakened_statement": ("rejected", False),
    "reject_wrong_namespace": ("rejected", False),
    "reject_does_not_compile": ("rejected", False),
    "blocked_dev_eval": ("blocked_dev_safety", None),
}


def test_precheck_flags():
    assert "sorry" in precheck_flags((FIX / "reject_sorry.lean").read_text())
    assert "axiom_decl" in precheck_flags((FIX / "reject_new_axiom.lean").read_text())
    assert "native_decide" in precheck_flags((FIX / "reject_native_decide.lean").read_text())
    assert "missing_namespace_submission" in precheck_flags((FIX / "reject_wrong_namespace.lean").read_text())
    assert precheck_flags((FIX / "accept_decide.lean").read_text()) == []
    # comments must not trigger flags
    assert "sorry" not in precheck_flags("namespace Submission\n-- no sorry here\n/- sorry -/\nend Submission")


def test_dev_unsafe_detection():
    assert dev_unsafe_constructs((FIX / "blocked_dev_eval.lean").read_text())
    assert not dev_unsafe_constructs((FIX / "accept_decide.lean").read_text())


@pytest.mark.slow
@pytest.mark.skipif(not READY, reason="Lean base workspace not prepared (scripts/setup_lean.sh)")
@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_comparator_fixture(name, tmp_path):
    v = LeanEvalVerifier(BENCH, mode="auto", work_root=tmp_path / "ws", timeout_s=900)
    if v.mode == "official" and name == "blocked_dev_eval":
        pytest.skip("dev-only safety block")
    res = v.verify("two_plus_two", (FIX / f"{name}.lean").read_text(), attempt_dir=tmp_path / name)
    status, solved = EXPECTED[name]
    assert (res.verification_status, res.solved) == (status, solved), (tmp_path / name / "verification.log").read_text()[-3000:]
