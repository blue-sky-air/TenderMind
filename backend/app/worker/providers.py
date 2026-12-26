"""Resolve real P1-01/P1-02 providers, or explicit demo-only stubs."""

from __future__ import annotations

from collections.abc import Callable, Mapping

from app.core.config import Settings
from app.core.errors import ServiceUnavailableError
from app.ports import AnalysisPort, DocumentParserPort
from app.providers.llm import OpenAICompatibleProvider
from app.schemas.document import DataPolicy, Document
from app.schemas.pipeline import LLM_ROUTE_LOCAL, ParserMode, PipelineSnapshot
from app.services.analysis import AnalysisEngine
from app.services.parsing import build_document_parsing_service
from app.services.retrieval.embedding import EmbeddingProvider
from app.services.retrieval.factory import build_retriever_factory
from app.services.retrieval.reranker import Reranker
from app.worker.contract_stub import StubAnalysisProvider, StubDocumentParser
from app.worker.errors import ProviderNotConfiguredError

ParserResolver = Callable[[Settings], DocumentParserPort]
AnalyzerResolver = Callable[[Settings], AnalysisPort]


def _load_real_document_parser(
    settings: Settings,
    *,
    parser_mode: ParserMode | str | None = None,
) -> DocumentParserPort:
    return build_document_parsing_service(settings, parser_mode=parser_mode)


def _llm_provider_for_route(
    settings: Settings,
    *,
    route_id: str,
) -> OpenAICompatibleProvider:
    if route_id == LLM_ROUTE_LOCAL:
        local_settings = settings.model_copy(
            update={
                "llm_base_url": settings.llm_local_base_url,
                "llm_api_key": settings.llm_local_api_key,
                "llm_model": settings.llm_local_model,
            }
        )
        return OpenAICompatibleProvider(
            local_settings,
            gate_external_processing=False,
        )
    return OpenAICompatibleProvider(settings)


def _load_real_analysis_provider(
    settings: Settings,
    *,
    document_policies: Mapping[str, Document | DataPolicy],
    pipeline_snapshot: PipelineSnapshot | None = None,
    embedder: EmbeddingProvider | None = None,
    reranker: Reranker | None = None,
) -> AnalysisPort:
    route_id = pipeline_snapshot.effective.llm.route_id if pipeline_snapshot else "remote_default"
    if route_id == LLM_ROUTE_LOCAL:
        configured = settings.llm_local_configured
    else:
        configured = settings.llm_configured
    if not configured:
        raise ProviderNotConfiguredError(
            "分析 Provider 未配置：当前流水线 LLM 路由缺少完整端点配置"
        )
    provider = _llm_provider_for_route(settings, route_id=route_id)
    if pipeline_snapshot is None:
        return AnalysisEngine(
            provider,
            document_policies=document_policies,
        )
    retriever_factory = build_retriever_factory(
        pipeline_snapshot.effective,
        settings,
        document_policies=document_policies,
        embedder=embedder,
        reranker=reranker,
    )
    return AnalysisEngine(
        provider,
        document_policies=document_policies,
        retriever_factory=retriever_factory,
        pipeline_snapshot=pipeline_snapshot,
    )


def resolve_document_parser(
    settings: Settings,
    *,
    parser_mode: ParserMode | str | None = None,
) -> DocumentParserPort:
    if settings.demo_mode:
        return StubDocumentParser()
    # Local pdfplumber remains available in real mode; MinerU is constructed
    # only when configured and is still subject to the per-document gate.
    return _load_real_document_parser(settings, parser_mode=parser_mode)


def resolve_analysis_provider(
    settings: Settings,
    *,
    document_policies: Mapping[str, Document | DataPolicy] | None = None,
    pipeline_snapshot: PipelineSnapshot | None = None,
    embedder: EmbeddingProvider | None = None,
    reranker: Reranker | None = None,
) -> AnalysisPort:
    if settings.demo_mode:
        return StubAnalysisProvider()
    snapshot_configured = (
        settings.llm_local_configured
        if pipeline_snapshot is not None
        and pipeline_snapshot.effective.llm.route_id == LLM_ROUTE_LOCAL
        else settings.llm_configured
    )
    if pipeline_snapshot is not None and snapshot_configured:
        return _load_real_analysis_provider(
            settings,
            document_policies=document_policies or {},
            pipeline_snapshot=pipeline_snapshot,
            embedder=embedder,
            reranker=reranker,
        )
    if pipeline_snapshot is None and settings.llm_configured:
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
