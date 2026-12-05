from cits.inference.trace_parser import extract_lean, parse_response, repetition_metrics, split_reasoning

LEAN = "```lean\nimport Mathlib\nnamespace Submission\ntheorem t : 1 = 1 := rfl\nend Submission\n```"


def test_dedicated_field():
    p = parse_response("Final.\n" + LEAN, reasoning_field="I think hard.")
    assert p.reasoning == "I think hard." and p.reasoning_source == "field" and p.reasoning_status == "ok"
    assert "theorem t" in p.lean_solution and p.lean_status == "ok_lean_block"


def test_think_tags():
    p = parse_response("<think>\nplan the proof\n</think>\n\nAnswer:\n" + LEAN)
    assert p.reasoning.strip() == "plan the proof" and p.reasoning_source == "think_tags"
    assert p.final_answer.strip().startswith("Answer:")


def test_implicit_open_tag():
    # Qwen3 / R1 chat templates put <think> in the prompt; output starts inside the thought
    p = parse_response("plan the proof\n</think>\n" + LEAN)
    assert p.reasoning.strip() == "plan the proof" and p.reasoning_source == "implicit_open_tag"
    assert p.lean_solution is not None


def test_unterminated_think_is_truncation():
    p = parse_response("<think>\nlong thought that never ends")
    assert p.reasoning_status == "unterminated_think" and p.final_answer is None
    assert p.answer_status == "missing" and p.lean_status == "missing"


def test_missing_reasoning():
    p = parse_response("Just an answer\n" + LEAN)
    assert p.reasoning is None and p.reasoning_status == "missing" and p.lean_solution


def test_multiple_close_tags_flagged():
    r, a, src, status = split_reasoning("a</think>b</think>c")
    assert status == "malformed_delimiters"


def test_leaked_tags_in_answer_with_field():
    p = parse_response("<think>x</think> answer", reasoning_field="real reasoning")
    assert p.reasoning_status == "malformed_delimiters"


def test_last_lean_block_used():
    two = "```lean\nfirst\n```\ntext\n```lean\nsecond\n```"
    code, status, n = extract_lean(two)
    assert code.strip() == "second" and status == "multiple_blocks_last_used" and n == 2


def test_generic_block_fallback():
    code, status, n = extract_lean("```\ntheorem x : True := trivial\n```")
    assert status == "ok_generic_block" and "theorem" in code


def test_repetition_metrics():
    assert repetition_metrics("loop forever\n" * 400)["degenerate_flag"] is True
    varied = "\n".join(f"step {i}: consider case {i * 7 % 13} and bound {i ** 2}" for i in range(200))
    assert repetition_metrics(varied)["degenerate_flag"] is False
    assert repetition_metrics(None)["degenerate_flag"] is None
