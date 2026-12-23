"""Read-only evaluation adapters for the production EvidenceIndex.

``bm25_baseline`` wraps ``EvidenceIndex`` with the frozen P0 policy. The P2
presets select one changed factor at a time (soft strong terms, soft material
type, adjacent context, diversity, structured matching) plus the combined
``bm25_scheme_a`` policy. All presets share the same output contract so traces
and reports are directly comparable across configs.
"""

from __future__ import annotations

import time
from typing import Any

from _common import BACKEND_ROOT, canonical_sha256, sha256_file
from app.schemas.enums import RequirementCategory
from app.schemas.evidence import EvidenceRef
from app.schemas.requirement import Requirement
from app.services.analysis.retrieval import (
    EvidenceIndex,
    MaterialRecord,
    RetrievalConfig,
)

RETRIEVER_NAME = "bm25_baseline"
DEFAULT_TOP_K = 6
DEFAULT_MIN_SCORE = 0.05

RETRIEVER_PRESETS: dict[str, RetrievalConfig] = {
    "bm25_baseline": RetrievalConfig.baseline(),
    "bm25_soft_strong": RetrievalConfig(
        version="p2_soft_strong_v1",
        strong_term_policy="soft",
        strong_term_boost=0.15,
    ),
    "bm25_soft_material_type": RetrievalConfig(
        version="p2_soft_material_type_v1",
        material_type_policy="soft_prior",
        material_type_boost=0.15,
    ),
    "bm25_context_expand": RetrievalConfig(
        version="p2_context_expand_v1",
        expand_adjacent_blocks=1,
    ),
    "bm25_diversity": RetrievalConfig(
        version="p2_diversity_v1",
        diversity_policy="document_block_type",
        diversity_max_per_group=1,
        diversity_backfill=True,
    ),
    "bm25_structured": RetrievalConfig(
        version="p2_structured_v1",
        structured_boost=0.15,
        table_field_boost=0.15,
    ),
    "bm25_scheme_a": RetrievalConfig.scheme_a_v1(),
}
RETRIEVER_NAMES: tuple[str, ...] = tuple(RETRIEVER_PRESETS)


def retrieval_config(
    *,
    top_k: int = DEFAULT_TOP_K,
    min_score: float = DEFAULT_MIN_SCORE,
    retriever_name: str = RETRIEVER_NAME,
    policy: RetrievalConfig | None = None,
) -> dict[str, Any]:
    effective_policy = policy or RetrievalConfig.baseline()
    implementation_path = (
        BACKEND_ROOT / "app" / "services" / "analysis" / "retrieval.py"
    )
    material_type_filter = {
        "hard": "hard_filter_before_bm25",
        "soft_prior": "soft_prior_after_bm25",
        "soft_fallback": "hard_filter_with_soft_fallback",
    }[effective_policy.material_type_policy]
    config = {
        "retriever_name": retriever_name,
        "config_version": effective_policy.version,
        "algorithm": "EvidenceIndex.search_with_trace (BM25Plus)",
        "top_k": top_k,
        "min_score": min_score,
        "allowed_types_policy": "requirement_material_type_rules",
        "strong_term_gate": effective_policy.strong_term_policy == "hard",
        "strong_term_policy": effective_policy.strong_term_policy,
        "strong_term_fallback_coverage": effective_policy.strong_term_fallback_coverage,
        "strong_term_boost": effective_policy.strong_term_boost,
        "facts_summary": "disabled_for_deterministic_offline_baseline",
        "material_type_filter": material_type_filter,
        "material_type_policy": effective_policy.material_type_policy,
        "material_type_boost": effective_policy.material_type_boost,
        "structured_boost": effective_policy.structured_boost,
        "table_field_boost": effective_policy.table_field_boost,
        "max_span_expansion_blocks": effective_policy.expand_adjacent_blocks,
        "expand_adjacent_blocks": effective_policy.expand_adjacent_blocks,
        "diversity_policy": effective_policy.diversity_policy,
        "diversity_max_per_group": effective_policy.diversity_max_per_group,
        "diversity_backfill": effective_policy.diversity_backfill,
        "retrieval_policy_hash": effective_policy.config_hash,
        "implementation_path": "backend/app/services/analysis/retrieval.py",
        "implementation_sha256": sha256_file(implementation_path),
    }
    config["config_hash"] = canonical_sha256(config)
    return config


