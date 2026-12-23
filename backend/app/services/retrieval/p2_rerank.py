"""Controlled P2-candidate + reranker experiment retriever.

Keeps P2 Scheme A retrieval as the recall stage and only reorders its bounded
candidate pool with a cross-encoder (local or remote). This isolates reranker
contribution; missed evidence outside the P2 pool cannot be recovered.
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from app.schemas.requirement import Requirement
from app.services.analysis.retrieval import (
    EvidenceIndex,
    MaterialRecord,
    RetrievalConfig,
)
from app.services.retrieval.hybrid import HybridCandidate
from app.services.retrieval.reranker import Reranker


@dataclass
class P2RerankTrace:
    total_blocks: int
    excluded_project: int
    p2_candidates: int
    returned: int
    rerank_applied: bool
    rerank_error: str | None
    query_embedding_ms: float = 0.0
    vector_search_ms: float = 0.0
    rerank_ms: float = 0.0
    stage_timing_ms: dict[str, float] = field(default_factory=dict)
    bm25_trace: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_blocks": self.total_blocks,
            "excluded_project": self.excluded_project,
            "material_type_policy": "hard_filter_or_soft_fallback",
            "allowed_material_types": list(
                (self.bm25_trace or {}).get("allowed_material_types", [])
            ),
            "channels_enabled": ["bm25", "structured", "reranker"]
            if self.rerank_applied
            else ["bm25", "structured"],
            "bm25_candidates": self.p2_candidates,
            "vector_candidates": 0,
            "vector_standalone_gated": 0,
            "structured_candidates": 0,
            "fused_candidates": self.p2_candidates,
            "after_context_candidates": self.p2_candidates,
            "after_diversity_candidates": self.p2_candidates,
            "returned": self.returned,
            "strong_terms": list((self.bm25_trace or {}).get("strong_terms", [])),
            "query_token_count": int((self.bm25_trace or {}).get("query_token_count", 0)),
            "top_k": int((self.bm25_trace or {}).get("top_k", self.returned)),
            "vector_error": None,
            "rerank_applied": self.rerank_applied,
            "rerank_error": self.rerank_error,
            "bm25_trace": dict(self.bm25_trace),
            "query_embedding_ms": round(self.query_embedding_ms, 4),
            "vector_search_ms": round(self.vector_search_ms, 4),
            "rerank_ms": round(self.rerank_ms, 4),
            "stage_timing_ms": {
                key: round(value, 4) for key, value in self.stage_timing_ms.items()
            },
        }


class P2RerankerRetriever:
    """P2 Scheme A candidates reordered by an optional reranker."""

    def __init__(
        self,
        records: Sequence[MaterialRecord],
        *,
        reranker: Reranker | None,
        base_policy: RetrievalConfig | None = None,
        top_k: int = 6,
        candidate_pool_k: int = 12,
        min_score: float = 0.05,
        max_passage_chars: int = 1200,
    ) -> None:
        self.records = list(records)
        self.reranker = reranker
        self.config = base_policy or RetrievalConfig.scheme_a_v1()
        self.index = EvidenceIndex(self.records, config=self.config)
        self.top_k = int(top_k)
        self.candidate_pool_k = max(int(candidate_pool_k), int(top_k))
        self.min_score = float(min_score)
        self.max_passage_chars = int(max_passage_chars)

    def search(
        self,
        *,
        project_id: str,
        requirement: Requirement,
        top_k: int | None = None,
    ) -> list[HybridCandidate]:
        candidates, _ = self.search_with_trace(
            project_id=project_id,
            requirement=requirement,
            top_k=top_k,
        )
        return candidates

    def search_with_trace(
        self,
        *,
        project_id: str,
        requirement: Requirement,
        top_k: int | None = None,
    ) -> tuple[list[HybridCandidate], P2RerankTrace]:
        started = time.perf_counter()
        final_top_k = int(top_k or self.top_k)
        p2_started = time.perf_counter()
        p2_candidates, p2_trace = self.index.search_with_trace(
            project_id=project_id,
            requirement=requirement,
            top_k=self.candidate_pool_k,
            min_score=self.min_score,
        )
        p2_ms = (time.perf_counter() - p2_started) * 1000
        p2_trace_dict = p2_trace.to_dict()
        base_candidates: list[HybridCandidate] = []
        for rank, candidate in enumerate(p2_candidates, start=1):
            components = dict(candidate.score_components or {})
            components["p2_rank"] = float(rank)
            components["p2_total"] = float(candidate.score)
            components["total"] = float(candidate.score)
            base_candidates.append(
                HybridCandidate(
                    document_id=candidate.document_id,
                    page_number=candidate.page_number,
                    block_ids=list(candidate.block_ids),
                    source_text=candidate.source_text,
                    score=float(candidate.score),
                    material_type=candidate.material_type,
                    matched_terms=list(candidate.matched_terms),
                    channel_hits=list(candidate.channel_hits) or ["bm25"],
                    score_components=components,
                    anchor_block_id=candidate.anchor_block_id or candidate.block_ids[0],
                    anchor_block_type=candidate.anchor_block_type or "",
                )
            )
        rerank_applied = False
        rerank_error: str | None = None
        rerank_ms = 0.0
        final_candidates = base_candidates
        if self.reranker is not None and base_candidates:
            rerank_started = time.perf_counter()
            query = " ".join(
                [
                    requirement.name,
                    requirement.description,
                    requirement.source.source_text,
                ]
            )
            try:
                passages = [
                    candidate.source_text[: self.max_passage_chars] for candidate in base_candidates
                ]
                scores = self.reranker.score_pairs(query, passages)
                if len(scores) != len(base_candidates):
                    raise ValueError(
                        f"reranker returned {len(scores)} scores for "
                        f"{len(base_candidates)} candidates"
                    )
                reranked: list[tuple[float, int, HybridCandidate]] = []
                for index, (candidate, score) in enumerate(
                    zip(base_candidates, scores, strict=True)
                ):
                    components = dict(candidate.score_components)
                    components["rerank"] = float(score)
                    reranked.append(
                        (
                            float(score),
                            index,
                            HybridCandidate(
                                document_id=candidate.document_id,
                                page_number=candidate.page_number,
                                block_ids=list(candidate.block_ids),
                                source_text=candidate.source_text,
                                score=float(score),
                                material_type=candidate.material_type,
                                matched_terms=list(candidate.matched_terms),
                                channel_hits=list(candidate.channel_hits),
                                score_components=components,
                                anchor_block_id=candidate.anchor_block_id,
                                anchor_block_type=candidate.anchor_block_type,
                            ),
                        )
                    )
                reranked.sort(key=lambda item: (-item[0], item[1]))
                final_candidates = [item[2] for item in reranked]
                rerank_applied = True
            except Exception as exc:
                rerank_error = f"reranker_error: {exc}"
                final_candidates = base_candidates
            rerank_ms = (time.perf_counter() - rerank_started) * 1000
        final_candidates = final_candidates[:final_top_k]
        total_ms = (time.perf_counter() - started) * 1000
        trace = P2RerankTrace(
            total_blocks=int(p2_trace.total_blocks),
            excluded_project=int(p2_trace.excluded_project),
            p2_candidates=len(base_candidates),
            returned=len(final_candidates),
            rerank_applied=rerank_applied,
            rerank_error=rerank_error,
            rerank_ms=rerank_ms,
            stage_timing_ms={
                "p2_retrieve_ms": p2_ms,
                "rerank_ms": rerank_ms,
                "total_ms": total_ms,
            },
            bm25_trace=p2_trace_dict,
        )
        return final_candidates, trace
