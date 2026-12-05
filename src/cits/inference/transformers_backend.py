"""Local Hugging Face Transformers backend (GPU hosts; slow but fully reproducible).

Requires the optional ``transformers`` extra. The full decoded continuation (including
``<think>``/``</think>`` markers, excluding padding/EOS) is returned in ``content`` so the
standard parser separates reasoning and answer. ``enable_thinking=True`` is passed to the chat
template (Qwen3 convention; ignored by templates that do not use it).
"""

from __future__ import annotations

import time
from typing import Any

from .base import GenerationRequest, GenerationResult


class TransformersBackend:
    name = "transformers"

    def __init__(self, model_id: str, revision: str | None = None, dtype: str = "auto",
                 device_map: str = "auto", enable_thinking: bool = True):
        import torch  # noqa: F401  (import errors surface early)
        from transformers import AutoModelForCausalLM, AutoTokenizer
        self.model_id, self.revision, self.enable_thinking = model_id, revision, enable_thinking
        self.tok = AutoTokenizer.from_pretrained(model_id, revision=revision)
        self.model = AutoModelForCausalLM.from_pretrained(model_id, revision=revision, torch_dtype=dtype,
                                                          device_map=device_map)

    def describe(self) -> dict[str, Any]:
        import torch, transformers
        return {"backend": self.name, "model_id": self.model_id, "revision": self.revision,
                "transformers": transformers.__version__, "torch": torch.__version__,
                "device": str(self.model.device), "enable_thinking": self.enable_thinking}

    def generate(self, req: GenerationRequest) -> GenerationResult:
        import torch
        sp = req.sampling
        t0 = time.perf_counter()
        try:
            prompt = self.tok.apply_chat_template(req.messages, tokenize=False, add_generation_prompt=True,
                                                  enable_thinking=self.enable_thinking)
            inputs = self.tok(prompt, return_tensors="pt").to(self.model.device)
            if req.seed is not None:
                torch.manual_seed(req.seed)
            kw = dict(do_sample=sp.temperature > 0, temperature=sp.temperature, top_p=sp.top_p,
                      max_new_tokens=sp.max_new_tokens)
            if sp.top_k is not None:
                kw["top_k"] = sp.top_k
            if sp.min_p is not None:
                kw["min_p"] = sp.min_p
            if sp.repetition_penalty is not None:
                kw["repetition_penalty"] = sp.repetition_penalty
            out = self.model.generate(**inputs, **kw)
            new = out[0, inputs["input_ids"].shape[1]:]
            eos_ids = {self.tok.eos_token_id, self.tok.pad_token_id} - {None}
            hit_eos = len(new) > 0 and int(new[-1]) in eos_ids
            text = self.tok.decode(new, skip_special_tokens=False)
            for special in (self.tok.eos_token, self.tok.pad_token, "<|im_end|>", "<|endoftext|>"):
                if special:
                    text = text.replace(special, "")
            finish = "stop" if hit_eos or len(new) < sp.max_new_tokens else "length"
            raw = {"prompt_text": prompt, "completion_text": text, "n_prompt_tokens": int(inputs["input_ids"].shape[1]),
                   "n_completion_tokens": int(len(new))}
            return GenerationResult(req.request_id, "truncated" if finish == "length" else "ok", text, None, finish, raw,
                                    usage={"prompt_tokens": raw["n_prompt_tokens"], "completion_tokens": raw["n_completion_tokens"]},
                                    latency_seconds=time.perf_counter() - t0, backend=self.name,
                                    backend_metadata=self.describe(), seed_honoured=True)
        except Exception as e:  # surfaced as infrastructure error, never as a reasoning failure
            return GenerationResult(req.request_id, "error_infra", None, None, None, None,
                                    latency_seconds=time.perf_counter() - t0, backend=self.name, error=repr(e))
