"""Local Qwen3-Reranker provider (causal yes/no scoring).

Qwen3-Reranker models are decoder LLMs, not sequence-classification heads:
the official scoring method renders ``<Instruct>/<Query>/<Document>`` inside
the chat template and reads the ``yes``/``no`` logits at the final position.
This provider implements that method behind the shared ``Reranker``
protocol so it can be swapped with the remote SiliconFlow Qwen3-Reranker
with only the parameter size (and deployment location) changing.
"""

from __future__ import annotations

import hashlib
import math
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from app.schemas.pipeline import LOCAL_RERANKER_MODEL, QWEN_RERANK_INSTRUCTION

DEFAULT_QWEN_RERANKER_MODEL = LOCAL_RERANKER_MODEL

_RERANKER_SYSTEM_PROMPT = (
    "Judge whether the Document meets the requirements based on the Query and "
    'the Instruct provided. Note that the answer can only be "yes" or "no".'
)
_RERANKER_PREFIX = f"<|im_start|>system\n{_RERANKER_SYSTEM_PROMPT}<|im_end|>\n<|im_start|>user\n"
_RERANKER_SUFFIX = "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"


def format_reranker_instruction(instruction: str, query: str, document: str) -> str:
    return f"<Instruct>: {instruction}\n<Query>: {query}\n<Document>: {document}"


def yes_probability(yes_logit: float, no_logit: float) -> float:
    """Return p(yes) from the yes/no logits (stable two-class softmax)."""
    if not (math.isfinite(yes_logit) and math.isfinite(no_logit)):
        raise ValueError("reranker logits must be finite")
    top = max(yes_logit, no_logit)
    exp_yes = math.exp(yes_logit - top)
    exp_no = math.exp(no_logit - top)
    return exp_yes / (exp_yes + exp_no)


