"""Build the production retriever selected by a pipeline snapshot.

The engine depends only on a small ``search_with_trace`` protocol returning
the canonical ``RetrievedCandidate`` type.  This module adapts the BM25,
BM25+rerank, and Hybrid retrievers to that protocol and constructs the
embedding/reranker providers named by the effective pipeline configuration.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from app.core.config import Settings
from app.core.policy import ensure_external_processing_allowed
from app.schemas.document import DataPolicy, Document
from app.schemas.pipeline import (
    ModuleRoute,
    PipelineConfig,
    RetrieverKind,
)
from app.schemas.requirement import Requirement
from app.services.analysis.retrieval import (
    EvidenceIndex,
    MaterialRecord,
    RetrievalConfig,
    RetrievedCandidate,
)
from app.services.retrieval.embedding import EmbeddingProvider, LocalQwenEmbeddingProvider
from app.services.retrieval.hybrid import (
    HybridCandidate,
    HybridEvidenceRetriever,
    HybridRetrievalConfig,
)
from app.services.retrieval.p2_rerank import P2RerankerRetriever
from app.services.retrieval.qwen_reranker import LocalQwen3Reranker
from app.services.retrieval.remote_providers import (
    create_remote_embedding_provider,
    create_remote_reranker,
)
from app.services.retrieval.reranker import Reranker

RetrieverFactory = Callable[[Sequence[MaterialRecord]], "UnifiedEvidenceRetriever"]


def _to_retrieved_candidate(candidate: HybridCandidate) -> RetrievedCandidate:
    return RetrievedCandidate(
        document_id=candidate.document_id,
        page_number=candidate.page_number,
        block_ids=list(candidate.block_ids),
        source_text=candidate.source_text,
        score=float(candidate.score),
        material_type=candidate.material_type,
        matched_terms=list(candidate.matched_terms),
        channel_hits=tuple(candidate.channel_hits),
        score_components=dict(candidate.score_components),
        anchor_block_id=candidate.anchor_block_id,
        anchor_block_type=candidate.anchor_block_type or None,
        context_expanded=len(candidate.block_ids) > 1,
    )


class UnifiedEvidenceRetriever:
    """Engine-facing adapter over BM25 / BM25+rerank / Hybrid implementations."""

    def __init__(
        self,
        records: Sequence[MaterialRecord],
        *,
        config: PipelineConfig,
        embedder: EmbeddingProvider | None = None,
        reranker: Reranker | None = None,
        precomputed_embeddings: dict[tuple[str, str], Sequence[float]] | None = None,
    ) -> None:
        self.pipeline_config = config
        self.base_retrieval_config = RetrievalConfig.scheme_a_v1()
        params = config.retrieval_params
        self._delegate: Any
        if config.retriever is RetrieverKind.hybrid:
            hybrid_config = HybridRetrievalConfig(
                top_k=params.top_k,
                candidate_pool_k=params.candidate_pool_k,
                rrf_k=params.rrf_k,
                bm25_weight=params.bm25_weight,
                vector_weight=params.vector_weight,
                structured_weight=params.structured_weight,
                material_type_policy=params.material_type_policy,  # type: ignore[arg-type]
                material_type_prior_weight=params.material_type_prior_weight,
                min_bm25_score=params.min_bm25_score,
                vector_min_score=params.vector_min_score,
                vector_standalone_min_score=params.vector_standalone_min_score,
                context_window_blocks=params.context_window_blocks,
                max_candidates_per_document=params.max_candidates_per_document,
                max_candidates_per_document_block_type=(
                    params.max_candidates_per_document_block_type
                ),
                rerank_pool_k=params.rerank_pool_k,
                rerank_mode=params.rerank_mode,
                rerank_blend_alpha=params.rerank_blend_alpha,
                max_passage_chars=params.max_passage_chars,
            )
            self._delegate = HybridEvidenceRetriever(
                records,
                embedder=embedder,
                reranker=reranker,
                config=hybrid_config,
                precomputed_embeddings=precomputed_embeddings,
                base_retrieval_config=self.base_retrieval_config,
            )
        elif reranker is not None:
            self._delegate = P2RerankerRetriever(
                records,
                reranker=reranker,
                base_policy=self.base_retrieval_config,
                top_k=params.top_k,
                candidate_pool_k=params.rerank_pool_k,
                min_score=params.min_bm25_score,
                max_passage_chars=params.max_passage_chars,
            )
        else:
            self._delegate = EvidenceIndex(records, config=self.base_retrieval_config)

    def search_with_trace(
        self,
        *,
        project_id: str,
        requirement: Requirement,
        top_k: int = 6,
        min_score: float = 0.05,
    ) -> tuple[list[RetrievedCandidate], Any]:
        if isinstance(self._delegate, EvidenceIndex):
            return self._delegate.search_with_trace(
                project_id=project_id,
                requirement=requirement,
                top_k=top_k,
                min_score=min_score,
            )
        candidates, trace = self._delegate.search_with_trace(
            project_id=project_id,
            requirement=requirement,
            top_k=top_k,
        )
        return [_to_retrieved_candidate(candidate) for candidate in candidates], trace

    def search(
        self,
        *,
        project_id: str,
        requirement: Requirement,
        top_k: int = 6,
        min_score: float = 0.05,
    ) -> list[RetrievedCandidate]:
        candidates, _trace = self.search_with_trace(
            project_id=project_id,
            requirement=requirement,
            top_k=top_k,
            min_score=min_score,
        )
        return candidates


def _gate_remote_targets(
    config: PipelineConfig,
    document_policies: Mapping[str, Document | DataPolicy] | None,
) -> None:
    if not document_policies:
        return
    if config.embedding.route is ModuleRoute.remote:
        for policy in document_policies.values():
            ensure_external_processing_allowed(policy, target="embedding")
    if config.reranker.route is ModuleRoute.remote:
        for policy in document_policies.values():
            ensure_external_processing_allowed(policy, target="reranker")


def build_embedder(
    config: PipelineConfig,
    settings: Settings,
    *,
    override: EmbeddingProvider | None = None,
) -> EmbeddingProvider | None:
    if override is not None:
        return override
    route = config.embedding
    if route.route is ModuleRoute.none:
        return None
    if route.route is ModuleRoute.remote:
        return create_remote_embedding_provider(
            settings,
            model_id=route.model_id or None,
            dimensions=route.dimensions,
            batch_size=route.batch_size,
            query_instruction=route.query_instruction,
        )
    return LocalQwenEmbeddingProvider(
        model_id=route.model_id or "Qwen/Qwen3-Embedding-0.6B",
        revision=route.revision,
        max_length=route.max_length,
        batch_size=route.batch_size,
        query_instruction=route.query_instruction,
    )


def build_reranker(
    config: PipelineConfig,
    settings: Settings,
    *,
    override: Reranker | None = None,
) -> Reranker | None:
    if override is not None:
        return override
    route = config.reranker
    if route.route is ModuleRoute.none:
        return None
    if route.route is ModuleRoute.remote:
        return create_remote_reranker(
            settings,
            model_id=route.model_id or None,
            instruction=route.instruction or None,
            max_documents_per_request=route.batch_size,
        )
    return LocalQwen3Reranker(
        model_id=route.model_id or "Qwen/Qwen3-Reranker-0.6B",
        revision=route.revision,
        max_length=route.max_length,
        batch_size=route.batch_size,
        instruction=route.instruction,
    )


def build_retriever_factory(
    config: PipelineConfig,
    settings: Settings,
    *,
    document_policies: Mapping[str, Document | DataPolicy] | None = None,
    embedder: EmbeddingProvider | None = None,
    reranker: Reranker | None = None,
) -> RetrieverFactory:
    """Return a records→retriever factory bound to one pipeline snapshot."""
    _gate_remote_targets(config, document_policies)
    resolved_embedder = build_embedder(config, settings, override=embedder)
    resolved_reranker = build_reranker(config, settings, override=reranker)

    def factory(records: Sequence[MaterialRecord]) -> UnifiedEvidenceRetriever:
        return UnifiedEvidenceRetriever(
            records,
            config=config,
            embedder=resolved_embedder,
            reranker=resolved_reranker,
        )

    return factory
