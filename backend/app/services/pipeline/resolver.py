"""Resolve a selected pipeline config into an effective, runnable snapshot.

Resolution is a pure function of (selected config, per-document consent,
provider availability).  Consent or availability gaps either block the run
(policy ``block``) or trigger whole-project downgrades (policy
``auto_downgrade``); every substitution is recorded on the snapshot.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.policy_targets import EXTERNAL_TARGETS
from app.schemas.document import Document, ExternalTargets
from app.schemas.pipeline import (
    LLM_ROUTE_LOCAL,
    LOCAL_RERANKER_REVISION,
    QWEN_RERANK_INSTRUCTION,
    ConsentConflictPolicy,
    EmbeddingConfig,
    ModuleRoute,
    ParserMode,
    PipelineBlocker,
    PipelineConfig,
    PipelineDowngrade,
    PipelineSnapshot,
    ProviderDescriptor,
    RerankerConfig,
    RetrieverKind,
    matching_preset_id,
    preset_pipeline_config,
)


@dataclass(frozen=True)
class DocumentConsent:
    document_id: str
    targets: ExternalTargets


@dataclass(frozen=True)
class LLMRouteAvailability:
    available: bool
    is_local_endpoint: bool = False
    tested: bool = True


@dataclass(frozen=True)
class ProviderAvailability:
    mineru_configured: bool = False
    remote_embedding_configured: bool = False
    remote_reranker_configured: bool = False
    local_embedding_available: bool = False
    local_reranker_available: bool = False
    llm_routes: dict[str, LLMRouteAvailability] = field(default_factory=dict)


@dataclass
class PipelineResolution:
    effective: PipelineConfig | None
    snapshot: PipelineSnapshot | None
    blockers: list[PipelineBlocker] = field(default_factory=list)
    downgrades: list[PipelineDowngrade] = field(default_factory=list)


def consent_from_document(document: Document) -> DocumentConsent:
    return DocumentConsent(document_id=document.id, targets=document.external_targets)


def required_external_targets(
    config: PipelineConfig,
    availability: ProviderAvailability,
) -> list[str]:
    targets: list[str] = []
    if config.parser_mode is not ParserMode.local_only:
        targets.append("mineru")
    if config.embedding.route is ModuleRoute.remote:
        targets.append("embedding")
    if config.reranker.route is ModuleRoute.remote:
        targets.append("reranker")
    route = availability.llm_routes.get(config.llm.route_id)
    if route is None or not route.is_local_endpoint:
        targets.append("llm")
    return [target for target in EXTERNAL_TARGETS if target in targets]


def _consent_blockers(
    config: PipelineConfig,
    documents: list[DocumentConsent],
    availability: ProviderAvailability,
) -> list[PipelineBlocker]:
    blockers: list[PipelineBlocker] = []
    for target in required_external_targets(config, availability):
        module = target
        for document in documents:
            if not document.targets.allows(target):
                blockers.append(
                    PipelineBlocker(
                        module=module,
                        target=target,
                        document_id=document.document_id,
                        reason_code="external_consent_denied",
                        message=(f"文档 {document.document_id} 未授权外部处理目标 {target}"),
                    )
                )
    return blockers


def _availability_blockers(
    config: PipelineConfig,
    availability: ProviderAvailability,
) -> list[PipelineBlocker]:
    blockers: list[PipelineBlocker] = []
    if config.parser_mode is not ParserMode.local_only and not availability.mineru_configured:
        blockers.append(
            PipelineBlocker(
                module="parser",
                target="mineru",
                reason_code="provider_unavailable",
                message="远程解析（MinerU）未配置或未启用",
            )
        )
    if (
        config.embedding.route is ModuleRoute.remote
        and not availability.remote_embedding_configured
    ):
        blockers.append(
            PipelineBlocker(
                module="embedding",
                target="embedding",
                reason_code="provider_unavailable",
                message="远程 Embedding 未配置或未启用",
            )
        )
    if config.embedding.route is ModuleRoute.local and not availability.local_embedding_available:
        blockers.append(
            PipelineBlocker(
                module="embedding",
                reason_code="provider_unavailable",
                message="本地 Embedding 模型快照不可用",
            )
        )
    if config.reranker.route is ModuleRoute.remote and not availability.remote_reranker_configured:
        blockers.append(
            PipelineBlocker(
                module="reranker",
                target="reranker",
                reason_code="provider_unavailable",
                message="远程 Reranker 未配置或未启用",
            )
        )
    if config.reranker.route is ModuleRoute.local and not availability.local_reranker_available:
        blockers.append(
            PipelineBlocker(
                module="reranker",
                reason_code="provider_unavailable",
                message="本地 Reranker 模型快照不可用",
            )
        )
    route = availability.llm_routes.get(config.llm.route_id)
    if route is None or not route.available:
        blockers.append(
            PipelineBlocker(
                module="llm",
                target=None if route and route.is_local_endpoint else "llm",
                reason_code="provider_unavailable",
                message=f"LLM 路由 {config.llm.route_id} 未配置或不可用",
            )
        )
    elif route.is_local_endpoint and not route.tested:
        blockers.append(
            PipelineBlocker(
                module="llm",
                reason_code="route_not_tested",
                message=f"本地 LLM 路由 {config.llm.route_id} 尚未完成测试验证",
            )
        )
    return blockers


def _module_has_issue(module: str, blockers: list[PipelineBlocker]) -> list[PipelineBlocker]:
    return [blocker for blocker in blockers if blocker.module == module]


def _downgrade_embedding(
    effective: PipelineConfig,
    availability: ProviderAvailability,
    downgrades: list[PipelineDowngrade],
    blockers: list[PipelineBlocker],
) -> None:
    if availability.local_embedding_available:
        effective.embedding = EmbeddingConfig(
            route=ModuleRoute.local,
            model_id="Qwen/Qwen3-Embedding-0.6B",
            revision="97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3",
            query_instruction=effective.embedding.query_instruction,
            max_length=effective.embedding.max_length,
            batch_size=16,
        )
        downgrades.append(
            PipelineDowngrade(
                module="embedding",
                from_value="remote",
                to_value="local",
                reason_code=blockers[0].reason_code,
                document_ids=sorted({b.document_id for b in blockers if b.document_id}),
            )
        )
    else:
        effective.embedding = EmbeddingConfig(route=ModuleRoute.none)
        downgrades.append(
            PipelineDowngrade(
                module="embedding",
                from_value="remote" if blockers[0].target == "embedding" else "local",
                to_value="none",
                reason_code=blockers[0].reason_code,
                document_ids=sorted({b.document_id for b in blockers if b.document_id}),
            )
        )
        if effective.retriever is RetrieverKind.hybrid:
            effective.retriever = RetrieverKind.bm25_scheme_a
            downgrades.append(
                PipelineDowngrade(
                    module="retriever",
                    from_value="hybrid",
                    to_value="bm25_scheme_a",
                    reason_code="embedding_unavailable",
                )
            )


def _downgrade_reranker(
    effective: PipelineConfig,
    availability: ProviderAvailability,
    downgrades: list[PipelineDowngrade],
    blockers: list[PipelineBlocker],
) -> None:
    if availability.local_reranker_available:
        effective.reranker = RerankerConfig(
            route=ModuleRoute.local,
            model_id="Qwen/Qwen3-Reranker-0.6B",
            revision=LOCAL_RERANKER_REVISION,
            instruction=QWEN_RERANK_INSTRUCTION,
            max_length=effective.reranker.max_length,
            batch_size=8,
        )
        downgrades.append(
            PipelineDowngrade(
                module="reranker",
                from_value="remote",
                to_value="local",
                reason_code=blockers[0].reason_code,
                document_ids=sorted({b.document_id for b in blockers if b.document_id}),
            )
        )
    else:
        effective.reranker = RerankerConfig(route=ModuleRoute.none)
        downgrades.append(
            PipelineDowngrade(
                module="reranker",
                from_value="remote" if blockers[0].target == "reranker" else "local",
                to_value="none",
                reason_code=blockers[0].reason_code,
                document_ids=sorted({b.document_id for b in blockers if b.document_id}),
            )
        )


def _provider_descriptors(
    effective: PipelineConfig,
    availability: ProviderAvailability,
) -> list[ProviderDescriptor]:
    descriptors: list[ProviderDescriptor] = []
    if effective.parser_mode is ParserMode.local_only:
        descriptors.append(
            ProviderDescriptor(module="parser", provider="pdfplumber", route="local")
        )
    else:
        descriptors.append(ProviderDescriptor(module="parser", provider="mineru", route="remote"))
    if effective.embedding.route is ModuleRoute.local:
        descriptors.append(
            ProviderDescriptor(
                module="embedding",
                provider="local_transformers",
                route="local",
                model_id=effective.embedding.model_id,
                dimensions=effective.embedding.dimensions,
                revision=effective.embedding.revision,
            )
        )
    elif effective.embedding.route is ModuleRoute.remote:
        descriptors.append(
            ProviderDescriptor(
                module="embedding",
                provider="siliconflow_remote",
                route="remote",
                model_id=effective.embedding.model_id,
                dimensions=effective.embedding.dimensions,
                revision=effective.embedding.revision,
            )
        )
    if effective.reranker.route is ModuleRoute.local:
        descriptors.append(
            ProviderDescriptor(
                module="reranker",
                provider="local_qwen3",
                route="local",
                model_id=effective.reranker.model_id,
                revision=effective.reranker.revision,
            )
        )
    elif effective.reranker.route is ModuleRoute.remote:
        descriptors.append(
            ProviderDescriptor(
                module="reranker",
                provider="siliconflow_remote",
                route="remote",
                model_id=effective.reranker.model_id,
                revision=effective.reranker.revision,
            )
        )
    route = availability.llm_routes.get(effective.llm.route_id)
    descriptors.append(
        ProviderDescriptor(
            module="llm",
            provider="local_endpoint" if route and route.is_local_endpoint else "openai_compatible",
            route="local" if route and route.is_local_endpoint else "remote",
            model_id=effective.llm.route_id,
        )
    )
    return descriptors


def resolve_pipeline(
    selected: PipelineConfig,
    documents: list[DocumentConsent],
    availability: ProviderAvailability,
    *,
    policy_override: ConsentConflictPolicy | None = None,
) -> PipelineResolution:
    """Resolve ``selected`` into an effective config, or block with reasons."""
    policy = policy_override or selected.consent_conflict_policy
    effective = selected.model_copy(deep=True)
    effective.consent_conflict_policy = policy
    downgrades: list[PipelineDowngrade] = []

    blockers = _consent_blockers(effective, documents, availability) + _availability_blockers(
        effective, availability
    )
    if blockers and policy is ConsentConflictPolicy.auto_downgrade:
        # Parser: any MinerU issue -> local only (whole project).
        parser_issues = _module_has_issue("parser", blockers)
        if parser_issues and effective.parser_mode is not ParserMode.local_only:
            effective.parser_mode = ParserMode.local_only
            downgrades.append(
                PipelineDowngrade(
                    module="parser",
                    from_value="auto_or_forced_remote",
                    to_value="local_only",
                    reason_code=parser_issues[0].reason_code,
                    document_ids=sorted({b.document_id for b in parser_issues if b.document_id}),
                )
            )
        # Embedding / reranker: remote -> local -> none; local -> none.
        embedding_issues = _module_has_issue("embedding", blockers)
        if embedding_issues and effective.embedding.route is not ModuleRoute.none:
            _downgrade_embedding(effective, availability, downgrades, embedding_issues)
        elif embedding_issues and effective.retriever is RetrieverKind.hybrid:
            effective.retriever = RetrieverKind.bm25_scheme_a
            downgrades.append(
                PipelineDowngrade(
                    module="retriever",
                    from_value="hybrid",
                    to_value="bm25_scheme_a",
                    reason_code=embedding_issues[0].reason_code,
                )
            )
        reranker_issues = _module_has_issue("reranker", blockers)
        if reranker_issues and effective.reranker.route is not ModuleRoute.none:
            _downgrade_reranker(effective, availability, downgrades, reranker_issues)
        # LLM: only a tested local route can substitute; otherwise stays blocked.
        llm_issues = _module_has_issue("llm", blockers)
        if llm_issues and effective.llm.route_id != LLM_ROUTE_LOCAL:
            local_route = availability.llm_routes.get(LLM_ROUTE_LOCAL)
            if local_route is not None and local_route.available and local_route.tested:
                effective.llm.route_id = LLM_ROUTE_LOCAL
                downgrades.append(
                    PipelineDowngrade(
                        module="llm",
                        from_value="remote_default",
                        to_value="local_default",
                        reason_code=llm_issues[0].reason_code,
                        document_ids=sorted({b.document_id for b in llm_issues if b.document_id}),
                    )
                )
        blockers = _consent_blockers(effective, documents, availability) + _availability_blockers(
            effective, availability
        )

    if blockers:
        return PipelineResolution(
            effective=None, snapshot=None, blockers=blockers, downgrades=downgrades
        )

    snapshot = PipelineSnapshot(
        preset_id=matching_preset_id(effective),
        customized=matching_preset_id(effective) is None,
        selected=selected.model_copy(deep=True),
        effective=effective,
        selected_config_hash=selected.config_hash(),
        effective_config_hash=effective.config_hash(),
        downgrades=downgrades,
        outbound_targets=required_external_targets(effective, availability),
        providers=_provider_descriptors(effective, availability),
    )
    return PipelineResolution(effective=effective, snapshot=snapshot, downgrades=downgrades)


__all__ = [
    "DocumentConsent",
    "LLMRouteAvailability",
    "PipelineResolution",
    "ProviderAvailability",
    "consent_from_document",
    "preset_pipeline_config",
    "required_external_targets",
    "resolve_pipeline",
]