@dataclass
class LocalQwen3Reranker:
    model_id: str = DEFAULT_QWEN_RERANKER_MODEL
    revision: str | None = None
    device: str = "auto"
    dtype: str = "auto"
    max_length: int = 1024
    batch_size: int = 8
    local_files_only: bool = True
    instruction: str = QWEN_RERANK_INSTRUCTION

    _model: Any = field(default=None, init=False, repr=False)
    _tokenizer: Any = field(default=None, init=False, repr=False)
    _true_token_id: int = field(default=-1, init=False, repr=False)
    _false_token_id: int = field(default=-1, init=False, repr=False)
    _resolved_device: str = field(default="", init=False)
    _resolved_dtype: str = field(default="", init=False)
    _load_seconds: float = field(default=0.0, init=False)
    _model_revision: str | None = field(default=None, init=False)
    _model_path: str | None = field(default=None, init=False)
    _scored_pairs: int = field(default=0, init=False)
    _last_call_stats: dict[str, Any] = field(default_factory=dict, init=False)
    _truncated_pairs: int = field(default=0, init=False)

    def _ensure_loaded(self) -> None:
        if self._model is not None:
            return
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        started = time.perf_counter()
        device = self.device
        if device == "auto":
            device = "cuda" if torch.cuda.is_available() else "cpu"
        resolved_dtype = self.dtype
        if resolved_dtype == "auto":
            if device == "cuda":
                resolved_dtype = "bfloat16" if torch.cuda.is_bf16_supported() else "float16"
            else:
                resolved_dtype = "float32"
        torch_dtype = {
            "float16": torch.float16,
            "bfloat16": torch.bfloat16,
            "float32": torch.float32,
        }.get(resolved_dtype)
        if torch_dtype is None:
            raise ValueError(f"unsupported reranker dtype: {resolved_dtype}")

        from app.services.retrieval.embedding import _resolve_local_snapshot

        self._model_path, self._model_revision = _resolve_local_snapshot(
            self.model_id, self.revision
        )
        load_kwargs: dict[str, Any] = {"local_files_only": self.local_files_only}
        if self.revision:
            load_kwargs["revision"] = self.revision
        tokenizer = AutoTokenizer.from_pretrained(self.model_id, padding_side="left", **load_kwargs)
        try:
            model = AutoModelForCausalLM.from_pretrained(
                self.model_id, dtype=torch_dtype, **load_kwargs
            )
        except TypeError:
            model = AutoModelForCausalLM.from_pretrained(
                self.model_id, torch_dtype=torch_dtype, **load_kwargs
            )
        model = model.to(device)
        model.eval()
        self._tokenizer = tokenizer
        self._model = model
        self._resolved_device = device
        self._resolved_dtype = resolved_dtype
        self._true_token_id = int(tokenizer.convert_tokens_to_ids("yes"))
        self._false_token_id = int(tokenizer.convert_tokens_to_ids("no"))
        if self._true_token_id < 0 or self._false_token_id < 0:
            raise RuntimeError("reranker tokenizer does not expose yes/no tokens")
        self._load_seconds = time.perf_counter() - started

    def load(self) -> dict[str, Any]:
        self._ensure_loaded()
        return self.describe()

    def _prepare_batch(self, texts: Sequence[str]) -> Any:
        tokenizer = self._tokenizer
        prefix_tokens = tokenizer.encode(_RERANKER_PREFIX, add_special_tokens=False)
        suffix_tokens = tokenizer.encode(_RERANKER_SUFFIX, add_special_tokens=False)
        budget = max(1, self.max_length - len(prefix_tokens) - len(suffix_tokens))
        encoded = tokenizer(
            list(texts),
            padding=False,
            truncation="longest_first",
            return_attention_mask=False,
            max_length=budget,
        )
        input_ids = [prefix_tokens + list(ids) + suffix_tokens for ids in encoded["input_ids"]]
        self._truncated_pairs += sum(1 for ids in encoded["input_ids"] if len(ids) >= budget)
        padded = tokenizer.pad(
            {"input_ids": input_ids}, padding=True, return_tensors="pt", max_length=self.max_length
        )
        device = getattr(self._model, "device", None)
        if device is not None:
            padded = {key: value.to(device) for key, value in padded.items()}
        return padded

    def _score_batch(self, texts: Sequence[str]) -> list[float]:
        import torch

        self._ensure_loaded()
        inputs = self._prepare_batch(texts)
        with torch.inference_mode():
            logits = self._model(**inputs).logits[:, -1, :]
            yes_logits = logits[:, self._true_token_id].float()
            no_logits = logits[:, self._false_token_id].float()
            stacked = torch.stack([no_logits, yes_logits], dim=1)
            probs = torch.softmax(stacked, dim=1)[:, 1]
        return [float(item) for item in probs.detach().cpu().tolist()]

    def score_pairs_batch(
        self, pairs: Sequence[tuple[str, str]], *, batch_size: int | None = None
    ) -> list[float]:
        started = time.perf_counter()
        effective_batch = max(1, int(batch_size or self.batch_size))
        texts = [
            format_reranker_instruction(self.instruction, str(query), str(passage))
            for query, passage in pairs
        ]
        scores: list[float] = []
        for start in range(0, len(texts), effective_batch):
            scores.extend(self._score_batch(texts[start : start + effective_batch]))
        elapsed = time.perf_counter() - started
        self._scored_pairs += len(pairs)
        self._last_call_stats = {
            "num_pairs": len(pairs),
            "batches": (len(pairs) + effective_batch - 1) // effective_batch if pairs else 0,
            "batch_size": effective_batch,
            "elapsed_ms": round(elapsed * 1000, 3),
        }
        return scores

    def score_pairs(self, query: str, passages: Sequence[str]) -> list[float]:
        pairs = [(str(query), str(passage)) for passage in passages]
        return self.score_pairs_batch(pairs)

    def stats(self) -> dict[str, Any]:
        stats: dict[str, Any] = {
            "scored_pairs": self._scored_pairs,
            "truncated_pairs": self._truncated_pairs,
            "last_call": dict(self._last_call_stats),
        }
        try:
            with open("/proc/self/status", encoding="utf-8") as handle:
                for line in handle:
                    if line.startswith("VmRSS:"):
                        stats["rss_bytes"] = int(line.split()[1]) * 1024
                    elif line.startswith("VmHWM:"):
                        stats["peak_rss_bytes"] = int(line.split()[1]) * 1024
        except OSError:
            pass
        if self._model is not None:
            import torch

            if torch.cuda.is_available():
                stats["gpu_memory_allocated_bytes"] = int(torch.cuda.memory_allocated())
                stats["gpu_peak_memory_allocated_bytes"] = int(torch.cuda.max_memory_allocated())
        return stats

    def describe(self) -> dict[str, Any]:
        return {
            "provider": "local_qwen3",
            "task": "reranker",
            "model_id": self.model_id,
            "model_revision": self._model_revision or self.revision,
            "model_path": self._model_path,
            "device": self._resolved_device or self.device,
            "dtype": self._resolved_dtype or self.dtype,
            "max_length": self.max_length,
            "batch_size": self.batch_size,
            "local_files_only": self.local_files_only,
            "instruction_sha256": hashlib.sha256(self.instruction.encode("utf-8")).hexdigest(),
            "external_provider_used": False,
            "load_seconds": round(self._load_seconds, 4),
        }
