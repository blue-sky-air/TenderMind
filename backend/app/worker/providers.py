"""Provider resolution and integration wiring for P1-01 / P1-02.

Real parser and analysis implementations are owned by P1-01/P1-02. During
independent P1-03 development these loaders return `None`; the coordinator
should replace `_load_real_document_parser` and `_load_real_analysis_provider`
with the real factories (or pass resolvers into `create_app()` / `Worker`).
"""

from __future__ import annotations

from collections.abc import Callable

from app.core.config import Settings
from app.core.errors import ServiceUnavailableError
from app.ports import AnalysisPort, DocumentParserPort
from app.worker.contract_stub import StubAnalysisProvider, StubDocumentParser
from app.worker.errors import ProviderNotConfiguredError

ParserResolver = Callable[[Settings], DocumentParserPort]
AnalyzerResolver = Callable[[Settings], AnalysisPort]


def _load_real_document_parser(settings: Settings) -> DocumentParserPort | None:
    # Integration point for P1-01 (pdfplumber/MinerU parser implementation).
    return None


def _load_real_analysis_provider(settings: Settings) -> AnalysisPort | None:
    # Integration point for P1-02 (real LLM analysis implementation).
    return None


def resolve_document_parser(settings: Settings) -> DocumentParserPort:
    real = _load_real_document_parser(settings)
    if real is not None:
        return real
    if settings.demo_mode:
        return StubDocumentParser()
    raise ProviderNotConfiguredError("解析 Provider 未配置：DEMO_MODE=false 且真实解析实现未接入")


def resolve_analysis_provider(settings: Settings) -> AnalysisPort:
    real = _load_real_analysis_provider(settings)
    if real is not None:
        return real
    if settings.demo_mode:
        return StubAnalysisProvider()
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
