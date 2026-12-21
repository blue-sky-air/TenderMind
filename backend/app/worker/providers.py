"""Resolve real P1-01/P1-02 providers, or explicit demo-only stubs."""

from __future__ import annotations

from collections.abc import Callable, Mapping

from app.core.config import Settings
from app.core.errors import ServiceUnavailableError
from app.ports import AnalysisPort, DocumentParserPort
from app.providers.llm import OpenAICompatibleProvider
from app.schemas.document import DataPolicy, Document
from app.services.analysis import AnalysisEngine
from app.services.parsing import build_document_parsing_service
from app.worker.contract_stub import StubAnalysisProvider, StubDocumentParser
from app.worker.errors import ProviderNotConfiguredError

ParserResolver = Callable[[Settings], DocumentParserPort]
AnalyzerResolver = Callable[[Settings], AnalysisPort]


def _load_real_document_parser(settings: Settings) -> DocumentParserPort:
    return build_document_parsing_service(settings)


def _load_real_analysis_provider(
    settings: Settings,
    *,
    document_policies: Mapping[str, Document | DataPolicy],
) -> AnalysisPort:
    if not settings.llm_configured:
        raise ProviderNotConfiguredError(
            "分析 Provider 未配置：DEMO_MODE=false 且 LLM_BASE_URL/LLM_API_KEY/LLM_MODEL 未完整配置"
        )
    return AnalysisEngine(
        OpenAICompatibleProvider(settings),
        document_policies=document_policies,
    )


def resolve_document_parser(settings: Settings) -> DocumentParserPort:
    if settings.demo_mode:
        return StubDocumentParser()
    # Local pdfplumber remains available in real mode; MinerU is constructed
    # only when configured and is still subject to the per-document gate.
    return _load_real_document_parser(settings)


def resolve_analysis_provider(
    settings: Settings,
    *,
    document_policies: Mapping[str, Document | DataPolicy] | None = None,
) -> AnalysisPort:
    if settings.demo_mode:
        return StubAnalysisProvider()
    if settings.llm_configured:
        return _load_real_analysis_provider(
            settings,
            document_policies=document_policies or {},
        )
    raise ProviderNotConfiguredError("分析 Provider 未配置：DEMO_MODE=false 且真实实现未接入")


def ensure_analysis_providers_available(
    settings: Settings,
    *,
    parser_resolver: ParserResolver | None = None,
    analyzer_resolver: AnalyzerResolver | None = None,
) -> None:
    """Fail explicitly before queueing work when real providers are not wired."""

    analyzer_factory = analyzer_resolver or resolve_analysis_provider
    parser_factory = parser_resolver or resolve_document_parser
    try:
        analyzer_factory(settings)
    except ProviderNotConfiguredError as exc:
        raise ServiceUnavailableError(
            "analysis_provider_not_configured",
            str(exc),
        ) from exc
    try:
        parser_factory(settings)
    except ProviderNotConfiguredError as exc:
        raise ServiceUnavailableError(
            "parser_provider_not_configured",
            str(exc),
        ) from exc
