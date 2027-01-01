from __future__ import annotations

import json

import httpx
import pytest
from pydantic import BaseModel, ConfigDict

from app.core.policy import ExternalProcessingDenied
from app.providers.llm.provider import (
    LLMNotConfiguredError,
    LLMRequestError,
    OpenAICompatibleProvider,
)
from tests.analysis.helpers import (
    TransportScript,
    chat_response,
    make_document,
    make_settings,
)


class Echo(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answer: str


def _call(provider: OpenAICompatibleProvider, *, documents: list | None = None):
    return provider.complete_json(
        system_prompt="# prompt_version: test_prompt_v1",
        user_payload={"question": "hello"},
        prompt_version="test_prompt_v1",
        response_model=Echo,
        source_documents=documents if documents is not None else [make_document("doc_ok")],
    )


def test_authorized_call_records_safe_provider_run_metadata() -> None:
    transport = TransportScript({"test_prompt_v1": lambda payload: {"answer": "ok"}})
    provider = OpenAICompatibleProvider(make_settings(), transport=transport)
    result = _call(provider)
    assert result.value.answer == "ok"
    run = result.run
    assert run.provider == "openai_compatible"
    assert run.model == "test-model"
    assert run.prompt_version == "test_prompt_v1"
    assert run.call_count == 1
    assert run.success is True
    assert run.token_usage is not None
    assert run.token_usage.prompt_tokens == 10
    assert run.token_usage.completion_tokens == 5
    assert run.token_usage.total_tokens == 15
    assert run.latency_ms is not None and run.latency_ms >= 0
    assert len(run.input_hash) == 64 and len(run.output_hash or "") == 64
    dump = json.dumps(run.model_dump(mode="json"), ensure_ascii=False)
    assert "sk-test-secret-value" not in dump
    assert "hello" not in dump
    assert transport.call_count == 1
    request = transport.requests[0]
    assert request["url"].endswith("/chat/completions")
    assert request["headers"]["authorization"] == "Bearer sk-test-secret-value"
    assert request["headers"]["user-agent"] == "TenderMind/0.1"
    assert request["headers"]["x-opencode-session"]
    assert request["body"]["model"] == "test-model"
    assert "enable_thinking" not in request["body"]


def test_session_header_is_stable_across_calls_on_same_provider() -> None:
    transport = TransportScript(
        {
            "test_prompt_v1": lambda payload: {"answer": "ok"},
            "test_prompt_v2": lambda payload: {"answer": "ok"},
        }
    )
    provider = OpenAICompatibleProvider(make_settings(), transport=transport)
    _call(provider)
    provider.complete_json(
        system_prompt="# prompt_version: test_prompt_v2",
        user_payload={"question": "hello"},
        prompt_version="test_prompt_v2",
        response_model=Echo,
        source_documents=[make_document("doc_ok")],
    )
    sessions = [request["headers"]["x-opencode-session"] for request in transport.requests]
    assert len(sessions) == 2
    assert sessions[0] == sessions[1]


def test_optional_enable_thinking_flag_is_forwarded_only_when_configured() -> None:
    transport = TransportScript({"test_prompt_v1": lambda payload: {"answer": "ok"}})
    provider = OpenAICompatibleProvider(make_settings(enable_thinking=False), transport=transport)
    _call(provider)
    assert transport.requests[0]["body"]["enable_thinking"] is False


def test_default_temperature_is_zero_and_max_tokens_is_not_sent() -> None:
    transport = TransportScript({"test_prompt_v1": lambda payload: {"answer": "ok"}})
    provider = OpenAICompatibleProvider(make_settings(), transport=transport)
    _call(provider)
    body = transport.requests[0]["body"]
    assert body["temperature"] == 0
    assert "max_tokens" not in body


def test_temperature_and_max_tokens_are_forwarded_when_configured() -> None:
    from pydantic import SecretStr

    from app.core.config import Settings

    transport = TransportScript({"test_prompt_v1": lambda payload: {"answer": "ok"}})
    settings = Settings(
        _env_file=None,
        llm_base_url="https://llm.test.invalid/v1",
        llm_api_key=SecretStr("sk-test-secret-value"),
        llm_model="test-model",
        llm_temperature=0.7,
        llm_max_tokens=123,
    )
    provider = OpenAICompatibleProvider(settings, transport=transport)
    _call(provider)
    body = transport.requests[0]["body"]
    assert body["temperature"] == 0.7
    assert body["max_tokens"] == 123


def test_blank_optional_max_tokens_env_stays_unset() -> None:
    from pydantic import SecretStr

    from app.core.config import Settings

    settings = Settings(
        _env_file=None,
        llm_base_url="https://llm.test.invalid/v1",
        llm_api_key=SecretStr("sk-test-secret-value"),
        llm_model="test-model",
        llm_max_tokens="",  # type: ignore[arg-type] - blank env value in .env templates
    )
    assert settings.llm_max_tokens is None


def test_optional_reasoning_effort_is_forwarded_only_when_configured() -> None:
    from pydantic import SecretStr

    from app.core.config import Settings

    transport = TransportScript({"test_prompt_v1": lambda payload: {"answer": "ok"}})
    settings = Settings(
        _env_file=None,
        llm_base_url="https://llm.test.invalid/v1",
        llm_api_key=SecretStr("sk-test-secret-value"),
        llm_model="test-model",
        llm_reasoning_effort="none",
    )
    provider = OpenAICompatibleProvider(settings, transport=transport)
    _call(provider)
    assert transport.requests[0]["body"]["reasoning_effort"] == "none"


def test_times_out_after_bounded_retries_without_leaking_key_or_body() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise httpx.ReadTimeout("timeout", request=request)
        if calls == 2:
            return httpx.Response(503, text="upstream unavailable")
        return chat_response("not-json-at-all")

    transport = httpx.MockTransport(handler)
    sleeps: list[float] = []
    provider = OpenAICompatibleProvider(
        make_settings(max_retries=2), transport=transport, sleep=sleeps.append
    )
    with pytest.raises(LLMRequestError) as exc_info:
        _call(provider)
    exc = exc_info.value
    assert exc.run is not None
    assert exc.run.success is False
    assert exc.run.call_count == 3
    assert exc.run.error_code == "llm_invalid_json"
    assert calls == 3
    assert len(sleeps) == 2
    assert provider.stats.transport_failures == 1
    assert provider.stats.http_failures == 1
    assert provider.stats.json_failures == 1
    text = f"{exc} {exc.run.model_dump_json()}"
    assert "sk-test-secret-value" not in text
    assert "not-json-at-all" not in text
    assert "upstream unavailable" not in text


def test_schema_invalid_response_is_retried_then_rejected() -> None:
    responses: list[httpx.Response] = [
        chat_response({"unexpected": "field"}),
        chat_response({"answer": "valid"}),
    ]
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return responses.pop(0)

    provider = OpenAICompatibleProvider(
        make_settings(max_retries=1),
        transport=httpx.MockTransport(handler),
        sleep=lambda _: None,
    )
    result = _call(provider)
    assert result.value.answer == "valid"
    assert result.run.call_count == 2
    assert len(seen) == 2
    assert provider.stats.schema_failures == 1
    assert provider.stats.attempts == 2
    assert provider.stats.schema_pass_rate == 0.5
    assert result.run.token_usage is not None
    assert result.run.token_usage.total_tokens == 30


def test_non_retryable_http_error_stops_after_one_call() -> None:
    seen = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal seen
        seen += 1
        return httpx.Response(401, json={"error": "bad key sk-test-secret-value"})

    provider = OpenAICompatibleProvider(
        make_settings(max_retries=3),
        transport=httpx.MockTransport(handler),
        sleep=lambda _: None,
    )
    with pytest.raises(LLMRequestError) as exc_info:
        _call(provider)
    assert seen == 1
    assert exc_info.value.run.call_count == 1
    assert exc_info.value.run.error_code == "llm_http_401"
    assert "sk-test-secret-value" not in str(exc_info.value)
    assert "bad key" not in str(exc_info.value)


def test_provider_not_configured_fails_before_transport() -> None:
    transport = TransportScript({})
    provider = OpenAICompatibleProvider(make_settings(configured=False), transport=transport)
    with pytest.raises(LLMNotConfiguredError):
        _call(provider)
    assert transport.call_count == 0


def test_unauthorized_document_denied_before_any_transport_call() -> None:
    transport = TransportScript({"test_prompt_v1": lambda payload: {"answer": "should-not-run"}})
    provider = OpenAICompatibleProvider(make_settings(), transport=transport)
    denied_doc = make_document("doc_denied", allowed=False)
    with pytest.raises(ExternalProcessingDenied):
        _call(provider, documents=[denied_doc])
    assert transport.call_count == 0
    assert provider.stats.transport_calls == 0


def test_mixed_authorized_and_unauthorized_documents_still_make_zero_calls() -> None:
    transport = TransportScript({"test_prompt_v1": lambda payload: {"answer": "should-not-run"}})
    provider = OpenAICompatibleProvider(make_settings(), transport=transport)
    documents = [
        make_document("doc_allowed", allowed=True),
        make_document("doc_denied", allowed=False),
    ]
    with pytest.raises(ExternalProcessingDenied):
        _call(provider, documents=documents)
    assert transport.call_count == 0


def test_unauthorized_denial_takes_precedence_over_missing_configuration() -> None:
    transport = TransportScript({})
    provider = OpenAICompatibleProvider(make_settings(configured=False), transport=transport)
    with pytest.raises(ExternalProcessingDenied):
        _call(provider, documents=[make_document("doc_denied", allowed=False)])
    assert transport.call_count == 0
