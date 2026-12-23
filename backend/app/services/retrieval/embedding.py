"""Local Chinese embedding provider for the P3 retrieval prototype.

Only local model inference is implemented here. Raw requirement/material text
is never sent to a remote service; ``local_files_only=True`` is the default so
model loading cannot trigger a download or an implicit remote call. Any remote
embedding provider must be added separately with its own data-policy gate,
timeouts/retries, redaction and version metadata.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

DEFAULT_EMBEDDING_MODEL = "Qwen/Qwen3-Embedding-0.6B"
DEFAULT_QUERY_INSTRUCTION = "为以下招投标要求检索相关的企业材料证据"


class EmbeddingProvider(Protocol):
    @property
    def dimension(self) -> int: ...

    def describe(self) -> dict[str, Any]: ...

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]: ...

    def embed_query(self, query: str) -> list[float]: ...


def _read_process_memory_bytes() -> dict[str, int]:
    values: dict[str, int] = {}
    try:
        with open("/proc/self/status", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith(("VmRSS:", "VmHWM:")):
                    name, rest = line.split(":", 1)
                    parts = rest.strip().split()
                    if parts and parts[0].isdigit():
                        values[name] = int(parts[0]) * 1024
    except OSError:
        pass
    return {
        "rss_bytes": values.get("VmRSS", 0),
        "peak_rss_bytes": values.get("VmHWM", 0),
    }


@dataclass
class LocalQwenEmbeddingProvider:
    """Qwen3-Embedding inference with lazy PyTorch/Transformers imports.

    The module stays importable in environments without ``torch`` so backend
    tests and fallback paths do not require the optional ML dependencies.
    """

    model_id: str = DEFAULT_EMBEDDING_MODEL
    device: str = "auto"
    dtype: str = "auto"
    max_length: int = 512
    batch_size: int = 16
    query_instruction: str = DEFAULT_QUERY_INSTRUCTION
    local_files_only: bool = True
    revision: str | None = None

    _model: Any = field(default=None, init=False, repr=False)
    _tokenizer: Any = field(default=None, init=False, repr=False)
    _resolved_device: str = field(default="", init=False)
    _resolved_dtype: str = field(default="", init=False)
    _dimension: int = field(default=0, init=False)
    _load_seconds: float = field(default=0.0, init=False)
    _model_revision: str | None = field(default=None, init=False)
    _model_path: str | None = field(default=None, init=False)
    _total_encoded_texts: int = field(default=0, init=False)
    _total_encoded_tokens: int = field(default=0, init=False)
    _last_call_stats: dict[str, Any] = field(default_factory=dict, init=False)

    def _ensure_loaded(self) -> None:
        if self._model is not None:
            return
        import torch
        from transformers import AutoModel, AutoTokenizer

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
            raise ValueError(f"unsupported embedding dtype: {resolved_dtype}")

        self._model_path, self._model_revision = _resolve_local_snapshot(
            self.model_id, self.revision
        )
        load_kwargs: dict[str, Any] = {
            "local_files_only": self.local_files_only,
        }
        if self.revision:
            load_kwargs["revision"] = self.revision
        tokenizer = AutoTokenizer.from_pretrained(
            self.model_id,
            padding_side="left",
            **load_kwargs,
        )
        try:
            model = AutoModel.from_pretrained(
                self.model_id,
                dtype=torch_dtype,
                **load_kwargs,
            )
        except TypeError:
            # Transformers < 4.56 uses ``torch_dtype``.
            model = AutoModel.from_pretrained(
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
        hidden_size = getattr(getattr(model, "config", None), "hidden_size", None)
        if hidden_size is None:
            raise RuntimeError("embedding model config does not expose hidden_size")
        self._dimension = int(hidden_size)
        self._load_seconds = time.perf_counter() - started

    def load(self) -> dict[str, Any]:
        self._ensure_loaded()
        return self.describe()

    @property
    def dimension(self) -> int:
        self._ensure_loaded()
        return self._dimension

    def format_query(self, query: str) -> str:
        if self.query_instruction.strip():
            return f"Instruct: {self.query_instruction.strip()}\nQuery: {query}"
        return query

    def _encode_batch(self, texts: Sequence[str]) -> tuple[list[list[float]], int]:
        import torch
        import torch.nn.functional as functional

        self._ensure_loaded()
        assert self._tokenizer is not None and self._model is not None
        encoded = self._tokenizer(
            list(texts),
            padding=True,
            truncation=True,
            max_length=self.max_length,
            return_tensors="pt",
        )
        token_count = int(encoded["attention_mask"].sum().item())
        encoded = {key: value.to(self._resolved_device) for key, value in encoded.items()}
        with torch.inference_mode():
            output = self._model(**encoded)
            hidden = output.last_hidden_state
            # Left padding + last-token pooling (Qwen3-Embedding convention).
            vectors = functional.normalize(hidden[:, -1].float(), p=2, dim=1)
        return vectors.detach().cpu().tolist(), token_count

    def _encode(self, texts: Sequence[str], *, batch_size: int | None = None) -> list[list[float]]:
        self._ensure_loaded()
        started = time.perf_counter()
        effective_batch = max(1, int(batch_size or self.batch_size))
        vectors: list[list[float]] = []
        total_tokens = 0
        batches = 0
        for start in range(0, len(texts), effective_batch):
            batch = list(texts[start : start + effective_batch])
            if not batch:
                continue
            batch_vectors, token_count = self._encode_batch(batch)
            vectors.extend(batch_vectors)
            total_tokens += token_count
            batches += 1
        elapsed = time.perf_counter() - started
        self._total_encoded_texts += len(texts)
        self._total_encoded_tokens += total_tokens
        self._last_call_stats = {
            "num_texts": len(texts),
            "total_tokens": total_tokens,
            "batches": batches,
            "batch_size": effective_batch,
            "elapsed_ms": round(elapsed * 1000, 3),
        }
        return vectors

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return self._encode([str(text) for text in texts])

    def embed_query(self, query: str) -> list[float]:
        vectors = self._encode([self.format_query(str(query))])
        return vectors[0]

    def stats(self) -> dict[str, Any]:
        stats: dict[str, Any] = {
            **_read_process_memory_bytes(),
            "total_encoded_texts": self._total_encoded_texts,
            "total_encoded_tokens": self._total_encoded_tokens,
            "last_call": dict(self._last_call_stats),
        }
        if self._model is not None:
            import torch

            stats["gpu_available"] = torch.cuda.is_available()
            if torch.cuda.is_available():
                stats["gpu_memory_allocated_bytes"] = int(torch.cuda.memory_allocated())
                stats["gpu_peak_memory_allocated_bytes"] = int(torch.cuda.max_memory_allocated())
                stats["gpu_memory_reserved_bytes"] = int(torch.cuda.memory_reserved())
        return stats

    def describe(self) -> dict[str, Any]:
        return {
            "provider": "local_transformers",
            "task": "embedding",
            "model_id": self.model_id,
            "model_revision": self._model_revision,
            "model_path": self._model_path,
            "device": self._resolved_device or self.device,
            "dtype": self._resolved_dtype or self.dtype,
            "max_length": self.max_length,
            "batch_size": self.batch_size,
            "local_files_only": self.local_files_only,
            "query_instruction_sha256": hashlib.sha256(
                self.query_instruction.encode("utf-8")
            ).hexdigest(),
            "external_provider_used": False,
            "load_seconds": round(self._load_seconds, 4),
        }


def _resolve_local_snapshot(model_id: str, revision: str | None) -> tuple[str | None, str | None]:
    """Resolve Hugging Face cache snapshot metadata when available."""

    try:
        from huggingface_hub import snapshot_download

        path = snapshot_download(
            model_id,
            revision=revision,
            local_files_only=True,
        )
        resolved_revision = os.path.basename(path.rstrip("/")) or revision
        return path, revision or resolved_revision
    except Exception:
        pass
    try:
        cache_root = os.environ.get("HF_HUB_CACHE") or os.path.join(
            os.environ.get("HF_HOME", os.path.expanduser("~/.cache/huggingface")),
            "hub",
        )
        repo_dir = os.path.join(cache_root, "models--" + model_id.replace("/", "--"))
        if revision:
            candidate = os.path.join(repo_dir, "snapshots", revision)
            if os.path.isdir(candidate):
                return candidate, revision
        refs_main = os.path.join(repo_dir, "refs", "main")
        resolved = revision
        if os.path.isfile(refs_main):
            with open(refs_main, encoding="utf-8") as handle:
                resolved = handle.read().strip() or revision
        snapshots_dir = os.path.join(repo_dir, "snapshots")
        if resolved and os.path.isdir(os.path.join(snapshots_dir, resolved)):
            return os.path.join(snapshots_dir, resolved), resolved
        if os.path.isdir(snapshots_dir):
            entries = sorted(os.listdir(snapshots_dir))
            if entries:
                return os.path.join(snapshots_dir, entries[-1]), revision or entries[-1]
    except OSError:
        pass
    return None, revision


def describe_embedding_config(provider: EmbeddingProvider) -> dict[str, Any]:
    """Return JSON-serializable metadata without any raw corpus text."""

    description = dict(provider.describe())
    description["dimension"] = provider.dimension
    return json.loads(json.dumps(description, ensure_ascii=False))
