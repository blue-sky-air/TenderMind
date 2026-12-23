from __future__ import annotations

import json
import math
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import httpx
import pytest

from app.core.config import Settings
from app.core.policy import ExternalProcessingDenied
from app.services.analysis.retrieval import PRODUCTION_RETRIEVAL_CONFIG
from app.services.retrieval import remote_providers
from app.services.retrieval.remote_policy import ensure_remote_processing_gate
from app.services.retrieval.remote_providers import (
    RemoteProviderConfigurationError,
    RemoteProviderRequestError,
    SiliconFlowEmbeddingProvider,
    SiliconFlowReranker,
    create_remote_embedding_provider,
    create_remote_reranker,
)

SECRET_KEY = "sk-unit-secret-2f9a"
QUERY_MARKER = "query-marker-8c1d"
PASSAGE_MARKER = "passage-marker-4e7b"
RAW_MARKER = "raw-body-marker-6a3f"
MOCK_BASE_URL = "https://mock.siliconflow.invalid/v1"


def _client(handler: Any) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def _success_response(kind: str, request: httpx.Request) -> httpx.Response:
    payload = json.loads(request.content)
    if kind == "embedding":
        count = len(payload["input"])
        tokens = 3 * count
        return httpx.Response(
            200,
            json={
                "data": [{"index": i, "embedding": [1.0, 0.0]} for i in range(count)],
                "usage": {"prompt_tokens": tokens, "total_tokens": tokens},
            },
        )
    count = len(payload["documents"])
    tokens = 3 * count
    return httpx.Response(
        200,
        json={
            "results": [
                {"index": i, "relevance_score": float(count - i)} for i in range(count)
            ],
            "meta": {
                "tokens": {"input_tokens": tokens, "output_tokens": 0},
                "billed_units": {"input_tokens": tokens},
            },
        },
    )


def _make_provider(
    kind: str,
    handler: Any,
    *,
    max_retries: int = 0,
    retry_backoff_seconds: float = 0.0,
    batch_size: int = 16,
    max_documents_per_request: int = 64,
) -> SiliconFlowEmbeddingProvider | SiliconFlowReranker:
    common: dict[str, Any] = {
        "api_key": SECRET_KEY,
        "base_url": MOCK_BASE_URL,
        "client": _client(handler),
        "max_retries": max_retries,
        "retry_backoff_seconds": retry_backoff_seconds,
    }
    if kind == "embedding":
        return SiliconFlowEmbeddingProvider(batch_size=batch_size, **common)
    return SiliconFlowReranker(
        max_documents_per_request=max_documents_per_request, **common
    )


def _invoke_provider(
    kind: str,
    provider: SiliconFlowEmbeddingProvider | SiliconFlowReranker,
    *,
    text: str | None = None,
    passages: list[str] | None = None,
) -> Any:
    marker = text or f"{QUERY_MARKER}-{PASSAGE_MARKER}"
    if kind == "embedding":
        assert isinstance(provider, SiliconFlowEmbeddingProvider)
        return provider.embed_documents([marker])
    assert isinstance(provider, SiliconFlowReranker)
    return provider.score_pairs(
        QUERY_MARKER,
        passages if passages is not None else [f"{PASSAGE_MARKER}-{marker}"],
    )


def _assert_error_sanitized(exc: BaseException, *extra: str) -> None:
    rendered = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    for marker in (SECRET_KEY, QUERY_MARKER, PASSAGE_MARKER, RAW_MARKER, *extra):
        assert marker not in str(exc)
        assert marker not in repr(exc)
        assert marker not in rendered


def test_remote_embedding_batches_reorders_normalizes_and_records_usage() -> None:
    calls: list[dict[str, Any]] = []
    headers: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = __import__("json").loads(request.content)
        calls.append(payload)
        headers.append(dict(request.headers))
        if len(payload["input"]) == 2:
            # Return out of order to ensure index-based mapping.
            data = [
                {"index": 1, "embedding": [0.0, 2.0]},
                {"index": 0, "embedding": [3.0, 4.0]},
            ]
        else:
            data = [{"index": 0, "embedding": [0.0, 2.0]}]
        return httpx.Response(
            200,
            headers={"x-siliconcloud-trace-id": f"trace-{len(calls)}"},
            json={
                "object": "list",
                "model": "Qwen/Qwen3-Embedding-4B",
                "data": data,
                "usage": {"prompt_tokens": 7, "total_tokens": 7},
            },
        )

    client = _client(handler)
    provider = SiliconFlowEmbeddingProvider(
        api_key="secret-key-value",
        client=client,
        model_id="Qwen/Qwen3-Embedding-4B",
        dimensions=2,
        batch_size=2,
        query_instruction="test instruction",
    )
    vectors = provider.embed_documents(["first", "second", "third"])
    assert len(vectors) == 3
    assert vectors[0] == pytest.approx([0.6, 0.8])
    assert vectors[1] == pytest.approx([0.0, 1.0])
    # First call has 2 texts, second call has 1 text.
    assert len(calls) == 2
    assert calls[0]["model"] == "Qwen/Qwen3-Embedding-4B"
    assert calls[0]["dimensions"] == 2
    assert calls[0]["input"] == ["first", "second"]
    assert calls[1]["input"] == ["third"]
    assert headers[0]["authorization"] == "Bearer secret-key-value"
    assert headers[0]["content-type"] == "application/json"

    query_vector = provider.embed_query("find license")
    assert calls[2]["input"] == ["Instruct: test instruction\nQuery: find license"]
    assert math.isclose(sum(value * value for value in query_vector), 1.0, rel_tol=1e-6)
    assert provider.dimension == 2
    stats = provider.stats()
    assert stats["requests"] == 3
    assert stats["successful_requests"] == 3
    assert stats["input_tokens"] == 21
    assert stats["last_trace_id"] == "trace-3"
    description = provider.describe()
    assert description["external_provider_used"] is True
    assert "secret-key-value" not in repr(description)
    assert "secret-key-value" not in repr(provider)