def build_requirement(query: dict[str, Any]) -> Requirement:
    return Requirement(
        id=query["query_id"],
        project_id=query["project_id"],
        category=RequirementCategory(query["category"]),
        name=query["requirement_name"],
        description=query["requirement_text"],
        mandatory=bool(query["mandatory"]),
        condition=query.get("condition"),
        source=EvidenceRef(
            document_id=query["tender_document_id"],
            page_number=int(query["source_page_number"]),
            block_ids=list(query["source_block_ids"]),
            source_text=query["source_text"],
        ),
        extraction_warnings=["p0_retrieval_evaluation_query"],
    )


class BaselineRetriever:
    def __init__(
        self,
        documents: list[dict[str, Any]],
        parsed_documents: dict[str, Any],
        *,
        top_k: int = DEFAULT_TOP_K,
        min_score: float = DEFAULT_MIN_SCORE,
        retriever_name: str = RETRIEVER_NAME,
        policy: RetrievalConfig | None = None,
    ) -> None:
        if retriever_name not in RETRIEVER_PRESETS:
            raise ValueError(f"unknown retriever preset: {retriever_name}")
        effective_policy = policy or RETRIEVER_PRESETS[retriever_name]
        self.retriever_name = retriever_name
        self.top_k = top_k
        self.min_score = min_score
        self.parsed_documents = parsed_documents
        self.documents_by_id = {doc["document_id"]: doc for doc in documents}
        self.config = retrieval_config(
            top_k=top_k,
            min_score=min_score,
            retriever_name=retriever_name,
            policy=effective_policy,
        )

        records: list[MaterialRecord] = []
        for doc in documents:
            if doc["document_role"] != "enterprise_material":
                continue
            parsed = parsed_documents.get(doc["document_id"])
            if parsed is None:
                continue
            records.append(
                MaterialRecord(
                    project_id=doc["project_id"],
                    document=parsed,
                    facts_summary="",
                )
            )
        self.index = EvidenceIndex(records, config=effective_policy)

    def retrieve(self, query: dict[str, Any]) -> dict[str, Any]:
        requirement = build_requirement(query)
        started = time.perf_counter()
        candidates, trace = self.index.search_with_trace(
            project_id=query["project_id"],
            requirement=requirement,
            top_k=self.top_k,
            min_score=self.min_score,
        )
        latency_ms = round((time.perf_counter() - started) * 1000, 3)
        ranked_candidates = []
        for rank, candidate in enumerate(candidates, start=1):
            candidate_doc = self.documents_by_id.get(candidate.document_id, {})
            score_components = dict(candidate.score_components)
            if not score_components:
                score_components = {"bm25": candidate.score, "total": candidate.score}
            entry: dict[str, Any] = {
                "rank": rank,
                "document_id": candidate.document_id,
                "page_number": candidate.page_number,
                "block_ids": list(candidate.block_ids),
                "material_type": candidate.material_type.value,
                "score": candidate.score,
                "score_components": score_components,
                "matched_terms": list(candidate.matched_terms),
                "channel_hits": list(candidate.channel_hits) or ["bm25"],
                "evidence_group_id": None,
                "filter_trace": [],
                "source_sha256": candidate_doc.get("sha256"),
            }
            if candidate.context_expanded:
                entry["context_expanded"] = True
                entry["anchor_block_id"] = candidate.anchor_block_id
            ranked_candidates.append(entry)
        return {
            "query_id": query["query_id"],
            "retriever_name": self.retriever_name,
            "retrieval_config_hash": self.config["config_hash"],
            "ranked_candidates": ranked_candidates,
            "latency_ms": latency_ms,
            "diagnostics": trace.to_dict(),
        }


def create_retriever(
    retriever_name: str,
    documents: list[dict[str, Any]],
    parsed_documents: dict[str, Any],
    *,
    top_k: int = DEFAULT_TOP_K,
    min_score: float = DEFAULT_MIN_SCORE,
) -> BaselineRetriever:
    if retriever_name not in RETRIEVER_PRESETS:
        raise ValueError(f"unknown retriever preset: {retriever_name}")
    return BaselineRetriever(
        documents,
        parsed_documents,
        top_k=top_k,
        min_score=min_score,
        retriever_name=retriever_name,
        policy=RETRIEVER_PRESETS[retriever_name],
    )
