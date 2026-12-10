"""Separate a generated response into reasoning trace, final answer and Lean solution.

The reasoning text is taken verbatim from the model output; nothing is summarised, rewritten
or reconstructed. Sources, in priority order:

1. a dedicated reasoning field returned by the backend (OpenRouter ``reasoning``,
   vLLM / DeepSeek ``reasoning_content``) -> ``reasoning_source = "field"``;
2. ``<think> ... </think>`` in the generated text -> ``"think_tags"``;
3. text ending in ``</think>`` without an opening tag (chat templates such as Qwen3's and
   DeepSeek-R1's insert ``<think>`` into the prompt) -> ``"implicit_open_tag"``;
4. ``<think>`` with no closing tag (generation truncated mid-thought) -> reasoning is the
   remainder, the answer is missing, status ``unterminated_think``;
5. no markers at all -> reasoning missing.
"""

from __future__ import annotations

import re
import zlib
from dataclasses import asdict, dataclass

THINK_OPEN = "<think>"
THINK_CLOSE = "</think>"

_LEAN_BLOCK = re.compile(r"```[ \t]*(lean4?|Lean4?)[ \t]*\n(.*?)```", re.S)
_ANY_BLOCK = re.compile(r"```[^\n`]*\n(.*?)```", re.S)


@dataclass
class ParsedResponse:
    reasoning: str | None
    final_answer: str | None
    lean_solution: str | None
    reasoning_source: str | None          # field | think_tags | implicit_open_tag | unterminated | None
    reasoning_status: str                 # ok | missing | empty | unterminated_think | malformed_delimiters
    answer_status: str                    # ok | missing | empty
    lean_status: str                      # ok_lean_block | ok_generic_block | missing | multiple_blocks_last_used
    n_lean_blocks: int

    def as_record(self) -> dict:
        d = asdict(self)
        for k in ("reasoning", "final_answer", "lean_solution"):
            d.pop(k)
        return d


def split_reasoning(content: str | None, reasoning_field: str | None = None) -> tuple[str | None, str | None, str | None, str]:
    """Return (reasoning, answer, source, status)."""
    content = content or ""
    if reasoning_field is not None and reasoning_field.strip():
        answer = content
        status = "ok"
        if THINK_OPEN in answer or THINK_CLOSE in answer:
            status = "malformed_delimiters"  # think tags leaked into the answer channel
        return reasoning_field, answer, "field", status
    n_open, n_close = content.count(THINK_OPEN), content.count(THINK_CLOSE)
    if n_close >= 1:
        head, _, answer = content.rpartition(THINK_CLOSE) if n_close > 1 else content.partition(THINK_CLOSE)
        if THINK_OPEN in head:
            reasoning = head.split(THINK_OPEN, 1)[1]
            source = "think_tags"
        else:
            reasoning = head
            source = "implicit_open_tag"
        status = "ok" if (n_open <= 1 and n_close == 1) else "malformed_delimiters"
        if not reasoning.strip():
            status = "empty"
        return reasoning, answer, source, status
    if n_open >= 1:
        reasoning = content.split(THINK_OPEN, 1)[1]
        return reasoning, None, "unterminated", "unterminated_think"
    return None, content, None, "missing"


def extract_lean(answer: str | None) -> tuple[str | None, str, int]:
    if not answer or not answer.strip():
        return None, "missing", 0
    lean_blocks = _LEAN_BLOCK.findall(answer)
    if lean_blocks:
        status = "ok_lean_block" if len(lean_blocks) == 1 else "multiple_blocks_last_used"
        return lean_blocks[-1][1], status, len(lean_blocks)
    generic = _ANY_BLOCK.findall(answer)
    if generic:
        status = "ok_generic_block" if len(generic) == 1 else "multiple_blocks_last_used"
        return generic[-1], status, len(generic)
    return None, "missing", 0


def extract_python(answer: str | None) -> tuple[str | None, str, int]:
    """LiveCodeBench's rule (utils/extraction_utils.extract_code): the text between the last two
    lines containing ``` in the final answer. Status: ok | multiple_blocks_last_used | missing."""
    if not answer or not answer.strip():
        return None, "missing", 0
    lines = answer.split("\n")
    fence = [i for i, line in enumerate(lines) if "```" in line]
    if len(fence) < 2:
        return None, "missing", 0
    n_blocks = len(fence) // 2
    code = "\n".join(lines[fence[-2] + 1: fence[-1]])
    if not code.strip():
        return None, "missing", n_blocks
    return code, ("ok" if n_blocks == 1 else "multiple_blocks_last_used"), n_blocks


def parse_code_response(content: str | None, reasoning_field: str | None = None) -> tuple[ParsedResponse, str | None, str, int]:
    """Parse a response whose answer is a Python program. Returns (parsed, code, code_status,
    n_code_blocks); the Lean fields of ``parsed`` are not used for code benchmarks."""
    parsed = parse_response(content, reasoning_field)
    code, status, n = extract_python(parsed.final_answer)
    return parsed, code, status, n


def parse_response(content: str | None, reasoning_field: str | None = None) -> ParsedResponse:
    reasoning, answer, source, rstatus = split_reasoning(content, reasoning_field)
    if rstatus == "ok" and reasoning is not None and not reasoning.strip():
        rstatus = "empty"
    if answer is None:
        astatus = "missing"
    elif not answer.strip():
        astatus = "empty"
    else:
        astatus = "ok"
    lean, lstatus, nblocks = extract_lean(answer)
    return ParsedResponse(reasoning, answer, lean, source, rstatus, astatus, lstatus, nblocks)


def repetition_metrics(text: str | None, tail_chars: int = 4000) -> dict:
    """Cheap degeneracy indicators (recorded, never used to drop attempts silently).

    * ``compression_ratio``: zlib-compressed size / raw size of the whole text (low = repetitive)
    * ``tail_dup_line_frac``: fraction of non-empty lines in the last ``tail_chars`` characters
      that duplicate an earlier line in that tail
    """
    if not text:
        return {"compression_ratio": None, "tail_dup_line_frac": None, "degenerate_flag": None}
    raw = text.encode("utf-8", "replace")
    ratio = len(zlib.compress(raw, 6)) / max(1, len(raw))
    lines = [l.strip() for l in text[-tail_chars:].splitlines() if l.strip()]
    seen, dup = set(), 0
    for l in lines:
        dup += l in seen
        seen.add(l)
    frac = dup / len(lines) if lines else 0.0
    return {"compression_ratio": round(ratio, 4), "tail_dup_line_frac": round(frac, 4),
            "degenerate_flag": bool(frac > 0.5 or ratio < 0.08)}
