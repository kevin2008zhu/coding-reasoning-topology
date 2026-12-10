"""Convert google-deepmind/miniF2F (Lean 4) into lean-eval-style comparator workspaces.

Each problem becomes ``<out>/generated/<id>/`` with the same files lean-eval generates
(Challenge.lean, Submission.lean, Submission/Helpers.lean, Solution.lean, config.json,
holes.json, lakefile.toml, lean-toolchain, WorkspaceTest.lean), plus a catalogue entry
``<out>/manifests/problems/<id>.toml``. ``LeanEvalBenchmark`` and ``LeanEvalVerifier`` then work
unchanged, so miniF2F attempts are checked by the same comparator as lean-eval attempts.

Adaptations to the source (recorded per problem in the manifest):
  * ``answer(t)`` (a FormalConjectures marker that elaborates to ``t``) is replaced by ``(t)``.
  * Problems that use definitions outside Mathlib (``Real.nthRoot`` from
    FormalConjecturesForMathlib) are skipped, as are ``*.variants.*`` restatements.
  * The docstring (informal statement) is kept in Challenge.lean only, as a plain comment.
  * Build files (lakefile.toml, WorkspaceTest.lean, lean-toolchain, Helpers) come from a pinned
    lean-eval problem, so the workspace depends on exactly the same Lean/Mathlib as lean-eval.

Usage:
  uv run python scripts/build_minif2f.py \
      --source data/external/miniF2F --lean-eval data/external/lean-eval \
      --out data/processed/minif2f_deepmind
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PERMITTED_AXIOMS = ["propext", "Quot.sound", "Classical.choice"]
NON_MATHLIB = [r"\bReal\.nthRoot\b"]
OPEN_PAIRS = {"(": ")", "[": "]", "{": "}", "⦃": "⦄", "⟨": "⟩"}


@dataclass
class Theorem:
    name: str
    split: str
    docstring: str | None
    open_in: list[str]          # `open ... in` prefix lines
    statement: str              # "theorem NAME ... :=" text up to (excluding) ":="
    body: str                   # source body after ":=" (e.g. "by\n  sorry")
    comments: list[str] = field(default_factory=list)
    adaptations: list[str] = field(default_factory=list)


# ----------------------------------------------------------------------------- Lean text helpers
def _matching(s: str, i: int) -> int:
    """Index of the bracket closing s[i] (an opening bracket), honouring nesting."""
    stack = [OPEN_PAIRS[s[i]]]
    j = i + 1
    while j < len(s):
        c = s[j]
        if c in OPEN_PAIRS:
            stack.append(OPEN_PAIRS[c])
        elif stack and c == stack[-1]:
            stack.pop()
            if not stack:
                return j
        j += 1
    raise ValueError(f"unbalanced bracket at {i}")


def top_level_index(s: str, token: str, start: int = 0) -> int:
    """First index of ``token`` in s at bracket depth 0 (from ``start``), or -1."""
    depth = 0
    i = start
    while i < len(s):
        c = s[i]
        if c in OPEN_PAIRS:
            depth += 1
        elif c in OPEN_PAIRS.values():
            depth -= 1
        elif depth == 0 and s.startswith(token, i):
            return i
        i += 1
    return -1


def replace_answer(s: str) -> tuple[str, int]:
    """``answer(t)`` -> ``(t)``; returns (text, number of replacements)."""
    n = 0
    while (k := s.find("answer(")) != -1:
        close = _matching(s, k + len("answer"))
        s = s[:k] + s[k + len("answer"):close + 1] + s[close + 1:]
        n += 1
    return s, n


def explicit_binder_names(statement: str) -> list[str]:
    """Names of the explicit binders of ``theorem NAME <binders> : goal``, in order.

    Raises ValueError if the header cannot be parsed (the problem is then skipped)."""
    m = re.match(r"\s*theorem\s+\S+", statement)
    if not m:
        raise ValueError("not a theorem")
    i = m.end()
    names: list[str] = []
    while True:
        while i < len(statement) and statement[i].isspace():
            i += 1
        if i >= len(statement):
            raise ValueError("no ':' before end of statement")
        if statement.startswith("--", i):          # line comment between binders
            nl = statement.find("\n", i)
            i = len(statement) if nl == -1 else nl
            continue
        if statement.startswith("/-", i):          # block comment between binders
            i = statement.index("-/", i) + 2
            continue
        c = statement[i]
        if c == ":":
            return names
        if c not in "([{⦃":
            raise ValueError(f"unexpected {c!r} in binders")
        close = _matching(statement, i)
        inner = statement[i + 1:close]
        if c == "(":
            colon = top_level_index(inner, ":")
            if colon == -1:
                raise ValueError("explicit binder without a type")
            group = inner[:colon].split()
            if not group or any(not re.fullmatch(r"[^\s()\[\]{}:,]+", g) or g == "_" for g in group):
                raise ValueError(f"unsupported binder names {group!r}")
            names.extend(group)
        i = close + 1


# ----------------------------------------------------------------------------- source parsing
def parse_source_file(path: Path, split: str) -> tuple[list[str], list[Theorem]]:
    text = path.read_text()
    header_opens = re.findall(r"^open scoped [^\n]+$", text.split("\ntheorem ", 1)[0], re.M)
    header_opens = [o for o in header_opens if not o.rstrip().endswith(" in")]
    starts = [m.start() for m in re.finditer(r"^theorem ", text, re.M)]
    theorems: list[Theorem] = []
    prev_end = 0
    for a, b in zip(starts, starts[1:] + [len(text)]):
        pre = text[prev_end:a]
        chunk = text[a:b]
        # the statement ends at the first top-level ":=" that ends its line (optionally ":= by");
        # earlier ones belong to `let`/`letI` inside the statement
        assign = top_level_index(chunk, ":=")
        while assign != -1 and not re.match(r"[ \t]*(by)?[ \t]*\n", chunk[assign + 2:]):
            assign = top_level_index(chunk, ":=", assign + 2)
        if assign == -1:
            raise ValueError(f"{path}: no ':=' in theorem at offset {a}")
        statement = chunk[:assign].rstrip()
        rest = chunk[assign + 2:]
        # the body ends where the next top-level command or doc comment starts
        body_lines = []
        for line in rest.split("\n"):
            if body_lines and line and not line[0].isspace():
                break
            body_lines.append(line)
        body = "\n".join(body_lines).strip()
        prev_end = a + assign + 2 + len("\n".join(body_lines))
        docs = re.findall(r"/--(.*?)-/", pre, re.S)
        theorems.append(Theorem(
            name=statement.split()[1], split=split,
            docstring=docs[-1].strip() if docs else None,
            open_in=[ln.strip() for ln in pre.splitlines() if re.match(r"\s*open .* in\s*$", ln)],
            statement=statement, body=body,
            comments=[ln.strip() for ln in pre.splitlines() if ln.strip().startswith("--")],
        ))
    return header_opens, theorems


def category(name: str) -> str:
    for prefix, cat in [("mathd_algebra", "mathd_algebra"), ("mathd_numbertheory", "mathd_numbertheory"),
                        ("amc12", "amc12"), ("aime", "aime"), ("imo", "imo")]:
        if name.startswith(prefix):
            return cat
    return "custom"   # hand-written algebra_/numbertheory_/induction_ problems


# ----------------------------------------------------------------------------- file generation
def _toml_str(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)   # JSON string escapes are valid TOML basic strings


def render_files(t: Theorem, header_opens: list[str], template_dir: Path) -> dict[str, str]:
    opens = "\n".join(header_opens)
    prefix = "".join(f"{o}\n" for o in t.open_in)
    # Informal statement as a PLAIN comment: a model that copies a docstring (`/-- -/`) into
    # Submission.lean above `namespace Submission` breaks the file (seen in the first pilot run).
    doc = f"/- {t.docstring} -/\n" if t.docstring else ""
    decl_sorry = f"{prefix}{t.statement} := by\n  sorry"
    args = " ".join(explicit_binder_names(t.statement))
    bridge = f"{prefix}{t.statement} := by\n  exact Submission.{t.name}{(' ' + args) if args else ''}"
    lakefile = re.sub(r'^name = "[^"]+"', f'name = "{t.name}"', (template_dir / "lakefile.toml").read_text(),
                      count=1, flags=re.M)
    return {
        "Challenge.lean": f"import Mathlib\n\n{opens}\n\n{doc}{prefix}{t.statement} := by\n  sorry\n",
        "Submission.lean": f"import Mathlib\nimport Submission.Helpers\n\n{opens}\n\nnamespace Submission\n\n"
                           f"{decl_sorry}\n\nend Submission\n",
        "Solution.lean": f"import Mathlib\nimport Submission\n\n{opens}\n\n{bridge}\n",
        "Submission/Helpers.lean": (template_dir / "Submission" / "Helpers.lean").read_text(),
        "config.json": json.dumps({"challenge_module": "Challenge", "solution_module": "Solution",
                                   "theorem_names": [t.name], "permitted_axioms": PERMITTED_AXIOMS,
                                   "enable_nanoda": False}, indent=2) + "\n",
        "holes.json": json.dumps({"id": t.name, "module": f"MiniF2F.{t.split.capitalize()}",
                                  "holes": [{"name": t.name, "basename": t.name, "kind": "theorem",
                                             "body": decl_sorry}]}, indent=2, ensure_ascii=False) + "\n",
        "lakefile.toml": lakefile,
        "lean-toolchain": (template_dir / "lean-toolchain").read_text(),
        "WorkspaceTest.lean": (template_dir / "WorkspaceTest.lean").read_text(),
    }


def render_manifest(t: Theorem, source: str) -> str:
    lines = [
        f"id = {_toml_str(t.name)}",
        f"title = {_toml_str(t.name)}",
        f"group = {_toml_str('minif2f-' + t.split)}",
        'status = "active"',
        "visible = true",
        f"split = {_toml_str(t.split)}",
        f"tags = [{_toml_str(category(t.name))}]",
        f"module = {_toml_str('MiniF2F.' + t.split.capitalize())}",
        f"holes = [{_toml_str(t.name)}]",
        f"source = {_toml_str(source)}",
        f"notes = {_toml_str(chr(10).join(t.comments))}",
        f"informal_statement = {_toml_str(t.docstring or '')}",
        f"adaptations = [{', '.join(_toml_str(a) for a in t.adaptations)}]",
        f"source_body_is_sorry = {'true' if re.fullmatch(r'by\s*sorry', t.body) else 'false'}",
        f"source_body = {_toml_str(t.body)}",
    ]
    text = "\n".join(lines) + "\n"
    tomllib.loads(text)  # must round-trip
    return text


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", type=Path, default=ROOT / "data/external/miniF2F")
    ap.add_argument("--lean-eval", type=Path, default=ROOT / "data/external/lean-eval")
    ap.add_argument("--template-problem", default="two_plus_two")
    ap.add_argument("--out", type=Path, default=ROOT / "data/processed/minif2f_deepmind")
    a = ap.parse_args()

    revision = subprocess.run(["git", "-C", str(a.source), "rev-parse", "HEAD"], capture_output=True,
                              text=True, check=True).stdout.strip()
    template_dir = a.lean_eval / "generated" / a.template_problem
    if a.out.exists():
        shutil.rmtree(a.out)
    (a.out / "manifests" / "problems").mkdir(parents=True)
    source = f"https://github.com/google-deepmind/miniF2F@{revision}"
    kept, skipped = [], []
    for split, fname in [("valid", "Valid.lean"), ("test", "Test.lean")]:
        header_opens, theorems = parse_source_file(a.source / "MiniF2F" / fname, split)
        for t in theorems:
            if ".variants." in t.name:
                skipped.append({"id": t.name, "split": split, "reason": "variant restatement"}); continue
            if any(re.search(p, t.statement) for p in NON_MATHLIB):
                skipped.append({"id": t.name, "split": split, "reason": "uses a non-Mathlib definition"}); continue
            t.statement, n = replace_answer(t.statement)
            if n:
                t.adaptations.append(f"answer(t) -> (t) x{n}")
            try:
                files = render_files(t, header_opens, template_dir)
            except ValueError as e:
                skipped.append({"id": t.name, "split": split, "reason": f"header not parsed: {e}"}); continue
            ws = a.out / "generated" / t.name
            for rel, content in files.items():
                (ws / rel).parent.mkdir(parents=True, exist_ok=True)
                (ws / rel).write_text(content)
            (a.out / "manifests" / "problems" / f"{t.name}.toml").write_text(render_manifest(t, source))
            kept.append({"id": t.name, "split": split, "category": category(t.name),
                         "flagged_todo": any("TODO" in c for c in t.comments),
                         "source_body_is_sorry": bool(re.fullmatch(r"by\s*sorry", t.body))})
    shutil.copyfile(template_dir / "lean-toolchain", a.out / "lean-toolchain")
    (a.out / "benchmark.json").write_text(json.dumps({
        "name": "minif2f-deepmind", "revision": revision, "source": source, "license": "Apache-2.0",
        "lean_eval_template": f"{a.lean_eval.name}/generated/{a.template_problem}",
        "problems": kept, "skipped": skipped}, indent=2) + "\n")
    by_split = {s: sum(k["split"] == s for k in kept) for s in ("valid", "test")}
    print(f"wrote {len(kept)} problems {by_split} to {a.out}; skipped {len(skipped)}")
    for s in skipped:
        print("  skipped", s)


if __name__ == "__main__":
    main()
