"""OpenAI-compatible Chat Completions provider with an explicit data gate.

Configuration comes from `Settings` (`LLM_BASE_URL`, `LLM_API_KEY`,
`LLM_MODEL`, `LLM_TIMEOUT_SECONDS`, `LLM_MAX_RETRIES`). No model name is
hardcoded. Before the first HTTP request every source document whose content
is placed in the prompt must have `external_processing_allowed=true`; an
unauthorized document fails closed with `ExternalProcessingDenied` and zero
transport calls.

Logs, exception messages and `ProviderRunMeta` never include API keys or full
prompt/response text. Only hashes, token usage, latency and safe error codes
are recorded.
"""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, SecretStr, ValidationError

from app.core.config import Settings
from app.core.policy import ensure_external_processing_allowed
from app.schemas.document import DataPolicy, Document
from app.schemas.provider import ProviderRunMeta, TokenUsage

T = TypeVar("T", bound=BaseModel)

PROVIDER_NAME = "openai_compatible"
RETRYABLE_HTTP_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}


class LLMProviderError(RuntimeError):
    """Base class for safe, user-displayable provider failures."""

    code = "llm_error"

    def __init__(self, message: str, *, run: ProviderRunMeta | None = None) -> None:
        self.safe_message = message
        self.run = run
        super().__init__(message)


class LLMNotConfiguredError(LLMProviderError):
    code = "llm_not_configured"


class LLMRequestError(LLMProviderError):
    """Provider call failed after bounded attempts; `run` records safe metadata."""

    code = "llm_request_failed"

    def __init__(self, message: str, *, run: ProviderRunMeta) -> None:
        super().__init__(message, run=run)
        self.code = run.error_code or self.code


@dataclass
class ProviderStats:
    """In-process counters used by offline tests and the evaluation harness."""

    attempts: int = 0
    transport_calls: int = 0
    json_failures: int = 0
    schema_failures: int = 0
    http_failures: int = 0
    transport_failures: int = 0

    @property
    def schema_pass_rate(self) -> float | None:
        if self.attempts == 0:
            return None
        passed = self.attempts - self.json_failures - self.schema_failures
        return round(max(passed, 0) / self.attempts, 4)


@dataclass(frozen=True)
class LLMCallResult[T]:
    value: T
    run: ProviderRunMeta


