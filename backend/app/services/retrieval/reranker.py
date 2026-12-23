"""Optional local cross-encoder reranker for the P3 prototype.

The reranker only scores a bounded candidate pool returned by retrieval. It is
local-only by default and is never used to retrieve new evidence or to bypass
the citation-grounding contract. Remote rerankers need a separate provider
with explicit data-policy approval, timeout/retry and redaction.
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

DEFAULT_RERANKER_MODEL = "BAAI/bge-reranker-base"


class Reranker(Protocol):
    def describe(self) -> dict[str, Any]: ...

    def score_pairs(self, query: str, passages: Sequence[str]) -> list[float]: ...


@dataclass
class LocalCrossEncoderReranker:
    model_id: str = DEFAULT_RERANKER_MODEL
    device: str = "auto"
    dtype: str = "auto"
    max_length: int = 512
    batch_size: int = 16
    local_files_only: bool = True
    revision: str | None = None

    _model: Any = field(default=None, init=False, repr=False)
    _tokenizer: Any = field(default=None, init=False, repr=False)
    _resolved_device: str = field(default="", init=False)
    _resolved_dtype: str = field(default="", init=False)
    _load_seconds: float = field(default=0.0, init=False)
    _model_revision: str | None = field(default=None, init=False)
    _model_path: str | None = field(default=None, init=False)
    _scored_pairs: int = field(default=0, init=False)
    _last_call_stats: dict[str, Any] = field(default_factory=dict, init=False)

    def _ensure_loaded(self) -> None:
        if self._model is not None:
            return
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        started = time.perf_counter()
        device = self.device
        if device == "auto":
            device = "cuda" if torch.cuda.is_available() else "cpu"
        resolved_dtype = self.dtype
        if resolved_dtype == "auto":
            if device == "cuda":
                resolved_dtype = "float16"
            else:
                resolved_dtype = "float32"
        torch_dtype = {
            "float16": torch.float16,
            "bfloat16": torch.bfloat16,
            "float32": torch.float32,
        }.get(resolved_dtype)
        if torch_dtype is None:
            raise ValueError(f"unsupported reranker dtype: {resolved_dtype}")

        self._model_path, self._model_revision = _resolve_snapshot(self.model_id, self.revision)
        load_kwargs: dict[str, Any] = {"local_files_only": self.local_files_only}
        if self.revision:
            load_kwargs["revision"] = self.revision
        tokenizer = AutoTokenizer.from_pretrained(self.model_id, **load_kwargs)
        try:
            model = AutoModelForSequenceClassification.from_pretrained(
                self.model_id,
                dtype=torch_dtype,
                **load_kwargs,
            )
        except TypeError:
            model = AutoModelForSequenceClassification.from_pretrained(
                self.model_id,
                torch_dtype=torch_dtype,
                **load_kwargs,
            )
        model = model.to(device)
        model.eval()
        self._tokenizer = tokenizer
        self._model = model
        self._resolved_device = device
        self._resolved_dtype = resolved_dtype
        self._load_seconds = time.perf_counter() - started

    def load(self) -> dict[str, Any]:
        self._ensure_loaded()
        return self.describe()

    def _score_batch(self, pairs: Sequence[tuple[str, str]], batch_size: int) -> list[float]:
        import torch

        self._ensure_loaded()
        assert self._tokenizer is not None and self._model is not None
        scores: list[float] = []
        for start in range(0, len(pairs), max(1, batch_size)):
            batch = list(pairs[start : start + max(1, batch_size)])
            queries = [query for query, _ in batch]
            passages = [passage for _, passage in batch]
            encoded = self._tokenizer(
                queries,
                passages,
                padding=True,
                truncation=True,
                max_length=self.max_length,
                return_tensors="pt",
            )
            encoded = {key: value.to(self._resolved_device) for key, value in encoded.items()}
            with torch.inference_mode():
                logits = self._model(**encoded).logits.view(-1)
                batch_scores = torch.sigmoid(logits.float()).detach().cpu().tolist()
            scores.extend(float(item) for item in batch_scores)
        return scores

    def score_pairs_batch(
        self,
        pairs: Sequence[tuple[str, str]],
        *,
        batch_size: int | None = None,
    ) -> list[float]:
        started = time.perf_counter()
        effective_batch = max(1, int(batch_size or self.batch_size))
        scores = self._score_batch(pairs, effective_batch)
        elapsed = time.perf_counter() - started
        self._scored_pairs += len(pairs)
        self._last_call_stats = {
            "num_pairs": len(pairs),
            "batches": (len(pairs) + effective_batch - 1) // effective_batch,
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
            "last_call": dict(self._last_call_stats),
        }
        try:
            with open("/proc/self/status", encoding="utf-8") as handle:
                for line in handle:
                    if line.startswith(("VmRSS:", "VmHWM:")):
                        name, rest = line.split(":", 1)
                        parts = rest.strip().split()
                        if parts and parts[0].isdigit():
                            key = "rss_bytes" if name == "VmRSS" else "peak_rss_bytes"
                            stats[key] = int(parts[0]) * 1024
        except OSError:
            pass
        if self._model is not None:
            import torch

            if torch.cuda.is_available():
                stats["gpu_memory_allocated_bytes"] = int(torch.cuda.memory_allocated())
                stats["gpu_peak_memory_allocated_bytes"] = int(torch.cuda.max_memory_allocated())
                stats["gpu_memory_reserved_bytes"] = int(torch.cuda.memory_reserved())
        return stats

    def describe(self) -> dict[str, Any]:
        return {
            "provider": "local_transformers",
            "task": "reranker",
            "model_id": self.model_id,
            "model_revision": self._model_revision,
            "model_path": self._model_path,
            "device": self._resolved_device or self.device,
            "dtype": self._resolved_dtype or self.dtype,
            "max_length": self.max_length,
            "batch_size": self.batch_size,
            "local_files_only": self.local_files_only,
            "external_provider_used": False,
            "load_seconds": round(self._load_seconds, 4),
        }


def _resolve_snapshot(model_id: str, revision: str | None) -> tuple[str | None, str | None]:
    from app.services.retrieval.embedding import _resolve_local_snapshot

    return _resolve_local_snapshot(model_id, revision)