def test_remote_embedding_retries_429_and_timeouts() -> None:
    attempts = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        if attempts["count"] == 1:
            return httpx.Response(429, json={"message": "rate limited"})
        return httpx.Response(
            200,
            json={
                "data": [{"index": 0, "embedding": [1.0]}],
                "usage": {"prompt_tokens": 2, "total_tokens": 2},
            },
        )

    provider = SiliconFlowEmbeddingProvider(
        api_key="k",
        client=_client(handler),
        max_retries=1,
        retry_backoff_seconds=0.0,
    )
    assert provider.embed_documents(["x"]) == [[1.0]]
    stats = provider.stats()
    assert stats["requests"] == 2
    assert stats["retries"] == 1
    assert stats["rate_limit_errors"] == 1
    assert stats["successful_requests"] == 1

    timeout_attempts = {"count": 0}

    def timeout_handler(request: httpx.Request) -> httpx.Response:
        timeout_attempts["count"] += 1
        raise httpx.ReadTimeout("timed out", request=request)

    timeout_provider = SiliconFlowEmbeddingProvider(
        api_key="k",
        client=_client(timeout_handler),
        max_retries=1,
        retry_backoff_seconds=0.0,
    )
    with pytest.raises(RemoteProviderRequestError, match="timeout"):
        timeout_provider.embed_documents(["x"])
    assert timeout_attempts["count"] == 2
    assert timeout_provider.stats()["timeouts"] == 2


def test_remote_reranker_maps_scores_by_index_and_supports_instruction() -> None:
    payloads: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = __import__("json").loads(request.content)
        payloads.append(payload)
        # Response is sorted by score and omits citations/raw text.
        return httpx.Response(
            200,
            json={
                "id": "resp-1",
                "results": [
                    {"index": 1, "relevance_score": 0.2},
                    {"index": 0, "relevance_score": 0.9},
                ],
                "meta": {
                    "tokens": {"input_tokens": 17, "output_tokens": 0},
                    "billed_units": {"input_tokens": 17},
                },
            },
        )

    provider = SiliconFlowReranker(
        api_key="secret-key",
        client=_client(handler),
        model_id="Qwen/Qwen3-Reranker-4B",
        instruction="Prefer license evidence",
        max_documents_per_request=2,
    )
    scores = provider.score_pairs("营业执照", ["doc-a", "doc-b"])
    assert scores == [0.9, 0.2]
    payload = payloads[0]
    assert payload["model"] == "Qwen/Qwen3-Reranker-4B"
    assert payload["query"] == "营业执照"
    assert payload["documents"] == ["doc-a", "doc-b"]
    assert payload["top_n"] == 2
    assert payload["return_documents"] is False
    assert payload["instruction"] == "Prefer license evidence"
    stats = provider.stats()
    assert stats["requests"] == 1
    assert stats["input_tokens"] == 17
    assert stats["total_tokens"] == 17
    assert "secret-key" not in repr(provider.describe())
    assert "secret-key" not in repr(provider)


def test_remote_reranker_chunks_large_pools_and_handles_errors_safely() -> None:
    calls: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = __import__("json").loads(request.content)
        calls.append(payload)
        if payload["query"] == "bad":
            return httpx.Response(401, json={"message": "Invalid token: secret-key"})
        docs = payload["documents"]
        return httpx.Response(
            200,
            json={
                "results": [
                    {"index": index, "relevance_score": float(index + 1)}
                    for index in range(len(docs))
                ],
                "meta": {"tokens": {"input_tokens": len(docs)}},
            },
        )

    provider = SiliconFlowReranker(
        api_key="secret-key",
        client=_client(handler),
        max_documents_per_request=2,
        max_retries=0,
        retry_backoff_seconds=0.0,
    )
    scores = provider.score_pairs("q", ["a", "b", "c", "d", "e"])
    assert scores == [1.0, 2.0, 1.0, 2.0, 1.0]
    assert [len(call["documents"]) for call in calls] == [2, 2, 1]

    with pytest.raises(RemoteProviderRequestError) as exc_info:
        provider.score_pairs("bad", ["x"])
    message = str(exc_info.value)
    assert "HTTP 401" in message
    assert "secret-key" not in message
    assert "Invalid token" not in message

    # Batch interface preserves input order across queries.
    calls.clear()
    batch_scores = provider.score_pairs_batch([("q1", "a"), ("q2", "b"), ("q1", "c")])
    assert batch_scores == [1.0, 1.0, 2.0]
    assert len(batch_scores) == 3
    assert len(calls) == 2
    assert calls[0]["query"] == "q1"
    assert calls[0]["documents"] == ["a", "c"]
    assert calls[1]["query"] == "q2"
    assert calls[1]["documents"] == ["b"]