def _canonical_json(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _safe_validation_summary(exc: ValidationError) -> str:
    parts: list[str] = []
    for error in exc.errors(include_url=False, include_input=False)[:5]:
        location = ".".join(str(part) for part in error.get("loc", ()))
        error_type = str(error.get("type", "validation_error"))
        parts.append(f"{location}:{error_type}" if location else error_type)
    return "; ".join(parts)


class OpenAICompatibleProvider:
    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.perf_counter,
        stats: ProviderStats | None = None,
        gate_external_processing: bool = True,
    ) -> None:
        self._settings = settings
        # False only for a server-registered local LLM endpoint, whose
        # traffic never leaves the machine and therefore needs no consent.
        self._gate_external_processing = gate_external_processing
        self._transport = transport
        self._sleep = sleep
        self._clock = clock
        self.stats = stats or ProviderStats()
        # Stable per-provider conversation id (required by OpenCode Go routing;
        # harmless for other OpenAI-compatible providers).
        self._session_id = str(uuid.uuid4())

    @property
    def provider_name(self) -> str:
        return PROVIDER_NAME

    @property
    def model_name(self) -> str:
        model = self._settings.llm_model
        if not model or not model.strip():
            raise LLMNotConfiguredError("LLM provider is not configured: LLM_MODEL is missing")
        return model

    @property
    def timeout_seconds(self) -> float:
        return self._settings.llm_timeout_seconds

    @property
    def max_retries(self) -> int:
        return self._settings.llm_max_retries

    def _ensure_configured(self) -> None:
        if not self._settings.llm_configured:
            raise LLMNotConfiguredError(
                "LLM provider is not configured: set LLM_BASE_URL, LLM_API_KEY and LLM_MODEL"
            )

    def _authorize_sources(self, source_documents: Sequence[Document | DataPolicy]) -> None:
        if not source_documents:
            raise ValueError("at least one source document is required for an LLM call")
        if not self._gate_external_processing:
            return
        for document in source_documents:
            ensure_external_processing_allowed(document, target="llm")

    def complete_json(
        self,
        *,
        system_prompt: str,
        user_payload: dict[str, Any],
        prompt_version: str,
        response_model: type[T],
        source_documents: Sequence[Document | DataPolicy],
        max_retries: int | None = None,
    ) -> LLMCallResult[T]:
        """Call Chat Completions and validate JSON against `response_model`.

        The data gate runs before the model configuration check? Both fail
        closed before any HTTP request. Authorization is checked first so an
        unauthorized document is rejected with `ExternalProcessingDenied` even
        when no provider is configured.
        """

        # Fail closed before any network path is constructed.
        self._authorize_sources(source_documents)
        self._ensure_configured()

        assert self._settings.llm_base_url is not None
        assert self._settings.llm_api_key is not None
        assert self._settings.llm_model is not None
        base_url = self._settings.llm_base_url.rstrip("/")
        endpoint = f"{base_url}/chat/completions"
        api_key = self._settings.llm_api_key.get_secret_value()
        model = self._settings.llm_model
        retries = self._settings.llm_max_retries if max_retries is None else max_retries
        max_attempts = 1 + max(0, retries)

        user_content = json.dumps(user_payload, ensure_ascii=False, sort_keys=True)
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ]
        request_body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": self._settings.llm_temperature,
            "stream": False,
        }
        if self._settings.llm_max_tokens is not None:
            request_body["max_tokens"] = self._settings.llm_max_tokens
        if self._settings.llm_enable_thinking is not None:
            # Optional compatible extension (supported by SiliconFlow and
            # similar gateways). Unset by default so generic providers that
            # reject unknown fields are unaffected.
            request_body["enable_thinking"] = self._settings.llm_enable_thinking
            # vLLM-hosted Qwen3 reads the same switch from chat_template_kwargs.
            request_body["chat_template_kwargs"] = {
                "enable_thinking": self._settings.llm_enable_thinking
            }
        if self._settings.llm_reasoning_effort is not None:
            request_body["reasoning_effort"] = self._settings.llm_reasoning_effort
        input_hash = _sha256(
            _canonical_json(
                {
                    "prompt_version": prompt_version,
                    "system_prompt": system_prompt,
                    "user_payload": user_payload,
                }
            )
        )
        run_id = str(uuid.uuid4())
        started = self._clock()
        call_count = 0
        usage_total = TokenUsage()
        last_error_code = "llm_request_failed"
        last_error_message = "LLM request failed"
        last_output_hash: str | None = None

        for attempt in range(max_attempts):
            call_count += 1
            self.stats.attempts += 1
            self.stats.transport_calls += 1
            try:
                with httpx.Client(
                    timeout=self._settings.llm_timeout_seconds,
                    transport=self._transport,
                ) as client:
                    response = client.post(
                        endpoint,
                        json=request_body,
                        headers={
                            "Authorization": f"Bearer {api_key}",
                            "Content-Type": "application/json",
                            "User-Agent": "TenderMind/0.1",
                            "x-opencode-session": self._session_id,
                        },
                    )
            except httpx.TimeoutException:
                self.stats.transport_failures += 1
                last_error_code = "llm_timeout"
                last_error_message = "LLM request timed out"
            except httpx.HTTPError:
                self.stats.transport_failures += 1
                last_error_code = "llm_transport_error"
                last_error_message = "LLM transport error"
            else:
                if response.status_code >= 400:
                    self.stats.http_failures += 1
                    status = response.status_code
                    last_error_code = f"llm_http_{status}"
                    last_error_message = f"LLM HTTP error status {status}"
                    if status not in RETRYABLE_HTTP_STATUS:
                        break
                else:
                    try:
                        data = response.json()
                        choice = data["choices"][0]
                        content = choice["message"]["content"]
                        if not isinstance(content, str) or not content.strip():
                            raise ValueError("empty message content")
                    except (ValueError, KeyError, IndexError, TypeError):
                        self.stats.json_failures += 1
                        last_error_code = "llm_invalid_response_envelope"
                        last_error_message = "LLM response envelope is malformed"
                    else:
                        usage = data.get("usage") if isinstance(data, dict) else None
                        if isinstance(usage, dict):
                            usage_total = TokenUsage(
                                prompt_tokens=usage_total.prompt_tokens
                                + int(usage.get("prompt_tokens") or 0),
                                completion_tokens=usage_total.completion_tokens
                                + int(usage.get("completion_tokens") or 0),
                                total_tokens=usage_total.total_tokens
                                + int(usage.get("total_tokens") or 0),
                            )
                            if usage_total.total_tokens == 0:
                                usage_total = TokenUsage(
                                    prompt_tokens=usage_total.prompt_tokens,
                                    completion_tokens=usage_total.completion_tokens,
                                    total_tokens=usage_total.prompt_tokens
                                    + usage_total.completion_tokens,
                                )
                        try:
                            parsed_json = json.loads(content)
                            if not isinstance(parsed_json, dict):
                                raise ValueError("JSON response must be an object")
                        except (json.JSONDecodeError, ValueError):
                            self.stats.json_failures += 1
                            last_error_code = "llm_invalid_json"
                            last_error_message = "LLM response content is not a JSON object"
                        else:
                            try:
                                parsed = response_model.model_validate(parsed_json)
                            except ValidationError as exc:
                                self.stats.schema_failures += 1
                                last_error_code = "llm_schema_invalid"
                                last_error_message = "LLM response failed strict schema validation"
                                summary = _safe_validation_summary(exc)
                                if summary:
                                    last_error_message += f" ({summary})"
                            else:
                                last_output_hash = _sha256(
                                    _canonical_json(parsed.model_dump(mode="json"))
                                )
                                latency_ms = max(0, int((self._clock() - started) * 1000))
                                run = ProviderRunMeta(
                                    id=run_id,
                                    provider=self.provider_name,
                                    model=model,
                                    prompt_version=prompt_version,
                                    input_hash=input_hash,
                                    output_hash=last_output_hash,
                                    call_count=call_count,
                                    token_usage=(
                                        usage_total if usage_total.total_tokens > 0 else None
                                    ),
                                    latency_ms=latency_ms,
                                    success=True,
                                )
                                return LLMCallResult(value=parsed, run=run)

            if attempt + 1 < max_attempts:
                self._sleep(min(0.25 * (attempt + 1), 1.0))

        latency_ms = max(0, int((self._clock() - started) * 1000))
        run = ProviderRunMeta(
            id=run_id,
            provider=self.provider_name,
            model=model,
            prompt_version=prompt_version,
            input_hash=input_hash,
            output_hash=last_output_hash,
            call_count=call_count,
            token_usage=usage_total if usage_total.total_tokens > 0 else None,
            latency_ms=latency_ms,
            success=False,
            error_code=last_error_code,
            error_message=last_error_message,
        )
        raise LLMRequestError(last_error_message, run=run)


def secret_is_configured(settings: Settings) -> bool:
    """Small helper used by evaluation scripts without exposing the key."""

    return settings.llm_configured and isinstance(settings.llm_api_key, SecretStr)
