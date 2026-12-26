#!/usr/bin/env python3
"""Local ML inference worker for the P3 prototype.

Runs in a Python environment that has the optional ML dependencies
(``torch``/``transformers``/``huggingface_hub``) and communicates with the
retrieval/evaluation process over a JSON-lines stdin/stdout protocol. It never
sends requirement/material text to a remote service: only local model files are
loaded (``local_files_only=True`` by default).

Only import-light backend modules from ``app.services.retrieval.embedding`` and
``app.services.retrieval.reranker`` are used, so this script stays compatible
with Python 3.11 ML environments while the main backend requires 3.12.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import math
import sys
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[4]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))


def _percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


class Worker:
    def __init__(self) -> None:
        self.embedder: Any = None
        self.reranker: Any = None
        self.torch: Any = None

    def _sync(self) -> None:
        if self.torch is not None and self.torch.cuda.is_available():
            self.torch.cuda.synchronize()

    def _library_versions(self) -> dict[str, Any]:
        result: dict[str, Any] = {}
        try:
            import torch
            import transformers

            result["library"] = {
                "torch": torch.__version__,
                "transformers": transformers.__version__,
                "cuda_available": bool(torch.cuda.is_available()),
                "cuda_version": torch.version.cuda,
                "gpu_name": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
                "device_count": torch.cuda.device_count() if torch.cuda.is_available() else 0,
            }
        except Exception:
            pass
        return result

    def _embed_provider_kwargs(self, request: dict[str, Any]) -> dict[str, Any]:
        return {
            "model_id": request.get("model_id", "Qwen/Qwen3-Embedding-0.6B"),
            "device": request.get("device", "auto"),
            "dtype": request.get("dtype", "auto"),
            "max_length": int(request.get("max_length", 512)),
            "batch_size": int(request.get("batch_size", 16)),
            "query_instruction": request.get(
                "query_instruction", "为以下招投标要求检索相关的企业材料证据"
            ),
            "local_files_only": bool(request.get("local_files_only", True)),
            "revision": request.get("revision"),
        }

    def handle(self, request: dict[str, Any]) -> dict[str, Any]:
        command = request.get("cmd")
        if command == "ping":
            return {"ok": True}
        if command == "load_embedding":
            import torch

            from app.services.retrieval.embedding import LocalQwenEmbeddingProvider

            self.torch = torch
            kwargs = self._embed_provider_kwargs(request)
            started = time.perf_counter()
            self.embedder = LocalQwenEmbeddingProvider(**kwargs)
            description = self.embedder.load()
            self._sync()
            description.update(self._library_versions())
            return {
                "ok": True,
                "description": description,
                "dimension": self.embedder.dimension,
                "load_wall_ms": round((time.perf_counter() - started) * 1000, 3),
                "stats": self.embedder.stats(),
            }
        if command == "embed":
            if self.embedder is None:
                raise RuntimeError("embedding model not loaded; call load_embedding first")
            texts = [str(text) for text in request.get("texts", [])]
            is_query = bool(request.get("is_query", False))
            batch_size = request.get("batch_size")
            if is_query:
                texts = [self.embedder.format_query(text) for text in texts]
            self._sync()
            started = time.perf_counter()
            vectors = self.embedder._encode(
                texts,
                batch_size=int(batch_size) if batch_size else None,
            )
            self._sync()
            elapsed_ms = (time.perf_counter() - started) * 1000
            result: dict[str, Any] = {
                "ok": True,
                "rows": len(vectors),
                "dimension": self.embedder.dimension,
                "latency_ms": round(elapsed_ms, 3),
                "stats": self.embedder.stats(),
            }
            save_path = request.get("save_path")
            if save_path:
                import numpy as np

                destination = Path(save_path)
                destination.parent.mkdir(parents=True, exist_ok=True)
                np.save(destination, np.asarray(vectors, dtype=np.float32))
                result["save_path"] = str(destination)
            else:
                result["embeddings"] = vectors
            return result
        if command == "benchmark_embed":
            if self.embedder is None:
                raise RuntimeError("embedding model not loaded; call load_embedding first")
            texts = [str(text) for text in request.get("texts", [])]
            is_query = bool(request.get("is_query", False))
            repeats = max(1, int(request.get("repeats", 1)))
            workload = texts * repeats
            latencies: list[float] = []
            total_tokens = 0
            for text in workload:
                formatted = self.embedder.format_query(text) if is_query else text
                self._sync()
                started = time.perf_counter()
                self.embedder._encode([formatted], batch_size=1)
                self._sync()
                latencies.append((time.perf_counter() - started) * 1000)
                total_tokens += int(self.embedder.stats()["last_call"]["total_tokens"])
            total_ms = sum(latencies)
            return {
                "ok": True,
                "samples": len(latencies),
                "latency_ms_p50": round(_percentile(latencies, 0.5) or 0.0, 3),
                "latency_ms_p95": round(_percentile(latencies, 0.95) or 0.0, 3),
                "latency_ms_mean": round(total_ms / len(latencies), 3) if latencies else 0.0,
                "latency_ms_min": round(min(latencies), 3) if latencies else 0.0,
                "latency_ms_max": round(max(latencies), 3) if latencies else 0.0,
                "total_ms": round(total_ms, 3),
                "total_tokens": total_tokens,
                "tokens_per_second": round(total_tokens / (total_ms / 1000), 1)
                if total_ms > 0
                else None,
                "stats": self.embedder.stats(),
            }
        if command == "tokenize_stats":
            if self.embedder is None:
                raise RuntimeError("embedding model not loaded; call load_embedding first")
            self.embedder.load()
            texts = [str(text) for text in request.get("texts", [])]
            tokenizer = self.embedder._tokenizer
            lengths = [
                len(
                    tokenizer(text, truncation=True, max_length=self.embedder.max_length)[
                        "input_ids"
                    ]
                )
                for text in texts
            ]
            return {
                "ok": True,
                "count": len(lengths),
                "token_count_total": sum(lengths),
                "token_count_p50": round(_percentile(lengths, 0.5) or 0, 3),
                "token_count_p95": round(_percentile(lengths, 0.95) or 0, 3),
                "token_count_max": max(lengths) if lengths else 0,
                "char_count_total": sum(len(text) for text in texts),
            }
        if command == "load_reranker":
            import torch

            from app.services.retrieval.qwen_reranker import LocalQwen3Reranker
            from app.services.retrieval.reranker import LocalCrossEncoderReranker

            self.torch = torch
            model_id = str(request.get("model_id", "Qwen/Qwen3-Reranker-0.6B"))
            kwargs: dict[str, Any] = {
                "model_id": model_id,
                "device": request.get("device", "auto"),
                "dtype": request.get("dtype", "auto"),
                "max_length": int(request.get("max_length", 1024)),
                "batch_size": int(request.get("batch_size", 8)),
                "local_files_only": bool(request.get("local_files_only", True)),
                "revision": request.get("revision"),
            }
            started = time.perf_counter()
            if "Qwen3-Reranker" in model_id:
                kwargs["instruction"] = str(
                    request.get("instruction")
                    or "Given a tender requirement, retrieve passages from enterprise "
                    "materials that contain relevant evidence for assessing compliance, "
                    "whether supporting or contradicting, especially facts about "
                    "entities, certificates and validity, project experience, dates, "
                    "amounts, personnel and technical parameters."
                )
                self.reranker = LocalQwen3Reranker(**kwargs)
            else:
                kwargs["max_length"] = int(request.get("max_length", 512))
                kwargs["batch_size"] = int(request.get("batch_size", 16))
                self.reranker = LocalCrossEncoderReranker(**kwargs)
            description = self.reranker.load()
            self._sync()
            description.update(self._library_versions())
            return {
                "ok": True,
                "description": description,
                "load_wall_ms": round((time.perf_counter() - started) * 1000, 3),
                "stats": self.reranker.stats(),
            }
        if command == "rerank":
            if self.reranker is None:
                raise RuntimeError("reranker not loaded; call load_reranker first")
            pairs_raw = request.get("pairs")
            if pairs_raw is None:
                query = str(request.get("query", ""))
                passages = [str(passage) for passage in request.get("passages", [])]
                pairs = [(query, passage) for passage in passages]
            else:
                pairs = [(str(pair[0]), str(pair[1])) for pair in pairs_raw]
            batch_size = request.get("batch_size")
            self._sync()
            started = time.perf_counter()
            scores = self.reranker.score_pairs_batch(
                pairs,
                batch_size=int(batch_size) if batch_size else None,
            )
            self._sync()
            elapsed_ms = (time.perf_counter() - started) * 1000
            return {
                "ok": True,
                "scores": scores,
                "num_pairs": len(scores),
                "latency_ms": round(elapsed_ms, 3),
                "stats": self.reranker.stats(),
            }
        if command == "rerank_latency":
            if self.reranker is None:
                raise RuntimeError("reranker not loaded; call load_reranker first")
            pairs = [(str(pair[0]), str(pair[1])) for pair in request.get("pairs", [])]
            repeats = max(1, int(request.get("repeats", 1)))
            workload = pairs * repeats
            latencies: list[float] = []
            for query, passage in workload:
                self._sync()
                started = time.perf_counter()
                self.reranker.score_pairs_batch([(query, passage)], batch_size=1)
                self._sync()
                latencies.append((time.perf_counter() - started) * 1000)
            total_ms = sum(latencies)
            return {
                "ok": True,
                "samples": len(latencies),
                "latency_ms_p50": round(_percentile(latencies, 0.5) or 0.0, 3),
                "latency_ms_p95": round(_percentile(latencies, 0.95) or 0.0, 3),
                "latency_ms_mean": round(total_ms / len(latencies), 3) if latencies else 0.0,
                "total_ms": round(total_ms, 3),
                "stats": self.reranker.stats(),
            }
        if command == "stats":
            result: dict[str, Any] = {"ok": True}
            if self.embedder is not None:
                result["embedding"] = {
                    "description": self.embedder.describe(),
                    "stats": self.embedder.stats(),
                }
            if self.reranker is not None:
                result["reranker"] = {
                    "description": self.reranker.describe(),
                    "stats": self.reranker.stats(),
                }
            return result
        if command == "shutdown":
            return {"ok": True, "shutdown": True}
        raise ValueError(f"unknown worker command: {command!r}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="read one request and exit")
    args = parser.parse_args(argv)
    worker = Worker()
    stdout = sys.stdout
    for line in sys.stdin:
        if not line.strip():
            continue
        request_id = None
        try:
            request = json.loads(line)
            request_id = request.get("id")
            with contextlib.redirect_stdout(sys.stderr):
                response = worker.handle(request)
        except Exception as exc:  # noqa: BLE001 - report all worker errors as JSON
            response = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        if request_id is not None:
            response["id"] = request_id
        stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
        stdout.flush()
        if response.get("shutdown") or args.once:
            break
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