def test_remote_config_factory_respects_enabled_and_key_without_leaking() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "data": [{"index": 0, "embedding": [1.0, 0.0]}],
                "usage": {"prompt_tokens": 1, "total_tokens": 1},
            },
        )

    disabled = Settings(_env_file=None)
    with pytest.raises(RemoteProviderConfigurationError, match="disabled"):
        create_remote_embedding_provider(disabled, client=_client(handler))
    with pytest.raises(RemoteProviderConfigurationError, match="disabled"):
        create_remote_reranker(disabled, client=_client(handler))

    enabled = Settings(
        _env_file=None,
        remote_embedding_enabled=True,
        siliconflow_api_key="test-siliconflow-key",
        remote_embedding_model="Qwen/Qwen3-Embedding-4B",
        remote_embedding_dimensions=1024,
    )
    assert enabled.remote_embedding_configured is True
    assert "test-siliconflow-key" not in repr(enabled)
    provider = create_remote_embedding_provider(enabled, client=_client(handler))
    description = provider.describe()
    assert description["model_id"] == "Qwen/Qwen3-Embedding-4B"
    assert description["dimensions"] == 1024
    assert description["external_provider_used"] is True
    assert "test-siliconflow-key" not in repr(description)
    assert provider.embed_documents(["hello"]) == [[1.0, 0.0]]

    missing_key = Settings(
        _env_file=None,
        remote_reranker_enabled=True,
        remote_reranker_api_key="",
        siliconflow_api_key="",
    )
    with pytest.raises(RemoteProviderConfigurationError, match="API key"):
        create_remote_reranker(missing_key, client=_client(handler))


def test_remote_policy_gate_fails_closed_unless_explicitly_confirmed() -> None:
    docs = [
        {"document_id": "d1", "external_provider_allowed": False},
        {"document_id": "d2", "external_provider_allowed": True},
    ]
    with pytest.raises(ExternalProcessingDenied) as exc_info:
        ensure_remote_processing_gate(
            docs,
            {"d1", "d2"},
            targets=["embedding"],
            confirmed_by_cli=False,
        )
    assert "embedding" in str(exc_info.value)
    decision = ensure_remote_processing_gate(
        docs,
        {"d1", "d2"},
        targets=["embedding", "reranker"],
        confirmed_by_cli=True,
    )
    payload = decision.to_dict()
    assert payload["confirmed_by_cli"] is True
    assert payload["allowed_document_ids"] == ["d2"]
    assert payload["overridden_document_ids"] == ["d1"]
    assert payload["targets"] == ["embedding", "reranker"]


def test_remote_provider_defaults_stay_disabled_and_factories_send_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in ("REMOTE_EMBEDDING_ENABLED", "REMOTE_RERANKER_ENABLED"):
        monkeypatch.delenv(name, raising=False)
    assert Settings.model_fields["remote_embedding_enabled"].default is False
    assert Settings.model_fields["remote_reranker_enabled"].default is False

    settings = Settings(_env_file=None, siliconflow_api_key=SECRET_KEY)
    assert settings.remote_embedding_enabled is False
    assert settings.remote_reranker_enabled is False
    assert settings.remote_embedding_configured is False
    assert settings.remote_reranker_configured is False

    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        return httpx.Response(200, json={})

    client = _client(handler)
    with pytest.raises(RemoteProviderConfigurationError, match="disabled"):
        create_remote_embedding_provider(settings, client=client)
    with pytest.raises(RemoteProviderConfigurationError, match="disabled"):
        create_remote_reranker(settings, client=client)
    assert calls["count"] == 0
    assert PRODUCTION_RETRIEVAL_CONFIG.version == "scheme_a_v1"


@pytest.mark.parametrize("kind", ["embedding", "reranker"])
@pytest.mark.parametrize("status", [500, 502, 503, 504])
def test_remote_providers_retry_5xx_then_succeed(kind: str, status: int) -> None:
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(
                status,
                json={
                    "error": SECRET_KEY,
                    "query": QUERY_MARKER,
                    "passage": PASSAGE_MARKER,
                },
            )
        return _success_response(kind, request)

    provider = _make_provider(kind, handler, max_retries=1)
    result = _invoke_provider(kind, provider)
    assert calls["count"] == 2
    if kind == "embedding":
        assert result == [[1.0, 0.0]]
    else:
        assert result == [1.0]
    stats = provider.stats()
    assert stats["requests"] == 2
    assert stats["successful_requests"] == 1
    assert stats["failures"] == 1
    assert stats["retries"] == 1
    assert stats["timeouts"] == 0
    assert stats["rate_limit_errors"] == 0
    assert stats["input_tokens"] == 3
    assert stats["output_tokens"] == 0
    assert stats["total_tokens"] == 3
    assert stats["billed_units"] == 3


@pytest.mark.parametrize("kind", ["embedding", "reranker"])
def test_remote_providers_5xx_exhaustion_counts_attempts_and_redacts(
    kind: str, caplog: pytest.LogCaptureFixture
) -> None:
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        return httpx.Response(
            503,
            headers={"x-siliconcloud-trace-id": "trace-503-fail"},
            json={
                "error": SECRET_KEY,
                "query": QUERY_MARKER,
                "passage": PASSAGE_MARKER,
                "raw": RAW_MARKER,
            },
        )

    provider = _make_provider(kind, handler, max_retries=2)
    with pytest.raises(RemoteProviderRequestError) as exc_info:
        _invoke_provider(kind, provider)
    assert calls["count"] == 3
    message = str(exc_info.value)
    assert "after 3 attempt(s)" in message
    assert "http_503" in message
    _assert_error_sanitized(exc_info.value)
    assert SECRET_KEY not in caplog.text
    assert QUERY_MARKER not in caplog.text
    assert PASSAGE_MARKER not in caplog.text
    stats = provider.stats()
    assert stats["requests"] == 3
    assert stats["successful_requests"] == 0
    assert stats["failures"] == 3
    assert stats["retries"] == 2
    assert stats["timeouts"] == 0
    assert stats["rate_limit_errors"] == 0
    assert stats["last_trace_id"] == "trace-503-fail"
    assert stats["input_tokens"] == 0
    assert stats["total_tokens"] == 0
    assert stats["billed_units"] == 0


