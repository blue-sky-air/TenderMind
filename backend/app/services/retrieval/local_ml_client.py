"""Client + provider adapters for the production local ML worker subprocess."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parents[3]
REPO_ROOT = BACKEND_ROOT.parent
WORKER_PATH = Path(__file__).resolve().with_name("local_ml_worker.py")


class P3MLError(RuntimeError):
    """Raised when the local ML worker fails a request."""


class LocalMLClient:
    def __init__(self, ml_python: str | None = None) -> None:
        self.ml_python = ml_python or os.environ.get("P3_ML_PYTHON") or sys.executable
        env = os.environ.copy()
        existing_pythonpath = env.get("PYTHONPATH", "")
        paths = [str(BACKEND_ROOT)]
        if existing_pythonpath:
            paths.append(existing_pythonpath)
        env["PYTHONPATH"] = os.pathsep.join(paths)
        env.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
        env.setdefault("TRANSFORMERS_VERBOSITY", "error")
        env.setdefault("TOKENIZERS_PARALLELISM", "false")
        env.setdefault("PYTHONUNBUFFERED", "1")
        self._process = subprocess.Popen(
            [self.ml_python, str(WORKER_PATH)],
            cwd=str(REPO_ROOT),
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=None,
            text=True,
            bufsize=1,
        )
        self._request_id = 0
        self._lock = threading.Lock()

    def request(self, command: str, **payload: Any) -> dict[str, Any]:
        with self._lock:
            return self._request_locked(command, **payload)

    def _request_locked(self, command: str, **payload: Any) -> dict[str, Any]:
        if self._process.poll() is not None:
            raise P3MLError(
                f"ML worker exited early with code {self._process.returncode}; "
                "check that --ml-python has torch/transformers installed"
            )
        self._request_id += 1
        request_id = self._request_id
        message = {"id": request_id, "cmd": command, **payload}
        assert self._process.stdin is not None and self._process.stdout is not None
        self._process.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
        self._process.stdin.flush()
        response_line = self._process.stdout.readline()
        if not response_line:
            stderr_hint = ""
            raise P3MLError(f"ML worker closed stdout while handling {command!r}{stderr_hint}")
        response = json.loads(response_line)
        if response.get("id") != request_id:
            raise P3MLError("ML worker response id mismatch")
        if not response.get("ok"):
            raise P3MLError(str(response.get("error", "unknown ML worker error")))
        return response

    def load_embedding(self, **kwargs: Any) -> dict[str, Any]:
        return self.request("load_embedding", **kwargs)

    def embed(
        self,
        texts: Sequence[str],
        *,
        is_query: bool = False,
        batch_size: int | None = None,
        save_path: str | Path | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "texts": [str(text) for text in texts],
            "is_query": is_query,
        }
        if batch_size is not None:
            payload["batch_size"] = int(batch_size)
        if save_path is not None:
            payload["save_path"] = str(save_path)
        return self.request("embed", **payload)

    def benchmark_embed(
        self,
        texts: Sequence[str],
        *,
        is_query: bool = False,
        repeats: int = 1,
    ) -> dict[str, Any]:
        return self.request(
            "benchmark_embed",
            texts=[str(text) for text in texts],
            is_query=is_query,
            repeats=int(repeats),
        )

    def tokenize_stats(self, texts: Sequence[str]) -> dict[str, Any]:
        return self.request("tokenize_stats", texts=[str(text) for text in texts])

    def load_reranker(self, **kwargs: Any) -> dict[str, Any]:
        return self.request("load_reranker", **kwargs)

    def rerank(
        self,
        pairs: Sequence[tuple[str, str]],
        *,
        batch_size: int | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "pairs": [[str(query), str(passage)] for query, passage in pairs]
        }
        if batch_size is not None:
            payload["batch_size"] = int(batch_size)
        return self.request("rerank", **payload)

    def rerank_latency(
        self,
        pairs: Sequence[tuple[str, str]],
        *,
        repeats: int = 1,
    ) -> dict[str, Any]:
        return self.request(
            "rerank_latency",
            pairs=[[str(query), str(passage)] for query, passage in pairs],
            repeats=int(repeats),
        )

    def stats(self) -> dict[str, Any]:
        return self.request("stats")

    def close(self) -> None:
        if self._process.poll() is None:
            try:
                self.request("shutdown")
            except Exception:
                pass
            try:
                self._process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._process.terminate()
                try:
                    self._process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self._process.kill()
        if self._process.stdin is not None:
            self._process.stdin.close()
        if self._process.stdout is not None:
            self._process.stdout.close()

    def __enter__(self) -> LocalMLClient:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()


# Compatibility alias for code migrated from the evaluation tools.
P3MLClient = LocalMLClient


class WorkerEmbeddingProvider:
    """EmbeddingProvider backed by the local subprocess worker."""

    def __init__(self, client: P3MLClient, description: dict[str, Any], dimension: int) -> None:
        self.client = client
        self._description = dict(description)
        self._dimension = int(dimension)

    @classmethod
    def load(
        cls,
        client: P3MLClient,
        *,
        model_id: str = "Qwen/Qwen3-Embedding-0.6B",
        device: str = "auto",
        dtype: str = "auto",
        max_length: int = 512,
        batch_size: int = 16,
        query_instruction: str | None = None,
        local_files_only: bool = True,
        revision: str | None = None,
    ) -> WorkerEmbeddingProvider:
        payload: dict[str, Any] = {
            "model_id": model_id,
            "device": device,
            "dtype": dtype,
            "max_length": max_length,
            "batch_size": batch_size,
            "local_files_only": local_files_only,
        }
        if revision is not None:
            payload["revision"] = revision
        if query_instruction is not None:
            payload["query_instruction"] = query_instruction
        response = client.load_embedding(**payload)
        description = dict(response["description"])
        description["load_wall_ms"] = response.get("load_wall_ms")
        description["initial_stats"] = response.get("stats")
        return cls(client, description, int(response["dimension"]))

    @property
    def dimension(self) -> int:
        return self._dimension

    def describe(self) -> dict[str, Any]:
        return dict(self._description)

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        response = self.client.embed(texts, is_query=False)
        return response["embeddings"]

    def embed_query(self, query: str) -> list[float]:
        response = self.client.embed([query], is_query=True)
        vectors = response["embeddings"]
        if not vectors:
            raise P3MLError("embedding worker returned no query vector")
        return vectors[0]


class WorkerReranker:
    """Reranker backed by the local subprocess worker."""

    def __init__(self, client: P3MLClient, description: dict[str, Any]) -> None:
        self.client = client
        self._description = dict(description)

    @classmethod
    def load(
        cls,
        client: LocalMLClient,
        *,
        model_id: str = "Qwen/Qwen3-Reranker-0.6B",
        device: str = "auto",
        dtype: str = "auto",
        max_length: int = 1024,
        batch_size: int = 8,
        local_files_only: bool = True,
        instruction: str | None = None,
        revision: str | None = None,
    ) -> WorkerReranker:
        payload: dict[str, Any] = {
            "model_id": model_id,
            "device": device,
            "dtype": dtype,
            "max_length": max_length,
            "batch_size": batch_size,
            "local_files_only": local_files_only,
        }
        if instruction is not None:
            payload["instruction"] = instruction
        if revision is not None:
            payload["revision"] = revision
        response = client.load_reranker(**payload)
        description = dict(response["description"])
        description["load_wall_ms"] = response.get("load_wall_ms")
        description["initial_stats"] = response.get("stats")
        return cls(client, description)

    def describe(self) -> dict[str, Any]:
        return dict(self._description)

    def score_pairs(self, query: str, passages: Sequence[str]) -> list[float]:
        if not passages:
            return []
        pairs = [(query, passage) for passage in passages]
        response = self.client.rerank(pairs)
        return [float(score) for score in response["scores"]]
