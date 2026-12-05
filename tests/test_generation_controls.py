"""Rate-limit handling, request limits and .env loading for the generation stage (no network)."""
import os
from pathlib import Path

import httpx
import pytest

from cits.cli import load_dotenv
from cits.inference import openai_compat
from cits.inference.base import GenerationRequest, GenerationResult, SamplingParams
from cits.inference.openai_compat import AuthError, OpenAICompatBackend, RateLimited

ROOT = Path(__file__).resolve().parents[1]


def _req():
    return GenerationRequest(messages=[{"role": "user", "content": "hi"}], sampling=SamplingParams(),
                             seed=1, model="m", request_id="p__a000")


def _patch_http(monkeypatch, handler):
    real = httpx.Client
    monkeypatch.setattr(openai_compat.httpx, "Client",
                        lambda timeout=None: real(transport=httpx.MockTransport(handler), timeout=timeout))
    monkeypatch.setattr(openai_compat.time, "sleep", lambda s: None)


def test_exhausted_429_raises_rate_limited(monkeypatch):
    _patch_http(monkeypatch, lambda r: httpx.Response(429, json={"error": {"message": "free-models-per-day"}}))
    with pytest.raises(RateLimited, match="429"):
        OpenAICompatBackend("https://x/api/v1", max_retries=1).generate(_req())


@pytest.mark.parametrize("code", [401, 402, 403])
def test_refused_key_raises_auth_error(monkeypatch, code):
    _patch_http(monkeypatch, lambda r: httpx.Response(code, json={"error": {"message": "nope"}}))
    with pytest.raises(AuthError, match=str(code)):
        OpenAICompatBackend("https://x/api/v1").generate(_req())


def test_missing_key_raises_auth_error(monkeypatch):
    monkeypatch.setenv("TEST_CITS_EMPTY_KEY", "")
    with pytest.raises(AuthError, match="TEST_CITS_EMPTY_KEY"):
        OpenAICompatBackend("https://x/api/v1", api_key_env="TEST_CITS_EMPTY_KEY").generate(_req())


def test_server_errors_stay_infra_errors(monkeypatch):
    _patch_http(monkeypatch, lambda r: httpx.Response(503, text="busy"))
    res = OpenAICompatBackend("https://x/api/v1", max_retries=1).generate(_req())
    assert res.status == "error_infra"


def test_reasoning_field_and_key_header(monkeypatch):
    seen = {}

    def handler(r):
        seen["auth"] = r.headers.get("authorization")
        return httpx.Response(200, json={"provider": "P", "choices": [{"finish_reason": "stop", "message": {
            "content": "answer", "reasoning": "step one. step two."}}], "usage": {"completion_tokens": 9}})
    _patch_http(monkeypatch, handler)
    monkeypatch.setenv("TEST_CITS_KEY", "sk-test")
    res = OpenAICompatBackend("https://x/api/v1", api_key_env="TEST_CITS_KEY").generate(_req())
    assert (res.status, res.reasoning_field, res.backend_metadata["provider"]) == ("ok", "step one. step two.", "P")
    assert seen["auth"] == "Bearer sk-test"


def test_load_dotenv_does_not_override(tmp_path, monkeypatch):
    f = tmp_path / ".env"
    f.write_text('# comment\nexport CITS_A="one"\nCITS_B=two\nCITS_C=three\n\nnot a line\n')
    monkeypatch.setenv("CITS_C", "kept")
    monkeypatch.delenv("CITS_A", raising=False)
    monkeypatch.delenv("CITS_B", raising=False)
    assert sorted(load_dotenv(f)) == ["CITS_A", "CITS_B"]
    assert (os.environ["CITS_A"], os.environ["CITS_B"], os.environ["CITS_C"]) == ("one", "two", "kept")
    assert load_dotenv(tmp_path / "missing") == []


class _FakeBackend:
    """Answers `ok` for the first `n_ok` requests, then behaves like an exhausted daily cap."""

    def __init__(self, n_ok):
        self.n_ok, self.calls = n_ok, 0

    def generate(self, req):
        self.calls += 1
        if self.calls > self.n_ok:
            raise RateLimited("HTTP 429: free-models-per-day")
        return GenerationResult(req.request_id, "ok", "no code here", "thinking. more thinking.", "stop", {},
                                usage={}, latency_seconds=0.0, backend="fake")


@pytest.mark.skipif(not (ROOT / "data/external/lean-eval").exists(), reason="lean-eval not fetched")
@pytest.mark.parametrize("n_ok,limit,expected_rows", [(2, None, 2), (99, 1, 1)])
def test_generate_stops_at_rate_limit_or_request_limit(tmp_path, monkeypatch, n_ok, limit, expected_rows):
    from cits.experiments import runner as runner_mod
    from cits.experiments.config import ExperimentConfig
    from cits.experiments.schema import read_jsonl

    cfg = ExperimentConfig.load(ROOT / "configs/smoke_test.yaml")
    cfg.output_dir = tmp_path / "run"
    fake = _FakeBackend(n_ok)
    monkeypatch.setattr(runner_mod, "make_backend", lambda c: fake)
    r = runner_mod.Runner(cfg)
    r.generate(limit=limit)
    rows = read_jsonl(cfg.output_dir / "generations.jsonl")
    assert len(rows) == expected_rows                      # no row written for the rate-limited request
    fake.n_ok = 99
    r.generate()                                           # a later run resumes and completes the rest
    assert len(read_jsonl(cfg.output_dir / "generations.jsonl")) == len(cfg.problems) * cfg.attempts_per_problem