@pytest.mark.parametrize("kind", ["embedding", "reranker"])
def test_remote_providers_429_retry_success_ignores_retry_after_currently(
    kind: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr(remote_providers.time, "sleep", sleeps.append)
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(
                429,
                headers={"Retry-After": "120"},
                json={"error": SECRET_KEY, "query": QUERY_MARKER},
            )
        return _success_response(kind, request)

    provider = _make_provider(
        kind, handler, max_retries=1, retry_backoff_seconds=0.5
    )
    _invoke_provider(kind, provider)
    assert calls["count"] == 2
    # Current implementation ignores Retry-After and uses configured exponential backoff.
    assert sleeps == [0.5]
    stats = provider.stats()
    assert stats["requests"] == 2
    assert stats["successful_requests"] == 1
    assert stats["failures"] == 1
    assert stats["retries"] == 1
    assert stats["rate_limit_errors"] == 1
    assert stats["timeouts"] == 0
    assert stats["input_tokens"] == 3


@pytest.mark.parametrize("kind", ["embedding", "reranker"])
def test_remote_providers_429_exhaustion_ignores_retry_after_currently(
    kind: str, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr(remote_providers.time, "sleep", sleeps.append)
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        return httpx.Response(
            429,
            headers={"Retry-After": "120"},
            json={
                "error": SECRET_KEY,
                "query": QUERY_MARKER,
                "passage": PASSAGE_MARKER,
            },
        )

    provider = _make_provider(
        kind, handler, max_retries=2, retry_backoff_seconds=0.5
    )
    with pytest.raises(RemoteProviderRequestError) as exc_info:
        _invoke_provider(kind, provider)
    assert calls["count"] == 3
    # Current behavior: configured backoff only; Retry-After is not consulted.
    assert sleeps == [0.5, 1.0]
    message = str(exc_info.value)
    assert "after 3 attempt(s)" in message
    assert "http_429" in message
    _assert_error_sanitized(exc_info.value)
    assert SECRET_KEY not in caplog.text
    stats = provider.stats()
    assert stats["requests"] == 3
    assert stats["successful_requests"] == 0
    assert stats["failures"] == 3
    assert stats["retries"] == 2
    assert stats["rate_limit_errors"] == 3
    assert stats["timeouts"] == 0
    assert stats["input_tokens"] == 0


@pytest.mark.parametrize("kind", ["embedding", "reranker"])
def test_remote_providers_timeout_retry_success_and_exhaustion(
    kind: str, caplog: pytest.LogCaptureFixture
) -> None:
    attempts = {"count": 0}

    def recover_handler(request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise httpx.ReadTimeout(
                f"timed out {SECRET_KEY} {QUERY_MARKER} {PASSAGE_MARKER}",
                request=request,
            )
        return _success_response(kind, request)

    recovering = _make_provider(kind, recover_handler, max_retries=1)
    _invoke_provider(kind, recovering)
    assert attempts["count"] == 2
    stats = recovering.stats()
    assert stats["requests"] == 2
    assert stats["successful_requests"] == 1
    assert stats["failures"] == 1
    assert stats["retries"] == 1
    assert stats["timeouts"] == 1
    assert stats["input_tokens"] == 3

    timeout_calls = {"count": 0}

    def always_timeout(request: httpx.Request) -> httpx.Response:
        timeout_calls["count"] += 1
        raise httpx.ConnectTimeout(
            f"connect timeout {SECRET_KEY} {QUERY_MARKER}", request=request
        )

    exhausted = _make_provider(kind, always_timeout, max_retries=2)
    with pytest.raises(RemoteProviderRequestError) as exc_info:
        _invoke_provider(kind, exhausted)
    assert timeout_calls["count"] == 3
    assert "after 3 attempt(s)" in str(exc_info.value)
    assert "timeout" in str(exc_info.value)
    _assert_error_sanitized(exc_info.value)
    assert SECRET_KEY not in caplog.text
    stats = exhausted.stats()
    assert stats["requests"] == 3
    assert stats["successful_requests"] == 0
    assert stats["failures"] == 3
    assert stats["retries"] == 2
    assert stats["timeouts"] == 3
    assert stats["input_tokens"] == 0


@pytest.mark.parametrize("kind", ["embedding", "reranker"])
@pytest.mark.parametrize("status", [400, 401, 403])
def test_remote_providers_non_retry_4xx_fail_once_without_leaking(
    kind: str,
    status: int,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr(remote_providers.time, "sleep", sleeps.append)
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        return httpx.Response(
            status,
            headers={"Retry-After": "30"},
            json={
                "error": SECRET_KEY,
                "query": QUERY_MARKER,
                "passage": PASSAGE_MARKER,
                "raw": RAW_MARKER,
            },
        )

    provider = _make_provider(
        kind, handler, max_retries=2, retry_backoff_seconds=0.5
    )
    with pytest.raises(RemoteProviderRequestError) as exc_info:
        _invoke_provider(kind, provider)
    assert calls["count"] == 1
    assert sleeps == []
    assert f"HTTP {status}" in str(exc_info.value)
    _assert_error_sanitized(exc_info.value)
    assert SECRET_KEY not in caplog.text
    assert QUERY_MARKER not in caplog.text
    assert PASSAGE_MARKER not in caplog.text
    stats = provider.stats()
    assert stats["requests"] == 1
    assert stats["successful_requests"] == 0
    assert stats["failures"] == 1
    assert stats["retries"] == 0
    assert stats["rate_limit_errors"] == 0
    assert stats["timeouts"] == 0
    assert stats["input_tokens"] == 0


@pytest.mark.parametrize("kind", ["embedding", "reranker"])
@pytest.mark.parametrize("case", ["invalid_json", "non_object", "redirect"])
def test_remote_providers_invalid_http_payloads_and_redirects_fail_safely(
    kind: str,
    case: str,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr(remote_providers.time, "sleep", sleeps.append)
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if case == "invalid_json":
            return httpx.Response(
                200,
                content=(
                    f"<html>{SECRET_KEY} {QUERY_MARKER} {PASSAGE_MARKER} "
                    f"{RAW_MARKER}</html>"
                ).encode(),
            )
        if case == "non_object":
            return httpx.Response(
                200, json=[SECRET_KEY, QUERY_MARKER, PASSAGE_MARKER, RAW_MARKER]
            )
        return httpx.Response(
            302,
            headers={"Location": "https://redirect.mock.invalid/"},
            json={
                "data": [{"index": 0, "embedding": [1.0, 0.0]}],
                "results": [{"index": 0, "relevance_score": 1.0}],
            },
        )

    provider = _make_provider(
        kind, handler, max_retries=2, retry_backoff_seconds=0.5
    )
    with pytest.raises(RemoteProviderRequestError) as exc_info:
        _invoke_provider(kind, provider)
    expected = {
        "invalid_json": "invalid JSON",
        "non_object": "non-object JSON",
        "redirect": "HTTP 302",
    }[case]
    assert expected in str(exc_info.value)
    assert calls["count"] == 1
    assert sleeps == []
    _assert_error_sanitized(exc_info.value)
    assert SECRET_KEY not in caplog.text
    stats = provider.stats()
    assert stats["requests"] == 1
    assert stats["successful_requests"] == 0
    assert stats["failures"] == 1
    assert stats["retries"] == 0
    assert stats["input_tokens"] == 0


@pytest.mark.parametrize(
    "case,payload,expected",
    [
        (
            "count_mismatch",
            {"data": [{"index": 0, "embedding": [1.0, 0.0]}]},
            "item count mismatch",
        ),
        ("missing_data", {}, "item count mismatch"),
        ("data_not_list", {"data": RAW_MARKER}, "item count mismatch"),
        (
            "item_not_object",
            {
                "data": [
                    {"index": 0, "embedding": [1.0, 0.0]},
                    RAW_MARKER,
                ]
            },
            "is not an object",
        ),
        (
            "missing_index",
            {"data": [{"embedding": [1.0, 0.0]}, {"index": 1, "embedding": [1.0, 0.0]}]},
            "invalid index",
        ),
        (
            "out_of_range_index",
            {
                "data": [
                    {"index": 2, "embedding": [1.0, 0.0]},
                    {"index": 1, "embedding": [1.0, 0.0]},
                ]
            },
            "invalid index",
        ),
        (
            "bool_index",
            {
                "data": [
                    {"index": True, "embedding": [1.0, 0.0]},
                    {"index": 0, "embedding": [1.0, 0.0]},
                ]
            },
            "invalid index",
        ),
        (
            "duplicate_index",
            {
                "data": [
                    {"index": 0, "embedding": [1.0, 0.0]},
                    {"index": 0, "embedding": [1.0, 0.0]},
                ]
            },
            "duplicate index",
        ),
        (
            "empty_vector",
            {"data": [{"index": 0, "embedding": []}, {"index": 1, "embedding": [1.0, 0.0]}]},
            "empty vector",
        ),
        (
            "zero_vector",
            {
                "data": [
                    {"index": 0, "embedding": [0.0, 0.0]},
                    {"index": 1, "embedding": [1.0, 0.0]},
                ]
            },
            "zero vector",
        ),
        (
            "non_numeric_vector",
            {
                "data": [
                    {"index": 0, "embedding": [f"{SECRET_KEY} {PASSAGE_MARKER}", 1.0]},
                    {"index": 1, "embedding": [1.0, 0.0]},
                ]
            },
            "non-numeric vector value",
        ),
        (
            "bool_vector",
            {
                "data": [
                    {"index": 0, "embedding": [True, 1.0]},
                    {"index": 1, "embedding": [1.0, 0.0]},
                ]
            },
            "non-numeric vector value",
        ),
        (
            "nan_vector",
            (
                '{"data":[{"index":0,"embedding":[NaN,1.0]},'
                '{"index":1,"embedding":[1.0,0.0]}]}'
            ),
            "non-finite vector value",
        ),
        (
            "dimension_changed_in_batch",
            {
                "data": [
                    {"index": 0, "embedding": [1.0, 0.0]},
                    {"index": 1, "embedding": [1.0, 0.0, 0.0]},
                ]
            },
            "dimension changed",
        ),
        (
            "invalid_usage",
            {
                "data": [
                    {"index": 0, "embedding": [1.0, 0.0]},
                    {"index": 1, "embedding": [1.0, 0.0]},
                ],
                "usage": {"prompt_tokens": f"{SECRET_KEY} {RAW_MARKER}"},
            },
            "invalid usage metadata",
        ),
    ],
)
def test_remote_embedding_rejects_malformed_responses_with_sanitized_errors(
    case: str,
    payload: Any,
    expected: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert json.loads(request.content)["input"] == [
                f"{QUERY_MARKER}-{PASSAGE_MARKER}",
                "second-input",
            ]
        if isinstance(payload, str):
            return httpx.Response(200, content=payload.encode())
        return httpx.Response(200, json=payload)

    provider = SiliconFlowEmbeddingProvider(
        api_key=SECRET_KEY,
        base_url=MOCK_BASE_URL,
        client=_client(handler),
        max_retries=0,
    )
    with pytest.raises(RemoteProviderRequestError) as exc_info:
        provider.embed_documents(
            [f"{QUERY_MARKER}-{PASSAGE_MARKER}", "second-input"]
        )
    assert expected in str(exc_info.value), case
    _assert_error_sanitized(exc_info.value)
    assert PASSAGE_MARKER not in caplog.text
    assert provider.dimension == 0
    stats = provider.stats()
    assert stats["requests"] == 1
    # _post_json counted the HTTP/JSON success before semantic validation.
    assert stats["successful_requests"] == 1
    assert stats["failures"] == 0
    assert stats["retries"] == 0
    assert stats["input_tokens"] == 0
    assert stats["total_tokens"] == 0
    assert stats["billed_units"] == 0


def test_remote_embedding_rejects_dimension_change_between_responses() -> None:
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        embedding = [1.0, 0.0] if calls["count"] == 1 else [1.0, 0.0, 0.0]
        return httpx.Response(
            200,
            json={
                "data": [{"index": 0, "embedding": embedding}],
                "usage": {
                    "prompt_tokens": 4 if calls["count"] == 1 else 5,
                    "total_tokens": 4 if calls["count"] == 1 else 5,
                },
            },
        )

    provider = SiliconFlowEmbeddingProvider(
        api_key=SECRET_KEY,
        base_url=MOCK_BASE_URL,
        client=_client(handler),
        max_retries=0,
    )
    text = f"{QUERY_MARKER}-{PASSAGE_MARKER}"
    assert provider.embed_documents([text]) == [[1.0, 0.0]]
    with pytest.raises(RemoteProviderRequestError, match="dimension changed") as exc_info:
        provider.embed_documents([text])
    _assert_error_sanitized(exc_info.value)
    assert calls["count"] == 2
    assert provider.dimension == 2
    description = provider.describe()
    assert description["observed_dimension"] == 2
    assert SECRET_KEY not in repr(description)
    stats = provider.stats()
    assert stats["requests"] == 2
    assert stats["successful_requests"] == 2
    assert stats["failures"] == 0
    # Second response passed HTTP/JSON checks but failed before usage accounting.
    assert stats["input_tokens"] == 4
    assert stats["total_tokens"] == 4
    assert stats["billed_units"] == 4


@pytest.mark.parametrize(
    "case,payload,expected",
    [
        ("missing_results", {}, "missing results"),
        ("results_not_list", {"results": RAW_MARKER}, "missing results"),
        (
            "result_not_object",
            {"results": [RAW_MARKER]},
            "is not an object",
        ),
        (
            "missing_index",
            {"results": [{"relevance_score": 1.0}, {"index": 1, "relevance_score": 0.5}]},
            "invalid index",
        ),
        (
            "out_of_range_index",
            {"results": [{"index": 2, "relevance_score": 1.0}]},
            "invalid index",
        ),
        (
            "bool_index",
            {
                "results": [
                    {"index": True, "relevance_score": 1.0},
                    {"index": 0, "relevance_score": 0.5},
                ]
            },
            "invalid index",
        ),
        (
            "duplicate_index",
            {
                "results": [
                    {"index": 0, "relevance_score": 1.0},
                    {"index": 0, "relevance_score": 0.5},
                ]
            },
            "duplicate index",
        ),
        (
            "missing_score",
            {"results": [{"index": 0}, {"index": 1, "relevance_score": 0.5}]},
            "missing relevance_score",
        ),
        (
            "null_score",
            {
                "results": [
                    {"index": 0, "relevance_score": None},
                    {"index": 1, "relevance_score": 0.5},
                ]
            },
            "missing relevance_score",
        ),
        (
            "incomplete_scores",
            {"results": [{"index": 0, "relevance_score": 1.0}]},
            "did not score every candidate",
        ),
        (
            "non_numeric_score",
            {
                "results": [
                    {
                        "index": 0,
                        "relevance_score": f"{SECRET_KEY} {PASSAGE_MARKER}",
                    },
                    {"index": 1, "relevance_score": 0.5},
                ]
            },
            "non-numeric relevance_score",
        ),
        (
            "bool_score",
            {
                "results": [
                    {"index": 0, "relevance_score": True},
                    {"index": 1, "relevance_score": 0.5},
                ]
            },
            "non-numeric relevance_score",
        ),
        (
            "nan_score",
            (
                '{"results":[{"index":0,"relevance_score":NaN},'
                '{"index":1,"relevance_score":0.5}]}'
            ),
            "non-finite relevance_score",
        ),
        (
            "invalid_usage",
            {
                "results": [
                    {"index": 0, "relevance_score": 1.0},
                    {"index": 1, "relevance_score": 0.5},
                ],
                "usage": {"prompt_tokens": f"{SECRET_KEY} {RAW_MARKER}"},
            },
            "invalid usage metadata",
        ),
    ],
)
def test_remote_reranker_rejects_malformed_responses_with_sanitized_errors(
    case: str,
    payload: Any,
    expected: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        data = json.loads(request.content)
        assert data["query"] == QUERY_MARKER
        assert data["documents"] == [
            f"{PASSAGE_MARKER}-0",
            f"{PASSAGE_MARKER}-1",
        ]
        if isinstance(payload, str):
            return httpx.Response(200, content=payload.encode())
        return httpx.Response(200, json=payload)

    provider = SiliconFlowReranker(
        api_key=SECRET_KEY,
        base_url=MOCK_BASE_URL,
        client=_client(handler),
        max_retries=0,
    )
    with pytest.raises(RemoteProviderRequestError) as exc_info:
        provider.score_pairs(
            QUERY_MARKER,
            [f"{PASSAGE_MARKER}-0", f"{PASSAGE_MARKER}-1"],
        )
    assert expected in str(exc_info.value), case
    _assert_error_sanitized(exc_info.value)
    assert PASSAGE_MARKER not in caplog.text
    stats = provider.stats()
    assert stats["requests"] == 1
    assert stats["successful_requests"] == 1
    assert stats["failures"] == 0
    assert stats["retries"] == 0
    assert stats["input_tokens"] == 0
    assert stats["total_tokens"] == 0
    assert stats["billed_units"] == 0


def test_remote_embedding_partial_batch_failure_keeps_prior_usage_only(
    caplog: pytest.LogCaptureFixture,
) -> None:
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        payload = json.loads(request.content)
        if len(payload["input"]) == 2:
            return httpx.Response(
                200,
                headers={"x-siliconcloud-trace-id": "trace-batch-ok"},
                json={
                    "data": [
                        {"index": 1, "embedding": [0.0, 2.0]},
                        {"index": 0, "embedding": [3.0, 4.0]},
                    ],
                    "usage": {"prompt_tokens": 7, "total_tokens": 7},
                },
            )
        return httpx.Response(
            503,
            headers={"x-siliconcloud-trace-id": "trace-batch-fail"},
            json={
                "error": SECRET_KEY,
                "query": QUERY_MARKER,
                "passage": f"{PASSAGE_MARKER}-3",
            },
        )

    provider = SiliconFlowEmbeddingProvider(
        api_key=SECRET_KEY,
        base_url=MOCK_BASE_URL,
        client=_client(handler),
        batch_size=2,
        max_retries=1,
        retry_backoff_seconds=0.0,
    )
    with pytest.raises(RemoteProviderRequestError) as exc_info:
        provider.embed_documents(["first", "second", f"{PASSAGE_MARKER}-3"])
    assert calls["count"] == 3
    message = str(exc_info.value)
    assert "after 2 attempt(s)" in message
    assert "http_503" in message
    _assert_error_sanitized(exc_info.value)
    assert PASSAGE_MARKER not in caplog.text
    stats = provider.stats()
    assert stats["requests"] == 3
    assert stats["successful_requests"] == 1
    assert stats["failures"] == 2
    assert stats["retries"] == 1
    assert stats["timeouts"] == 0
    assert stats["rate_limit_errors"] == 0
    assert stats["input_tokens"] == 7
    assert stats["output_tokens"] == 0
    assert stats["total_tokens"] == 7
    assert stats["billed_units"] == 7
    assert stats["last_trace_id"] == "trace-batch-fail"
    assert provider.dimension == 2


def test_remote_reranker_partial_chunk_failure_keeps_prior_usage_only(
    caplog: pytest.LogCaptureFixture,
) -> None:
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        payload = json.loads(request.content)
        documents = payload["documents"]
        assert payload["query"] == QUERY_MARKER
        if len(documents) == 2 and documents[0].startswith("p0-"):
            return httpx.Response(
                200,
                json={
                    "results": [
                        {"index": 1, "relevance_score": 0.1},
                        {"index": 0, "relevance_score": 0.9},
                    ],
                    "meta": {
                        "tokens": {"input_tokens": 11, "output_tokens": 0},
                        "billed_units": {"input_tokens": 11},
                    },
                },
            )
        return httpx.Response(
            503,
            json={
                "error": SECRET_KEY,
                "query": QUERY_MARKER,
                "passage": f"{PASSAGE_MARKER}-2",
            },
        )

    provider = SiliconFlowReranker(
        api_key=SECRET_KEY,
        base_url=MOCK_BASE_URL,
        client=_client(handler),
        max_documents_per_request=2,
        max_retries=1,
        retry_backoff_seconds=0.0,
    )
    passages = [f"p{i}-{PASSAGE_MARKER}" for i in range(5)]
    with pytest.raises(RemoteProviderRequestError) as exc_info:
        provider.score_pairs(QUERY_MARKER, passages)
    assert calls["count"] == 3
    message = str(exc_info.value)
    assert "after 2 attempt(s)" in message
    assert "http_503" in message
    _assert_error_sanitized(exc_info.value, "p0-", "p1-", "p2-")
    assert PASSAGE_MARKER not in caplog.text
    stats = provider.stats()
    assert stats["requests"] == 3
    assert stats["successful_requests"] == 1
    assert stats["failures"] == 2
    assert stats["retries"] == 1
    assert stats["timeouts"] == 0
    assert stats["rate_limit_errors"] == 0
    assert stats["input_tokens"] == 11
    assert stats["output_tokens"] == 0
    assert stats["total_tokens"] == 11
    assert stats["billed_units"] == 11


@pytest.mark.parametrize("kind", ["embedding", "reranker"])
def test_remote_providers_accept_valid_content_without_usage_as_zero_tokens(
    kind: str,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if kind == "embedding":
            return httpx.Response(
                200,
                json={"data": [{"index": 0, "embedding": [3.0, 4.0]}]},
            )
        return httpx.Response(
            200,
            json={"results": [{"index": 0, "relevance_score": 0.5}]},
        )

    provider = _make_provider(kind, handler)
    result = _invoke_provider(kind, provider)
    if kind == "embedding":
        assert len(result) == 1
        assert result[0] == pytest.approx([0.6, 0.8])
    else:
        assert result == [0.5]
    stats = provider.stats()
    assert stats["requests"] == 1
    assert stats["successful_requests"] == 1
    assert stats["failures"] == 0
    assert stats["input_tokens"] == 0
    assert stats["output_tokens"] == 0
    assert stats["total_tokens"] == 0
    assert stats["billed_units"] == 0


def test_remote_embedding_preserves_long_text_and_query_without_truncation() -> None:
    long_document = "长材料开头-" + ("甲" * 20000) + "-长材料结尾"
    long_query = f"{QUERY_MARKER}-" + ("q" * 12000) + "-query-end"
    recorded: list[list[str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        recorded.append(payload["input"])
        return httpx.Response(
            200,
            json={
                "data": [{"index": 0, "embedding": [1.0, 0.0]}],
                "usage": {"prompt_tokens": 13, "total_tokens": 13},
            },
        )

    provider = SiliconFlowEmbeddingProvider(
        api_key=SECRET_KEY,
        base_url=MOCK_BASE_URL,
        client=_client(handler),
        query_instruction="长查询指令",
    )
    assert provider.embed_documents([long_document]) == [[1.0, 0.0]]
    assert provider.embed_query(long_query) == [1.0, 0.0]
    assert recorded == [
        [long_document],
        [f"Instruct: 长查询指令\nQuery: {long_query}"],
    ]
    stats = provider.stats()
    assert stats["requests"] == 2
    assert stats["successful_requests"] == 2
    assert stats["input_tokens"] == 26
    assert stats["total_tokens"] == 26


def test_remote_reranker_candidate_pool_boundaries_and_long_passages() -> None:
    documents = [f"doc-{index:03d}-" + ("x" * 12) for index in range(130)]
    documents[17] = f"doc-017-{'y' * 15000}"
    calls: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        calls.append(payload)
        chunk = payload["documents"]
        results = []
        for local_index, document in enumerate(chunk):
            global_index = int(document.split("-")[1])
            results.append(
                {"index": local_index, "relevance_score": float(global_index)}
            )
        results.reverse()
        size = len(chunk)
        return httpx.Response(
            200,
            json={
                "results": results,
                "meta": {
                    "tokens": {"input_tokens": size, "output_tokens": 0},
                    "billed_units": {"input_tokens": size},
                },
            },
        )

    provider = SiliconFlowReranker(
        api_key=SECRET_KEY,
        base_url=MOCK_BASE_URL,
        client=_client(handler),
        max_documents_per_request=64,
    )
    scores = provider.score_pairs(QUERY_MARKER, documents)
    assert scores == [float(index) for index in range(130)]
    assert [len(call["documents"]) for call in calls] == [64, 64, 2]
    assert calls[0]["documents"][0] == documents[0]
    assert calls[0]["documents"][17] == documents[17]
    assert len(calls[0]["documents"][17]) == len(documents[17])
    assert calls[1]["documents"][0] == documents[64]
    assert provider.score_pairs(QUERY_MARKER, []) == []
    assert len(calls) == 3
    stats = provider.stats()
    assert stats["requests"] == 3
    assert stats["successful_requests"] == 3
    assert stats["failures"] == 0
    assert stats["input_tokens"] == 130
    assert stats["total_tokens"] == 130
    assert stats["billed_units"] == 130


@pytest.mark.parametrize("kind", ["embedding", "reranker"])
def test_remote_provider_stats_are_consistent_under_concurrent_mock_calls(
    kind: str,
) -> None:
    barrier = threading.Barrier(8, timeout=5.0)

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        marker = payload["input"][0] if kind == "embedding" else payload["query"]
        barrier.wait()
        if marker.startswith("fail"):
            return httpx.Response(503, json={"error": "busy"})
        return _success_response(kind, request)

    provider = _make_provider(kind, handler, max_retries=0)

    def work(index: int) -> bool:
        prefix = "fail" if index % 4 == 0 else "ok"
        try:
            if kind == "embedding":
                provider.embed_documents([f"{prefix}-{index}-{PASSAGE_MARKER}"])
            else:
                assert isinstance(provider, SiliconFlowReranker)
                provider.score_pairs(
                    f"{prefix}-{index}-{QUERY_MARKER}",
                    [f"{PASSAGE_MARKER}-{index}"],
                )
        except RemoteProviderRequestError:
            return False
        return True

    with ThreadPoolExecutor(max_workers=8) as executor:
        outcomes = list(executor.map(work, range(32)))
    assert outcomes.count(True) == 24
    assert outcomes.count(False) == 8
    stats = provider.stats()
    assert stats["requests"] == 32
    assert stats["successful_requests"] == 24
    assert stats["failures"] == 8
    assert stats["retries"] == 0
    assert stats["timeouts"] == 0
    assert stats["rate_limit_errors"] == 0
    assert stats["input_tokens"] == 72
    assert stats["output_tokens"] == 0
    assert stats["total_tokens"] == 72
    assert stats["billed_units"] == 72
