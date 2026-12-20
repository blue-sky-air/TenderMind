"""Extraction providers: deterministic MockProvider and optional OpenAI-compatible client.

No API key is ever printed, logged or committed. If no model configuration is
present the pipeline uses MockProvider (labelled provider="mock") which does not
call any model and must not be reported as model performance.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from pydantic import ValidationError

from .extract import extract_outputs
from .schemas import LLMRequirementOutput, LLMExtractionResponse

PROMPT_DIR = Path(__file__).resolve().parent.parent / "prompts"
CODE_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*|\s*```\s*$")


class ProviderError(RuntimeError):
    """Provider failure, including invalid model output. Never contains API keys."""


@dataclass
class ExtractionResult:
    provider: str
    provider_detail: str
    prompt_version: str
    outputs: list[LLMRequirementOutput]
    meta: dict[str, Any] = field(default_factory=dict)


def load_prompt(filename: str) -> tuple[str, str]:
    """Load a versioned prompt file and return (template, prompt_version)."""
    path = PROMPT_DIR / filename
    text = path.read_text(encoding="utf-8")
    first_line = text.splitlines()[0] if text else ""
    match = re.match(r"#\s*prompt_version:\s*(\S+)", first_line)
    if not match:
        raise ProviderError(f"prompt file {filename} is missing '# prompt_version:' header")
    return text, match.group(1)


def parse_model_json(content: str) -> LLMExtractionResponse:
    """Parse and strictly validate model JSON; raises ProviderError on failure."""
    cleaned = CODE_FENCE_RE.sub("", content.strip())
    try:
        raw = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ProviderError(f"模型输出不是合法 JSON：{exc.msg}") from exc
    if not isinstance(raw, dict):
        raise ProviderError("模型输出顶层必须是 JSON 对象")
    try:
        return LLMExtractionResponse.model_validate(raw)
    except ValidationError as exc:
        raise ProviderError(f"模型输出未通过 Schema 校验：{exc.error_count()} 处错误") from exc


class MockProvider:
    """Deterministic offline heuristic provider. Does not call any model."""

    name = "mock"
    detail = "deterministic_heuristic_mock"

    def extract_requirements(self, tender: dict[str, Any]) -> ExtractionResult:
        _, prompt_version = load_prompt("extract_requirements_v1.txt")
        _, match_prompt_version = load_prompt("match_evidence_v1.txt")
        outputs = extract_outputs(tender)
        # Validate mock outputs through the same schema used for real models.
        LLMExtractionResponse(requirements=outputs)
        return ExtractionResult(
            provider=self.name,
            provider_detail=self.detail,
            prompt_version=prompt_version,
            outputs=outputs,
            meta={
                "mode": "mock",
                "real_model_called": False,
                "match_prompt_version_recorded": match_prompt_version,
                "call_count": 0,
                "token_usage": None,
                "cost": None,
                "note": "确定性启发式 Mock，不是 LLM 输出，不代表模型实测。",
            },
        )


def _default_transport(
    url: str, headers: dict[str, str], body: dict[str, Any], timeout: float
) -> str:
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read().decode("utf-8")


class OpenAICompatibleProvider:
    """Optional OpenAI-compatible chat completions caller.

    Configured only through environment variables:
      AI_MATCHING_API_KEY / OPENAI_API_KEY
      AI_MATCHING_BASE_URL (default https://api.openai.com/v1)
      AI_MATCHING_MODEL
      AI_MATCHING_TIMEOUT (seconds, default 30)
      AI_MATCHING_MAX_RETRIES (additional retries after first attempt, default 2)
    """

    name = "openai_compatible"

    def __init__(
        self,
        env: dict[str, str] | None = None,
        transport: Callable[[str, dict[str, str], dict[str, Any], float], str] | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        source = env if env is not None else os.environ
        self._api_key = source.get("AI_MATCHING_API_KEY") or source.get("OPENAI_API_KEY")
        if not self._api_key:
            raise ProviderError(
                "未配置 AI_MATCHING_API_KEY（或 OPENAI_API_KEY），无法调用真实模型；"
                "请使用 MockProvider 或补充环境变量。"
            )
        self._base_url = source.get("AI_MATCHING_BASE_URL", "https://api.openai.com/v1").rstrip("/")
        self._model = source.get("AI_MATCHING_MODEL")
        if not self._model:
            raise ProviderError("未配置 AI_MATCHING_MODEL，无法调用真实模型。")
        self._timeout = float(source.get("AI_MATCHING_TIMEOUT", "30"))
        self._max_retries = max(0, int(source.get("AI_MATCHING_MAX_RETRIES", "2")))
        self._transport = transport or _default_transport
        self._sleep = sleep_fn
        self.detail = f"openai_compatible:{self._model}"

    def extract_requirements(self, tender: dict[str, Any]) -> ExtractionResult:
        prompt_template, prompt_version = load_prompt("extract_requirements_v1.txt")
        pages_json = json.dumps(tender["pages"], ensure_ascii=False, indent=2)
        prompt = prompt_template.replace("{pages_json}", pages_json)
        url = f"{self._base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        body = {
            "model": self._model,
            "temperature": 0,
            "messages": [
                {
                    "role": "system",
                    "content": "只输出符合要求的 JSON，不要输出 Markdown 或解释文字。",
                },
                {"role": "user", "content": prompt},
            ],
        }
        errors: list[dict[str, Any]] = []
        attempts = 0
        max_attempts = self._max_retries + 1
        for attempt in range(1, max_attempts + 1):
            attempts = attempt
            try:
                raw_response = self._transport(url, headers, body, self._timeout)
                envelope = json.loads(raw_response)
                content = envelope["choices"][0]["message"]["content"]
                if not isinstance(content, str):
                    raise ProviderError("模型响应缺少字符串 content")
                usage = envelope.get("usage")
                parsed = parse_model_json(content)
                return ExtractionResult(
                    provider=self.name,
                    provider_detail=self.detail,
                    prompt_version=prompt_version,
                    outputs=parsed.requirements,
                    meta={
                        "mode": "real_model_api",
                        "real_model_called": True,
                        "model": self._model,
                        "call_count": attempts,
                        "token_usage": usage,
                        "cost": None,
                        "note": "cost 未估算：本次未接入计费数据；请按供应商账单补充。",
                    },
                )
            except (
                urllib.error.URLError,
                TimeoutError,
                json.JSONDecodeError,
                KeyError,
                IndexError,
                TypeError,
                ProviderError,
            ) as exc:
                # Scrub nothing secret is included: only error class/message.
                errors.append({"attempt": attempt, "error_type": type(exc).__name__, "message": str(exc)})
                if attempt < max_attempts:
                    self._sleep(min(0.5 * attempt, 2.0))
        summary = errors[-1]["message"] if errors else "unknown error"
        raise ProviderError(
            f"真实模型调用失败（共尝试 {attempts} 次，每次超时 {self._timeout:g}s）：{summary}"
        ) from None


def build_provider(provider_name: str | None = None) -> MockProvider | OpenAICompatibleProvider:
    name = (provider_name or os.environ.get("AI_MATCHING_PROVIDER") or "mock").strip().lower()
    if name in ("mock", "offline"):
        return MockProvider()
    if name in ("openai_compatible", "openai", "real"):
        return OpenAICompatibleProvider()
    raise ProviderError(f"未知 provider: {name}（支持 mock / openai_compatible）")
