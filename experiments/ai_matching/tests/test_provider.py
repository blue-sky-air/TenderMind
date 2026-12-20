from __future__ import annotations

import json

import pytest

from src.providers import (
    MockProvider,
    OpenAICompatibleProvider,
    ProviderError,
    build_provider,
    parse_model_json,
)

VALID_CONTENT = json.dumps(
    {
        "requirements": [
            {
                "category": "qualification",
                "mandatory": True,
                "page_number": 1,
                "source_text": "投标人须具有有效的营业执照",
                "source_sentence": "投标人须具有有效的营业执照。",
            }
        ]
    },
    ensure_ascii=False,
)


def envelope(content: str, usage: dict | None = None) -> str:
    return json.dumps(
        {
            "choices": [{"message": {"content": content}}],
            "usage": usage or {"prompt_tokens": 10, "completion_tokens": 5},
        },
        ensure_ascii=False,
    )


def test_parse_model_json_rejects_invalid_json_and_schema_violations():
    with pytest.raises(ProviderError, match="不是合法 JSON"):
        parse_model_json("这不是 JSON")
    with pytest.raises(ProviderError, match="Schema 校验"):
        parse_model_json(json.dumps({"requirements": [{"category": "qualification"}]}))
    with pytest.raises(ProviderError, match="Schema 校验"):
        parse_model_json(
            json.dumps(
                {
                    "requirements": [
                        {
                            "category": "qualification",
                            "mandatory": True,
                            "page_number": 1,
                            "source_text": "模型改写过的原文",
                            "source_sentence": "投标人须具有有效的营业执照。",
                        }
                    ]
                },
                ensure_ascii=False,
            )
        )


def test_parse_model_json_accepts_fenced_valid_json():
    parsed = parse_model_json("```json\n" + VALID_CONTENT + "\n```")
    assert len(parsed.requirements) == 1
    assert parsed.requirements[0].page_number == 1


def test_openai_provider_requires_key_without_printing_secrets():
    with pytest.raises(ProviderError, match="AI_MATCHING_API_KEY"):
        OpenAICompatibleProvider(env={})
    with pytest.raises(ProviderError, match="AI_MATCHING_MODEL"):
        OpenAICompatibleProvider(env={"AI_MATCHING_API_KEY": "secret-test-key"})


def test_openai_provider_success_records_usage_and_never_returns_key(tender):
    captured: dict = {}

    def fake_transport(url, headers, body, timeout):
        captured.update(url=url, headers=headers, body=body, timeout=timeout)
        return envelope(VALID_CONTENT)

    provider = OpenAICompatibleProvider(
        env={
            "AI_MATCHING_API_KEY": "secret-test-key",
            "AI_MATCHING_BASE_URL": "https://example.invalid/v1",
            "AI_MATCHING_MODEL": "test-model",
            "AI_MATCHING_TIMEOUT": "12",
            "AI_MATCHING_MAX_RETRIES": "1",
        },
        transport=fake_transport,
        sleep_fn=lambda _: None,
    )
    result = provider.extract_requirements(tender)
    assert result.provider == "openai_compatible"
    assert result.prompt_version == "extract_requirements_v1"
    assert result.meta["real_model_called"] is True
    assert result.meta["model"] == "test-model"
    assert result.meta["call_count"] == 1
    assert result.meta["token_usage"]["prompt_tokens"] == 10
    assert captured["url"] == "https://example.invalid/v1/chat/completions"
    assert captured["headers"]["Authorization"].startswith("Bearer ")
    assert captured["timeout"] == 12.0
    assert "secret-test-key" not in json.dumps(result.meta, ensure_ascii=False)


def test_openai_provider_retries_invalid_model_output_then_succeeds(tender):
    responses = [envelope("not json"), envelope(VALID_CONTENT)]
    calls = {"count": 0}

    def fake_transport(url, headers, body, timeout):
        calls["count"] += 1
        return responses[calls["count"] - 1]

    provider = OpenAICompatibleProvider(
        env={
            "AI_MATCHING_API_KEY": "secret-test-key",
            "AI_MATCHING_MODEL": "test-model",
            "AI_MATCHING_MAX_RETRIES": "2",
        },
        transport=fake_transport,
        sleep_fn=lambda _: None,
    )
    result = provider.extract_requirements(tender)
    assert calls["count"] == 2
    assert result.meta["call_count"] == 2


def test_openai_provider_fails_after_bounded_retries_and_hides_key(tender):
    calls = {"count": 0}

    def fake_transport(url, headers, body, timeout):
        calls["count"] += 1
        raise TimeoutError("timed out")

    provider = OpenAICompatibleProvider(
        env={
            "AI_MATCHING_API_KEY": "secret-test-key",
            "AI_MATCHING_MODEL": "test-model",
            "AI_MATCHING_TIMEOUT": "5",
            "AI_MATCHING_MAX_RETRIES": "2",
        },
        transport=fake_transport,
        sleep_fn=lambda _: None,
    )
    with pytest.raises(ProviderError) as exc_info:
        provider.extract_requirements(tender)
    assert calls["count"] == 3  # 1 initial + 2 retries
    message = str(exc_info.value)
    assert "共尝试 3 次" in message
    assert "secret-test-key" not in message


def test_build_provider_defaults_to_mock_and_rejects_unknown(tmp_path, monkeypatch):
    assert isinstance(build_provider("mock"), MockProvider)
    monkeypatch.delenv("AI_MATCHING_PROVIDER", raising=False)
    monkeypatch.delenv("AI_MATCHING_API_KEY", raising=False)
    assert isinstance(build_provider(None), MockProvider)
    with pytest.raises(ProviderError, match="未知 provider"):
        build_provider("unknown-provider")
