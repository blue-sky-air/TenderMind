"""SiliconFlow remote embedding/reranker providers for P3 API experiments.

These providers implement the same embedding/reranker interfaces as the local
providers, but send text to the configured remote service. Callers must
enforce per-document external-processing policy before invoking them (the
evaluation tool does this fail-closed; see ``remote_policy.py``). API keys are
never logged or included in describe/error output.
"""

from __future__ import annotations

import hashlib
import math
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.core.config import Settings, get_settings
from app.services.retrieval.embedding import (
    DEFAULT_QUERY_INSTRUCTION,
    EmbeddingProvider,
)

DEFAULT_SILICONFLOW_BASE_URL = "https://api.siliconflow.cn/v1"
DEFAULT_REMOTE_EMBEDDING_MODEL = "Qwen/Qwen3-Embedding-4B"
DEFAULT_REMOTE_RERANKER_MODEL = "Qwen/Qwen3-Reranker-4B"


class RemoteProviderConfigurationError(ValueError):
    """Raised before any network call when remote provider config is incomplete."""


class RemoteProviderRequestError(RuntimeError):
    """Sanitized remote provider failure (no raw prompt/passage/key text)."""

    def __init__(self, *, target: str, message: str) -> None:
        self.target = target
        super().__init__(message)


def _normalize_base_url(base_url: str) -> str:
    return base_url.strip().rstrip("/")


def _query_instruction_hash(instruction: str) -> str:
    return hashlib.sha256(instruction.encode("utf-8")).hexdigest()


def _extract_usage(payload: dict[str, Any]) -> tuple[int, int, int]:
    """Extract (input_tokens, output_tokens, billed_units) from SiliconFlow shape."""

    usage = payload.get("usage")
    if isinstance(usage, dict):
        input_tokens = int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
        output_tokens = int(usage.get("completion_tokens") or usage.get("output_tokens") or 0)
        total = int(usage.get("total_tokens") or input_tokens + output_tokens)
        if total and not input_tokens and not output_tokens:
            input_tokens = total
        return input_tokens, output_tokens, total
    meta = payload.get("meta")
    if isinstance(meta, dict):
        tokens = meta.get("tokens") if isinstance(meta.get("tokens"), dict) else {}
        billed = meta.get("billed_units") if isinstance(meta.get("billed_units"), dict) else {}
        input_tokens = int(tokens.get("input_tokens") or billed.get("input_tokens") or 0)
        output_tokens = int(tokens.get("output_tokens") or billed.get("output_tokens") or 0)
        billed_units = int(billed.get("input_tokens") or input_tokens)
        return input_tokens, output_tokens, billed_units or input_tokens + output_tokens
    return 0, 0, 0


def _usage_for_response(payload: dict[str, Any], *, target: str) -> tuple[int, int, int]:
    """Parse usage without letting raw values leak through conversion errors."""

    try:
        return _extract_usage(payload)
    except (TypeError, ValueError, OverflowError):
        raise RemoteProviderRequestError(
            target=target,
            message=f"remote {target} response returned invalid usage metadata",
        ) from None


def _finite_number(value: Any, *, target: str, field_name: str) -> float:
    """Validate a JSON number field and raise only sanitized errors."""

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RemoteProviderRequestError(
            target=target,
            message=f"remote {target} response returned non-numeric {field_name}",
        )
    try:
        number = float(value)
    except (OverflowError, ValueError):
        raise RemoteProviderRequestError(
            target=target,
            message=f"remote {target} response returned non-finite {field_name}",
        ) from None
    if not math.isfinite(number):
        raise RemoteProviderRequestError(
            target=target,
            message=f"remote {target} response returned non-finite {field_name}",
        )
    return number


@dataclass
class _ProviderStats:
    requests: int = 0
    successful_requests: int = 0
    failures: int = 0
    retries: int = 0
    timeouts: int = 0
    rate_limit_errors: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    billed_units: int = 0
    last_latency_ms: float | None = None
    last_trace_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "requests": self.requests,
            "successful_requests": self.successful_requests,
            "failures": self.failures,
            "retries": self.retries,
            "timeouts": self.timeouts,
            "rate_limit_errors": self.rate_limit_errors,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "total_tokens": self.total_tokens,
            "billed_units": self.billed_units,
            "last_latency_ms": round(self.last_latency_ms, 3)
            if self.last_latency_ms is not None
            else None,
            "last_trace_id": self.last_trace_id,
        }


class _RemoteProviderBase:
    target: str = "remote"

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        timeout_seconds: float,
        max_retries: int,
        retry_backoff_seconds: float,
        client: httpx.Client | None = None,
    ) -> None:
        if not api_key or not api_key.strip():
            raise RemoteProviderConfigurationError(
                f"{self.target} API key is not configured; fill SILICONFLOW_API_KEY "
                f"or the provider-specific API key in .env"
            )
        if not base_url or not base_url.strip():
            raise RemoteProviderConfigurationError(f"{self.target} base_url is empty")
        if timeout_seconds <= 0:
            raise RemoteProviderConfigurationError(f"{self.target} timeout_seconds must be > 0")
        if max_retries < 0:
            raise RemoteProviderConfigurationError(f"{self.target} max_retries must be >= 0")
        self._api_key = api_key.strip()
        self.base_url = _normalize_base_url(base_url)
        self.timeout_seconds = float(timeout_seconds)
        self.max_retries = int(max_retries)
        self.retry_backoff_seconds = max(0.0, float(retry_backoff_seconds))
        self._owns_client = client is None
        self._client = client or httpx.Client(
            timeout=self.timeout_seconds,
            follow_redirects=False,
        )
        self._stats = _ProviderStats()
        self._lock = threading.Lock()

    @property
    def endpoint(self) -> str:
        return self.base_url

    def close(self) -> None:
        if self._owns_client and not self._client.is_closed:
            self._client.close()

    def __enter__(self) -> Any:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def _record_stats(
        self,
        *,
        requests: int = 0,
        successful_requests: int = 0,
        failures: int = 0,
        retries: int = 0,
        timeouts: int = 0,
        rate_limit_errors: int = 0,
        input_tokens: int = 0,
        output_tokens: int = 0,
        total_tokens: int = 0,
        billed_units: int = 0,
    ) -> None:
        with self._lock:
            stats = self._stats
            stats.requests += requests
            stats.successful_requests += successful_requests
            stats.failures += failures
            stats.retries += retries
            stats.timeouts += timeouts
            stats.rate_limit_errors += rate_limit_errors
            stats.input_tokens += input_tokens
            stats.output_tokens += output_tokens
            stats.total_tokens += total_tokens
            stats.billed_units += billed_units

    def _set_last_latency_ms(self, latency_ms: float) -> None:
        with self._lock:
            self._stats.last_latency_ms = latency_ms

    def _set_last_trace_id(self, trace_id: str) -> None:
        with self._lock:
            self._stats.last_trace_id = trace_id

    def stats(self) -> dict[str, Any]:
        with self._lock:
            return self._stats.to_dict()

    def _post_json(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        attempts = self.max_retries + 1
        last_error: str | None = None
        for attempt in range(attempts):
            if attempt > 0:
                self._record_stats(retries=1)
                if self.retry_backoff_seconds > 0:
                    time.sleep(self.retry_backoff_seconds * (2 ** (attempt - 1)))
            started = time.perf_counter()
            self._record_stats(requests=1)
            try:
                response = self._client.post(
                    url,
                    json=payload,
                    headers=headers,
                    timeout=self.timeout_seconds,
                )
            except httpx.TimeoutException:
                self._record_stats(timeouts=1, failures=1)
                last_error = "timeout"
                if attempt + 1 < attempts:
                    continue
                break
            except httpx.HTTPError:
                self._record_stats(failures=1)
                last_error = "transport_error"
                if attempt + 1 < attempts:
                    continue
                break
            finally:
                self._set_last_latency_ms((time.perf_counter() - started) * 1000)
            trace_id = response.headers.get("x-siliconcloud-trace-id")
            if trace_id:
                self._set_last_trace_id(trace_id)
            if response.status_code == 429:
                self._record_stats(rate_limit_errors=1, failures=1)
                last_error = "http_429"
                if attempt + 1 < attempts:
                    continue
                break
            if response.status_code >= 500:
                self._record_stats(failures=1)
                last_error = f"http_{response.status_code}"
                if attempt + 1 < attempts:
                    continue
                break
            if response.status_code >= 400:
                self._record_stats(failures=1)
                raise RemoteProviderRequestError(
                    target=self.target,
                    message=(
                        f"{self.target} API failed: HTTP {response.status_code} "
                        f"(see provider status/docs; request text is not logged)"
                    ),
                )
            if not 200 <= response.status_code < 300:
                self._record_stats(failures=1)
                raise RemoteProviderRequestError(
                    target=self.target,
                    message=(
                        f"{self.target} API failed: HTTP {response.status_code} "
                        f"(unexpected non-success status; request text is not logged)"
                    ),
                )
            try:
                data = response.json()
            except ValueError as exc:
                self._record_stats(failures=1)
                raise RemoteProviderRequestError(
                    target=self.target,
                    message=f"{self.target} API returned invalid JSON",
                ) from exc
            if not isinstance(data, dict):
                self._record_stats(failures=1)
                raise RemoteProviderRequestError(
                    target=self.target,
                    message=f"{self.target} API returned non-object JSON",
                )
            self._record_stats(successful_requests=1)
            return data
        raise RemoteProviderRequestError(
            target=self.target,
            message=(
                f"{self.target} API request failed after {attempts} attempt(s) "
                f"({last_error or 'unknown_error'})"
            ),
        )


@dataclass
class SiliconFlowEmbeddingProvider(_RemoteProviderBase):
    """SiliconFlow ``POST /embeddings`` provider implementing EmbeddingProvider."""

    model_id: str = DEFAULT_REMOTE_EMBEDDING_MODEL
    dimensions: int | None = None
    batch_size: int = 16
    query_instruction: str = DEFAULT_QUERY_INSTRUCTION
    api_key: str = field(repr=False, default="")
    base_url: str = DEFAULT_SILICONFLOW_BASE_URL
    timeout_seconds: float = 30.0
    max_retries: int = 2
    retry_backoff_seconds: float = 0.5
    client: httpx.Client | None = field(default=None, repr=False)
    task: str = "embedding"

    _observed_dimension: int = field(default=0, init=False, repr=False)

    def __post_init__(self) -> None:
        _RemoteProviderBase.__init__(
            self,
            api_key=self.api_key,
            base_url=self.base_url,
            timeout_seconds=self.timeout_seconds,
            max_retries=self.max_retries,
            retry_backoff_seconds=self.retry_backoff_seconds,
            client=self.client,
        )
        if not self.model_id or not self.model_id.strip():
            raise RemoteProviderConfigurationError("remote embedding model_id is empty")
        if self.batch_size < 1:
            raise RemoteProviderConfigurationError("remote embedding batch_size must be >= 1")
        if self.dimensions is not None and self.dimensions < 1:
            raise RemoteProviderConfigurationError(
                "remote embedding dimensions must be >= 1 when set"
            )

    @property
    def target(self) -> str:  # type: ignore[override]
        return "embedding"

    @property
    def endpoint(self) -> str:
        return f"{self.base_url}/embeddings"

    @property
    def dimension(self) -> int:
        if self.dimensions:
            return int(self.dimensions)
        with self._lock:
            return int(self._observed_dimension)

    def format_query(self, query: str) -> str:
        instruction = (self.query_instruction or "").strip()
        if instruction:
            return f"Instruct: {instruction}\nQuery: {query}"
        return query

    def _embed_raw(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self.batch_size):
            batch = [str(text) for text in texts[start : start + self.batch_size]]
            payload: dict[str, Any] = {
                "model": self.model_id,
                "input": batch,
                "encoding_format": "float",
            }
            if self.dimensions is not None:
                payload["dimensions"] = int(self.dimensions)
            data = self._post_json("/embeddings", payload)
            raw_items = data.get("data")
            if not isinstance(raw_items, list) or len(raw_items) != len(batch):
                raise RemoteProviderRequestError(
                    target=self.target,
                    message="remote embedding response item count mismatch",
                )
            ordered: list[list[float] | None] = [None] * len(batch)
            batch_dimension = 0
            for item in raw_items:
                if not isinstance(item, dict):
                    raise RemoteProviderRequestError(
                        target=self.target,
                        message="remote embedding response item is not an object",
                    )
                index = item.get("index")
                embedding = item.get("embedding")
                if (
                    isinstance(index, bool)
                    or not isinstance(index, int)
                    or not (0 <= index < len(batch))
                ):
                    raise RemoteProviderRequestError(
                        target=self.target,
                        message="remote embedding response returned invalid index",
                    )
                if ordered[index] is not None:
                    raise RemoteProviderRequestError(
                        target=self.target,
                        message="remote embedding response returned duplicate index",
                    )
                if not isinstance(embedding, list) or not embedding:
                    raise RemoteProviderRequestError(
                        target=self.target,
                        message="remote embedding response returned empty vector",
                    )
                values = [
                    _finite_number(value, target=self.target, field_name="vector value")
                    for value in embedding
                ]
                if batch_dimension == 0:
                    batch_dimension = len(values)
                elif batch_dimension != len(values):
                    raise RemoteProviderRequestError(
                        target=self.target,
                        message="remote embedding dimension changed between responses",
                    )
                norm = math.hypot(*values)
                if norm == 0:
                    raise RemoteProviderRequestError(
                        target=self.target,
                        message="remote embedding response returned zero vector",
                    )
                if not math.isfinite(norm):
                    raise RemoteProviderRequestError(
                        target=self.target,
                        message="remote embedding response returned non-finite vector value",
                    )
                ordered[index] = [value / norm for value in values]
            if any(item is None for item in ordered):
                raise RemoteProviderRequestError(
                    target=self.target,
                    message="remote embedding response missing an index",
                )
            input_tokens, output_tokens, total_tokens = _usage_for_response(
                data, target=self.target
            )
            with self._lock:
                if self._observed_dimension == 0:
                    self._observed_dimension = batch_dimension
                elif self._observed_dimension != batch_dimension:
                    raise RemoteProviderRequestError(
                        target=self.target,
                        message="remote embedding dimension changed between responses",
                    )
            vectors.extend(item for item in ordered if item is not None)
            self._record_stats(
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                total_tokens=total_tokens,
                billed_units=total_tokens,
            )
        return vectors

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return self._embed_raw(texts)

    def embed_query(self, query: str) -> list[float]:
        vectors = self._embed_raw([self.format_query(str(query))])
        if not vectors:
            raise RemoteProviderRequestError(
                target=self.target,
                message="remote embedding returned no query vector",
            )
        return vectors[0]

    def describe(self) -> dict[str, Any]:
        with self._lock:
            observed_dimension = self._observed_dimension
        return {
            "provider": "siliconflow_remote",
            "task": "embedding",
            "model_id": self.model_id,
            "model_revision": None,
            "endpoint": self.endpoint,
            "device": "remote",
            "dtype": None,
            "max_length": None,
            "batch_size": self.batch_size,
            "dimensions": self.dimensions,
            "observed_dimension": observed_dimension or None,
            "timeout_seconds": self.timeout_seconds,
            "max_retries": self.max_retries,
            "local_files_only": False,
            "external_provider_used": True,
            "query_instruction_sha256": _query_instruction_hash(
                (self.query_instruction or "").strip()
            ),
        }


@dataclass
class SiliconFlowReranker(_RemoteProviderBase):
    """SiliconFlow ``POST /rerank`` provider implementing the Reranker interface."""

    model_id: str = DEFAULT_REMOTE_RERANKER_MODEL
    instruction: str | None = None
    max_documents_per_request: int = 64
    api_key: str = field(repr=False, default="")
    base_url: str = DEFAULT_SILICONFLOW_BASE_URL
    timeout_seconds: float = 30.0
    max_retries: int = 2
    retry_backoff_seconds: float = 0.5
    client: httpx.Client | None = field(default=None, repr=False)
    task: str = "reranker"

    def __post_init__(self) -> None:
        _RemoteProviderBase.__init__(
            self,
            api_key=self.api_key,
            base_url=self.base_url,
            timeout_seconds=self.timeout_seconds,
            max_retries=self.max_retries,
            retry_backoff_seconds=self.retry_backoff_seconds,
            client=self.client,
        )
        if not self.model_id or not self.model_id.strip():
            raise RemoteProviderConfigurationError("remote reranker model_id is empty")
        if self.max_documents_per_request < 1:
            raise RemoteProviderConfigurationError(
                "remote reranker max_documents_per_request must be >= 1"
            )

    @property
    def target(self) -> str:  # type: ignore[override]
        return "reranker"

    @property
    def endpoint(self) -> str:
        return f"{self.base_url}/rerank"

    def _score_chunk(self, query: str, passages: Sequence[str]) -> list[float]:
        payload: dict[str, Any] = {
            "model": self.model_id,
            "query": query,
            "documents": [str(passage) for passage in passages],
            "top_n": len(passages),
            "return_documents": False,
        }
        if self.instruction and self.instruction.strip():
            payload["instruction"] = self.instruction.strip()
        data = self._post_json("/rerank", payload)
        results = data.get("results")
        if not isinstance(results, list):
            raise RemoteProviderRequestError(
                target=self.target,
                message="remote rerank response missing results",
            )
        scores: list[float | None] = [None] * len(passages)
        for result in results:
            if not isinstance(result, dict):
                raise RemoteProviderRequestError(
                    target=self.target,
                    message="remote rerank result is not an object",
                )
            index = result.get("index")
            score = result.get("relevance_score")
            if (
                isinstance(index, bool)
                or not isinstance(index, int)
                or not (0 <= index < len(passages))
            ):
                raise RemoteProviderRequestError(
                    target=self.target,
                    message="remote rerank response returned invalid index",
                )
            if scores[index] is not None:
                raise RemoteProviderRequestError(
                    target=self.target,
                    message="remote rerank response returned duplicate index",
                )
            if score is None:
                raise RemoteProviderRequestError(
                    target=self.target,
                    message="remote rerank response missing relevance_score",
                )
            scores[index] = _finite_number(
                score, target=self.target, field_name="relevance_score"
            )
        if any(score is None for score in scores):
            raise RemoteProviderRequestError(
                target=self.target,
                message="remote rerank response did not score every candidate",
            )
        input_tokens, output_tokens, total_tokens = _usage_for_response(
            data, target=self.target
        )
        self._record_stats(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            billed_units=total_tokens,
        )
        return [float(score) for score in scores if score is not None]

    def score_pairs(self, query: str, passages: Sequence[str]) -> list[float]:
        if not passages:
            return []
        scores: list[float] = []
        for start in range(0, len(passages), self.max_documents_per_request):
            chunk = list(passages[start : start + self.max_documents_per_request])
            scores.extend(self._score_chunk(str(query), chunk))
        return scores

    def score_pairs_batch(
        self,
        pairs: Sequence[tuple[str, str]],
        *,
        batch_size: int | None = None,
    ) -> list[float]:
        if not pairs:
            return []
        grouped: dict[str, list[tuple[int, str]]] = {}
        order: list[str] = []
        for index, (query, passage) in enumerate(pairs):
            key = str(query)
            if key not in grouped:
                grouped[key] = []
                order.append(key)
            grouped[key].append((index, str(passage)))
        scores = [0.0] * len(pairs)
        for query in order:
            items = grouped[query]
            passages = [passage for _, passage in items]
            query_scores = self.score_pairs(query, passages)
            for (index, _), score in zip(items, query_scores, strict=True):
                scores[index] = score
        return scores

    def describe(self) -> dict[str, Any]:
        instruction = (self.instruction or "").strip()
        return {
            "provider": "siliconflow_remote",
            "task": "reranker",
            "model_id": self.model_id,
            "model_revision": None,
            "endpoint": self.endpoint,
            "device": "remote",
            "dtype": None,
            "max_length": None,
            "batch_size": self.max_documents_per_request,
            "timeout_seconds": self.timeout_seconds,
            "max_retries": self.max_retries,
            "local_files_only": False,
            "external_provider_used": True,
            "instruction_sha256": _query_instruction_hash(instruction),
        }


def _require_enabled(settings: Settings, *, target: str) -> None:
    if target == "embedding" and not settings.remote_embedding_enabled:
        raise RemoteProviderConfigurationError(
            "remote embedding is disabled; set REMOTE_EMBEDDING_ENABLED=true after "
            "filling the API key and confirming data permission"
        )
    if target == "reranker" and not settings.remote_reranker_enabled:
        raise RemoteProviderConfigurationError(
            "remote reranker is disabled; set REMOTE_RERANKER_ENABLED=true after "
            "filling the API key and confirming data permission"
        )


def create_remote_embedding_provider(
    settings: Settings | None = None,
    *,
    base_url: str | None = None,
    model_id: str | None = None,
    api_key: str | None = None,
    dimensions: int | None = None,
    timeout_seconds: float | None = None,
    max_retries: int | None = None,
    batch_size: int | None = None,
    query_instruction: str | None = None,
    client: httpx.Client | None = None,
    retry_backoff_seconds: float = 0.5,
) -> SiliconFlowEmbeddingProvider:
    effective = settings or get_settings()
    _require_enabled(effective, target="embedding")
    resolved_model = model_id or effective.remote_embedding_model or DEFAULT_REMOTE_EMBEDDING_MODEL
    resolved_dimensions = (
        dimensions if dimensions is not None else effective.remote_embedding_dimensions
    )
    resolved_instruction = (
        query_instruction
        if query_instruction is not None
        else (
            effective.remote_embedding_query_instruction
            if effective.remote_embedding_query_instruction is not None
            else DEFAULT_QUERY_INSTRUCTION
        )
    )
    return SiliconFlowEmbeddingProvider(
        api_key=api_key or effective.remote_embedding_resolved_api_key or "",
        base_url=base_url or effective.remote_embedding_base_url,
        model_id=resolved_model,
        dimensions=resolved_dimensions,
        batch_size=batch_size or effective.remote_embedding_batch_size,
        query_instruction=resolved_instruction,
        timeout_seconds=(
            timeout_seconds
            if timeout_seconds is not None
            else effective.remote_embedding_timeout_seconds
        ),
        max_retries=(
            max_retries if max_retries is not None else effective.remote_embedding_max_retries
        ),
        retry_backoff_seconds=retry_backoff_seconds,
        client=client,
    )


def create_remote_reranker(
    settings: Settings | None = None,
    *,
    base_url: str | None = None,
    model_id: str | None = None,
    api_key: str | None = None,
    instruction: str | None = None,
    timeout_seconds: float | None = None,
    max_retries: int | None = None,
    max_documents_per_request: int | None = None,
    client: httpx.Client | None = None,
    retry_backoff_seconds: float = 0.5,
) -> SiliconFlowReranker:
    effective = settings or get_settings()
    _require_enabled(effective, target="reranker")
    resolved_model = model_id or effective.remote_reranker_model or DEFAULT_REMOTE_RERANKER_MODEL
    resolved_instruction = (
        instruction if instruction is not None else effective.remote_reranker_instruction
    )
    return SiliconFlowReranker(
        api_key=api_key or effective.remote_reranker_resolved_api_key or "",
        base_url=base_url or effective.remote_reranker_base_url,
        model_id=resolved_model,
        instruction=resolved_instruction,
        max_documents_per_request=(
            max_documents_per_request
            if max_documents_per_request is not None
            else effective.remote_reranker_max_documents_per_request
        ),
        timeout_seconds=(
            timeout_seconds
            if timeout_seconds is not None
            else effective.remote_reranker_timeout_seconds
        ),
        max_retries=(
            max_retries if max_retries is not None else effective.remote_reranker_max_retries
        ),
        retry_backoff_seconds=retry_backoff_seconds,
        client=client,
    )


__all__ = [
    "DEFAULT_REMOTE_EMBEDDING_MODEL",
    "DEFAULT_REMOTE_RERANKER_MODEL",
    "DEFAULT_SILICONFLOW_BASE_URL",
    "EmbeddingProvider",
    "RemoteProviderConfigurationError",
    "RemoteProviderRequestError",
    "SiliconFlowEmbeddingProvider",
    "SiliconFlowReranker",
    "create_remote_embedding_provider",
    "create_remote_reranker",
]
