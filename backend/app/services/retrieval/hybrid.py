"""Effect-first hybrid retriever prototype (Scheme B).

Pipeline stages are kept explicit and independently observable:

1. Project-scoped block corpus with optional material-type hard filter or soft
   prior (default soft prior avoids turning an incorrect material-type label
   into a zero-recall outcome).
2. Three recall channels: existing BM25 (``EvidenceIndex``), local Chinese
   embedding vector search, and deterministic structured exact/numeric matching.
3. Reciprocal Rank Fusion (RRF) with channel weights, then same-page context
   expansion, deduplication and per-document diversity control.
4. Optional cross-encoder reranker over the bounded candidate pool. Any
   embedding/reranker error falls back to the remaining channels/fusion order.
5. Candidates keep original document/page/block IDs so the existing evidence
   citation verification contract remains unchanged.
"""

from __future__ import annotations

import re
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from typing import Any, Protocol

from app.schemas.enums import MaterialType
from app.schemas.requirement import Requirement
from app.services.analysis.retrieval import (
    EvidenceIndex,
    MaterialRecord,
    RetrievalConfig,
    _strong_terms,
    allowed_material_types,
    compact_text,
    tokenize,
)
from app.services.retrieval.embedding import EmbeddingProvider
from app.services.retrieval.reranker import Reranker
from app.services.retrieval.vector_index import (
    InMemoryVectorIndex,
    VectorIndex,
    VectorRecord,
)

_TOKEN_RE = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")
_CHANNEL_ORDER = ("bm25", "vector", "structured")


class VectorIndexFactory(Protocol):
    def __call__(self, records: list[VectorRecord]) -> VectorIndex: ...


@dataclass(frozen=True)
class HybridRetrievalConfig:
    top_k: int = 6
    candidate_pool_k: int = 20
    rrf_k: int = 60
    bm25_weight: float = 1.0
    vector_weight: float = 1.0
    structured_weight: float = 0.5
    material_type_policy: str = "soft_prior"
    material_type_prior_weight: float = 0.25
    min_bm25_score: float = 0.05
    vector_min_score: float = 0.0
    vector_standalone_min_score: float = 0.6
    context_window_blocks: int = 1
    max_candidates_per_document: int | None = 3
    max_candidates_per_document_block_type: int | None = None
    backfill_after_diversity: bool = True
    rerank_pool_k: int = 20
    rerank_mode: str = "pure"
    rerank_blend_alpha: float = 1.0
    max_passage_chars: int = 1200

    def __post_init__(self) -> None:
        if self.top_k < 1:
            raise ValueError("top_k must be >= 1")
        if self.candidate_pool_k < self.top_k:
            raise ValueError("candidate_pool_k must be >= top_k")
        if self.rrf_k < 0:
            raise ValueError("rrf_k must be >= 0")
        if self.material_type_policy not in {"hard_filter", "soft_prior"}:
            raise ValueError("material_type_policy must be hard_filter or soft_prior")
        for name in ("bm25_weight", "vector_weight", "structured_weight"):
            if getattr(self, name) < 0:
                raise ValueError(f"{name} must be >= 0")
        if self.material_type_prior_weight < 0:
            raise ValueError("material_type_prior_weight must be >= 0")
        if self.vector_standalone_min_score < -1.0 or self.vector_standalone_min_score > 1.0:
            raise ValueError("vector_standalone_min_score must be between -1 and 1")
        if self.context_window_blocks < 0:
            raise ValueError("context_window_blocks must be >= 0")
        if self.max_candidates_per_document is not None and (self.max_candidates_per_document < 1):
            raise ValueError("max_candidates_per_document must be >= 1")
        if self.max_candidates_per_document_block_type is not None and (
            self.max_candidates_per_document_block_type < 1
        ):
            raise ValueError("max_candidates_per_document_block_type must be >= 1")
        if self.rerank_pool_k < self.top_k:
            raise ValueError("rerank_pool_k must be >= top_k")
        if self.rerank_mode not in {"pure", "rrf_blend"}:
            raise ValueError("rerank_mode must be pure or rrf_blend")
        if not 0.0 <= self.rerank_blend_alpha <= 1.0:
            raise ValueError("rerank_blend_alpha must be between 0 and 1")

    def channel_weights(self) -> dict[str, float]:
        return {
            "bm25": self.bm25_weight,
            "vector": self.vector_weight,
            "structured": self.structured_weight,
        }

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["channel_weights"] = self.channel_weights()
        return data


@dataclass(frozen=True)
class MaterialBlock:
    """One non-empty material block in original document/page order."""

    project_id: str
    document_id: str
    page_number: int
    block_id: str
    material_type: MaterialType
    text: str
    page_index: int
    block_type: str = "text"


def collect_material_blocks(records: Sequence[MaterialRecord]) -> list[MaterialBlock]:
    blocks: list[MaterialBlock] = []
    for record in records:
        material_type = record.document.material_type or MaterialType.other
        for page in record.document.pages:
            page_index = 0
            for block in page.blocks:
                if not block.text.strip():
                    continue
                blocks.append(
                    MaterialBlock(
                        project_id=record.project_id,
                        document_id=record.document.document_id,
                        page_number=page.page_number,
                        block_id=block.block_id,
                        material_type=material_type,
                        text=block.text,
                        page_index=page_index,
                        block_type=block.block_type,
                    )
                )
                page_index += 1
    return blocks


@dataclass(frozen=True)
class HybridCandidate:
    document_id: str
    page_number: int
    block_ids: list[str]
    source_text: str
    score: float
    material_type: MaterialType
    matched_terms: list[str]
    channel_hits: list[str]
    score_components: dict[str, float]
    anchor_block_id: str
    anchor_block_type: str = ""

    def to_prompt_dict(self) -> dict[str, Any]:
        return {
            "document_id": self.document_id,
            "page_number": self.page_number,
            "block_ids": list(self.block_ids),
            "source_text": self.source_text,
            "material_type": self.material_type.value,
        }

    def to_eval_dict(self, *, rank: int, source_sha256: str | None = None) -> dict[str, Any]:
        return {
            "rank": rank,
            "document_id": self.document_id,
            "page_number": self.page_number,
            "block_ids": list(self.block_ids),
            "material_type": self.material_type.value,
            "score": round(float(self.score), 6),
            "score_components": {
                key: round(float(value), 6) for key, value in self.score_components.items()
            },
            "matched_terms": list(self.matched_terms),
            "channel_hits": list(self.channel_hits),
            "evidence_group_id": None,
            "filter_trace": [],
            "source_sha256": source_sha256,
        }


@dataclass
class HybridRetrievalTrace:
    total_blocks: int
    excluded_project: int
    material_type_policy: str
    allowed_material_types: list[str]
    channels_enabled: list[str]
    bm25_candidates: int
    vector_candidates: int
    structured_candidates: int
    fused_candidates: int
    after_context_candidates: int
    after_diversity_candidates: int
    returned: int
    truncated_by_top_k: int
    strong_terms: list[str]
    query_token_count: int
    top_k: int
    vector_error: str | None = None
    vector_standalone_gated: int = 0
    rerank_applied: bool = False
    rerank_error: str | None = None
    bm25_trace: dict[str, Any] = field(default_factory=dict)
    query_embedding_ms: float = 0.0
    vector_search_ms: float = 0.0
    rerank_ms: float = 0.0
    stage_timing_ms: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_blocks": self.total_blocks,
            "excluded_project": self.excluded_project,
            "material_type_policy": self.material_type_policy,
            "allowed_material_types": list(self.allowed_material_types),
            "channels_enabled": list(self.channels_enabled),
            "bm25_candidates": self.bm25_candidates,
            "vector_candidates": self.vector_candidates,
            "structured_candidates": self.structured_candidates,
            "fused_candidates": self.fused_candidates,
            "after_context_candidates": self.after_context_candidates,
            "after_diversity_candidates": self.after_diversity_candidates,
            "returned": self.returned,
            "truncated_by_top_k": self.truncated_by_top_k,
            "strong_terms": list(self.strong_terms),
            "query_token_count": self.query_token_count,
            "top_k": self.top_k,
            "vector_error": self.vector_error,
            "vector_standalone_gated": self.vector_standalone_gated,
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


def _structured_terms(query: str) -> list[str]:
    terms: list[str] = list(dict.fromkeys(_strong_terms(query)))
    lowered = query.lower()
    for match in _TOKEN_RE.finditer(lowered):
        token = match.group(0)
        compact = compact_text(token)
        if not compact:
            continue
        if any(character.isdigit() for character in compact) or len(compact) >= 3:
            if compact not in terms:
                terms.append(compact)
    return terms


def _structured_match(query_terms: Sequence[str], block_text: str) -> tuple[float, list[str]]:
    if not query_terms:
        return 0.0, []
    block_compact = compact_text(block_text)
    if not block_compact:
        return 0.0, []
    hits = [term for term in query_terms if term in block_compact]
    if not hits:
        return 0.0, []
    return len(hits) / len(query_terms), hits


@dataclass
class _FusedItem:
    block: MaterialBlock
    score: float
    rrf_scores: dict[str, float]
    raw_scores: dict[str, float]
    channels: dict[str, int]
    matched_terms: list[str]
    original_rank: int = 0
    candidate: HybridCandidate | None = None


class HybridEvidenceRetriever:
    """Hybrid BM25 + vector + structured retriever with safe fallbacks."""

    def __init__(
        self,
        records: Sequence[MaterialRecord],
        *,
        embedder: EmbeddingProvider | None = None,
        reranker: Reranker | None = None,
        config: HybridRetrievalConfig | None = None,
        precomputed_embeddings: dict[tuple[str, str], Sequence[float]] | None = None,
        vector_index: VectorIndex | None = None,
        vector_index_factory: VectorIndexFactory | None = None,
        base_retrieval_config: RetrievalConfig | None = None,
    ) -> None:
        self.records = list(records)
        self.embedder = embedder
        self.reranker = reranker
        self.config = config or HybridRetrievalConfig()
        self.base_retrieval_config = base_retrieval_config or RetrievalConfig.baseline()
        self._baseline_index = EvidenceIndex(
            self.records,
            config=self.base_retrieval_config,
        )
        self._blocks = collect_material_blocks(self.records)
        self._by_key: dict[tuple[str, str], MaterialBlock] = {
            (block.document_id, block.block_id): block for block in self._blocks
        }
        self._page_blocks: dict[tuple[str, int], list[MaterialBlock]] = {}
        for block in self._blocks:
            self._page_blocks.setdefault((block.document_id, block.page_number), []).append(block)
        self._project_blocks: dict[str, list[MaterialBlock]] = {}
        for block in self._blocks:
            self._project_blocks.setdefault(block.project_id, []).append(block)

        self._vector_ready = False
        self._vector_error: str | None = None
        self._index_stats: dict[str, Any] = {}
        self._embedding_seconds = 0.0
        self._index_build_seconds = 0.0
        self._blocks_indexed = 0
        self._build_vector_index(
            precomputed_embeddings=precomputed_embeddings,
            vector_index=vector_index,
            vector_index_factory=vector_index_factory,
        )

    def _build_vector_index(
        self,
        *,
        precomputed_embeddings: dict[tuple[str, str], Sequence[float]] | None,
        vector_index: VectorIndex | None,
        vector_index_factory: VectorIndexFactory | None,
    ) -> None:
        if not self._blocks:
            return
        precomputed = precomputed_embeddings or {}
        embeddings: dict[tuple[str, str], Sequence[float]] = {}
        missing: list[MaterialBlock] = []
        for block in self._blocks:
            key = (block.document_id, block.block_id)
            value = precomputed.get(key)
            if value is None:
                missing.append(block)
            else:
                embeddings[key] = value
        if missing and self.embedder is not None:
            started = time.perf_counter()
            try:
                encoded = self.embedder.embed_documents([block.text for block in missing])
            except Exception as exc:  # pragma: no cover - defensive fallback
                self._vector_error = f"embedding_error: {exc}"
                return
            if len(encoded) != len(missing):
                self._vector_error = (
                    f"embedding_count_mismatch: expected {len(missing)}, got {len(encoded)}"
                )
                return
            for block, vector in zip(missing, encoded, strict=True):
                embeddings[(block.document_id, block.block_id)] = vector
            self._embedding_seconds = time.perf_counter() - started
        if missing and len(embeddings) < len(self._blocks) and vector_index is None:
            missing_count = len(self._blocks) - len(embeddings)
            self._vector_error = f"missing_embeddings: {missing_count}"
            return
        if not embeddings:
            return
        if vector_index is not None:
            self._vector_index = vector_index
            self._vector_ready = True
            self._blocks_indexed = vector_index.count()
            self._index_stats = vector_index.stats()
            return
        vector_records: list[VectorRecord] = []
        for block in self._blocks:
            key = (block.document_id, block.block_id)
            vector = embeddings.get(key)
            if vector is None:
                continue
            vector_records.append(
                VectorRecord(
                    project_id=block.project_id,
                    document_id=block.document_id,
                    page_number=block.page_number,
                    block_id=block.block_id,
                    material_type=block.material_type.value,
                    embedding=vector,
                )
            )
        if not vector_records:
            return
        started = time.perf_counter()
        try:
            if vector_index_factory is not None:
                index = vector_index_factory(vector_records)
            else:
                index = InMemoryVectorIndex()
                index.build(vector_records)
        except Exception as exc:  # pragma: no cover - defensive fallback
            self._vector_error = f"index_error: {exc}"
            return
        self._vector_index = index
        self._vector_ready = True
        self._blocks_indexed = index.count()
        self._index_stats = index.stats()
        self._index_build_seconds = time.perf_counter() - started

    @property
    def index_stats(self) -> dict[str, Any]:
        return {
            "blocks_total": len(self._blocks),
            "blocks_indexed": self._blocks_indexed,
            "embedding_seconds": round(self._embedding_seconds, 6),
            "index_build_seconds": round(self._index_build_seconds, 6),
            "vector_ready": self._vector_ready,
            "vector_error": self._vector_error,
            "vector_index": dict(self._index_stats),
        }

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
    ) -> tuple[list[HybridCandidate], HybridRetrievalTrace]:
        started = time.perf_counter()
        config = self.config
        final_top_k = int(top_k or config.top_k)
        query = " ".join(
            [
                requirement.name,
                requirement.description,
                requirement.source.source_text,
            ]
        )
        query_tokens = list(dict.fromkeys(tokenize(query)))
        strong_terms = _strong_terms(query)
        allowed_types = allowed_material_types(requirement)
        allowed_values = {item.value for item in allowed_types}
        project_blocks = self._project_blocks.get(project_id, [])

        channels: dict[str, list[dict[str, Any]]] = {
            "bm25": [],
            "vector": [],
            "structured": [],
        }
        channels_enabled: list[str] = []
        bm25_trace_dict: dict[str, Any] = {}
        vector_error = self._vector_error
        stage_timing: dict[str, float] = {}
        query_embedding_ms = 0.0
        vector_search_ms = 0.0
        rerank_ms = 0.0

        # 1) BM25 channel: reuse production EvidenceIndex unchanged.
        if not query_tokens:
            trace = HybridRetrievalTrace(
                total_blocks=len(self._blocks),
                excluded_project=len(self._blocks) - len(project_blocks),
                material_type_policy=config.material_type_policy,
                allowed_material_types=sorted(allowed_values),
                channels_enabled=[],
                bm25_candidates=0,
                vector_candidates=0,
                structured_candidates=0,
                fused_candidates=0,
                after_context_candidates=0,
                after_diversity_candidates=0,
                returned=0,
                truncated_by_top_k=0,
                strong_terms=strong_terms,
                query_token_count=0,
                top_k=final_top_k,
                vector_error=vector_error,
            )
            return [], trace

        bm25_started = time.perf_counter()
        bm25_candidates, bm25_trace = self._baseline_index.search_with_trace(
            project_id=project_id,
            requirement=requirement,
            top_k=config.candidate_pool_k,
            min_score=config.min_bm25_score,
        )
        bm25_trace_dict = bm25_trace.to_dict()
        sorted_bm25_candidates = sorted(
            bm25_candidates,
            key=lambda item: (
                -item.score,
                item.document_id,
                item.page_number,
                item.anchor_block_id or item.block_ids[0],
            ),
        )
        for candidate in sorted_bm25_candidates:
            block_id = candidate.anchor_block_id or candidate.block_ids[0]
            key = (candidate.document_id, block_id)
            if key not in self._by_key:
                continue
            channels["bm25"].append(
                {
                    "key": key,
                    "score": candidate.score,
                    "matched_terms": list(candidate.matched_terms),
                }
            )
        channels_enabled.append("bm25")
        stage_timing["bm25_ms"] = (time.perf_counter() - bm25_started) * 1000

        # 2) Vector channel: local embedding + project-filtered vector index.
        if (
            self._vector_ready
            and self.embedder is not None
            and hasattr(self, "_vector_index")
            and project_blocks
            and config.vector_weight > 0
        ):
            channels_enabled.append("vector")
            try:
                embedding_started = time.perf_counter()
                query_vector = self.embedder.embed_query(query)
                query_embedding_ms = (time.perf_counter() - embedding_started) * 1000
                material_filter = (
                    allowed_values if config.material_type_policy == "hard_filter" else None
                )
                search_started = time.perf_counter()
                vector_hits = self._vector_index.search(
                    project_id=project_id,
                    query_embedding=query_vector,
                    top_k=config.candidate_pool_k,
                    allowed_material_types=material_filter,
                )
                vector_search_ms = (time.perf_counter() - search_started) * 1000
                for hit in vector_hits:
                    if hit.score < config.vector_min_score:
                        continue
                    key = (hit.document_id, hit.block_id)
                    if key not in self._by_key:
                        continue
                    channels["vector"].append({"key": key, "score": hit.score, "matched_terms": []})
            except Exception as exc:  # pragma: no cover - defensive fallback
                vector_error = f"query_embedding_or_search_error: {exc}"
                stage_timing["vector_error_ms"] = 0.0
        else:
            if vector_error is None and not self._vector_ready:
                vector_error = self._vector_error

        # 3) Structured exact/numeric channel.
        structured_started = time.perf_counter()
        structured_terms = _structured_terms(query)
        if structured_terms and config.structured_weight > 0:
            channels_enabled.append("structured")
            scored: list[tuple[float, list[str], MaterialBlock]] = []
            for block in project_blocks:
                if (
                    config.material_type_policy == "hard_filter"
                    and block.material_type.value not in allowed_values
                ):
                    continue
                score, hits = _structured_match(structured_terms, block.text)
                if score > 0:
                    scored.append((score, hits, block))
            scored.sort(
                key=lambda item: (
                    -item[0],
                    item[2].document_id,
                    item[2].page_number,
                    item[2].block_id,
                )
            )
            for score, hits, block in scored[: config.candidate_pool_k]:
                channels["structured"].append(
                    {
                        "key": (block.document_id, block.block_id),
                        "score": round(score, 6),
                        "matched_terms": hits,
                    }
                )
        stage_timing["structured_ms"] = (time.perf_counter() - structured_started) * 1000

        # 4) RRF fusion with optional soft material-type prior.
        fused_started = time.perf_counter()
        weights = config.channel_weights()
        lexical_keys = {hit["key"] for hit in channels["bm25"] if weights.get("bm25", 0.0) > 0}
        vector_gated = 0
        gated_vector_hits: list[dict[str, Any]] = []
        for hit in channels["vector"]:
            if (
                hit["key"] not in lexical_keys
                and float(hit["score"]) < config.vector_standalone_min_score
            ):
                vector_gated += 1
                continue
            gated_vector_hits.append(hit)
        channels["vector"] = gated_vector_hits
        fused: dict[tuple[str, str], _FusedItem] = {}
        for channel_name in _CHANNEL_ORDER:
            hits = channels[channel_name]
            weight = weights[channel_name]
            if weight <= 0:
                continue
            for rank, hit in enumerate(hits, start=1):
                key = hit["key"]
                block = self._by_key.get(key)
                if block is None:
                    continue
                item = fused.get(key)
                if item is None:
                    item = _FusedItem(
                        block=block,
                        score=0.0,
                        rrf_scores={},
                        raw_scores={},
                        channels={},
                        matched_terms=[],
                    )
                    fused[key] = item
                contribution = weight / (config.rrf_k + rank)
                item.rrf_scores[f"rrf_{channel_name}"] = contribution
                item.raw_scores[channel_name] = float(hit["score"])
                item.channels[channel_name] = rank
                merged_terms = set(item.matched_terms) | set(hit.get("matched_terms", []))
                item.matched_terms = sorted(merged_terms)
        fused_items = list(fused.values())
        for item in fused_items:
            rrf_total = sum(item.rrf_scores.values())
            multiplier = 1.0
            if (
                config.material_type_policy == "soft_prior"
                and item.block.material_type.value in allowed_values
            ):
                multiplier = 1.0 + config.material_type_prior_weight
            item.score = rrf_total * multiplier
            item.rrf_scores["material_type_prior_multiplier"] = multiplier
            item.rrf_scores["total"] = item.score
        fused_items.sort(
            key=lambda item: (
                -item.score,
                item.block.document_id,
                item.block.page_number,
                item.block.block_id,
            )
        )
        for rank, item in enumerate(fused_items, start=1):
            item.original_rank = rank
        stage_timing["fusion_ms"] = (time.perf_counter() - fused_started) * 1000

        # 5) Same-page context expansion.
        context_started = time.perf_counter()
        expanded: list[HybridCandidate] = [self._expand_context(item) for item in fused_items]
        stage_timing["context_ms"] = (time.perf_counter() - context_started) * 1000
        enabled_channels = [
            channel
            for channel in _CHANNEL_ORDER
            if config.channel_weights().get(channel, 0.0) > 0 and channel in channels_enabled
        ]

        # 6) Deduplicate by anchor and apply per-document diversity control.
        pool_limit = max(config.rerank_pool_k, final_top_k) if self.reranker else final_top_k
        diversity_started = time.perf_counter()
        selected = self._apply_diversity(expanded, pool_limit=pool_limit)
        stage_timing["diversity_ms"] = (time.perf_counter() - diversity_started) * 1000

        # 7) Optional reranker over the bounded candidate pool.
        rerank_applied = False
        rerank_error: str | None = None
        final_candidates = selected
        if self.reranker is not None and selected:
            rerank_started = time.perf_counter()
            try:
                passages = [
                    candidate.source_text[: config.max_passage_chars] for candidate in selected
                ]
                scores = self.reranker.score_pairs(query, passages)
                if len(scores) != len(selected):
                    raise ValueError(
                        f"reranker returned {len(scores)} scores for {len(selected)} candidates"
                    )
                # Pure mode sorts by rerank score alone.  RRF-blend mode keeps
                # the fused order as a guard: a candidate both stages rank
                # highly wins, so a reranker cannot single-handedly demote
                # fusion-backed decisive evidence out of the pool.
                rerank_rank_by_index = {
                    idx: rank + 1
                    for rank, idx in enumerate(
                        sorted(range(len(selected)), key=lambda i: (-scores[i], i))
                    )
                }
                reranked: list[tuple[float, int, HybridCandidate]] = []
                for rank_index, (candidate, rerank_score) in enumerate(
                    zip(selected, scores, strict=True)
                ):
                    components = dict(candidate.score_components)
                    components["rerank"] = float(rerank_score)
                    if config.rerank_mode == "rrf_blend":
                        alpha = config.rerank_blend_alpha
                        blended = alpha / (config.rrf_k + rerank_rank_by_index[rank_index]) + (
                            1 - alpha
                        ) / (config.rrf_k + rank_index + 1)
                        components["rerank_blend"] = float(blended)
                        final_score = float(blended)
                    else:
                        final_score = float(rerank_score)
                    reranked.append(
                        (
                            final_score,
                            rank_index,
                            HybridCandidate(
                                document_id=candidate.document_id,
                                page_number=candidate.page_number,
                                block_ids=list(candidate.block_ids),
                                source_text=candidate.source_text,
                                score=final_score,
                                material_type=candidate.material_type,
                                matched_terms=list(candidate.matched_terms),
                                channel_hits=list(candidate.channel_hits),
                                score_components=components,
                                anchor_block_id=candidate.anchor_block_id,
                                anchor_block_type=candidate.anchor_block_type,
                            ),
                        )
                    )
                reranked.sort(key=lambda entry: (-entry[0], entry[1]))
                final_candidates = [entry[2] for entry in reranked]
                rerank_applied = True
            except Exception as exc:
                rerank_error = f"reranker_error: {exc}"
                final_candidates = selected
            rerank_ms = (time.perf_counter() - rerank_started) * 1000

        final_candidates = final_candidates[:final_top_k]
        truncated = max(0, len(selected) - len(final_candidates))
        total_ms = (time.perf_counter() - started) * 1000
        stage_timing["total_ms"] = total_ms
        trace = HybridRetrievalTrace(
            total_blocks=len(self._blocks),
            excluded_project=len(self._blocks) - len(project_blocks),
            material_type_policy=config.material_type_policy,
            allowed_material_types=sorted(allowed_values),
            channels_enabled=enabled_channels,
            bm25_candidates=len(channels["bm25"]),
            vector_candidates=len(channels["vector"]),
            structured_candidates=len(channels["structured"]),
            fused_candidates=len(fused_items),
            after_context_candidates=len(expanded),
            after_diversity_candidates=len(selected),
            returned=len(final_candidates),
            truncated_by_top_k=truncated,
            strong_terms=strong_terms,
            query_token_count=len(query_tokens),
            top_k=final_top_k,
            vector_error=vector_error,
            vector_standalone_gated=vector_gated,
            rerank_applied=rerank_applied,
            rerank_error=rerank_error,
            bm25_trace=bm25_trace_dict,
            query_embedding_ms=query_embedding_ms,
            vector_search_ms=vector_search_ms,
            rerank_ms=rerank_ms,
            stage_timing_ms=stage_timing,
        )
        return final_candidates, trace

    def _expand_context(self, item: _FusedItem) -> HybridCandidate:
        anchor = item.block
        window = self.config.context_window_blocks
        if window <= 0:
            blocks = [anchor]
        else:
            page_blocks = self._page_blocks.get((anchor.document_id, anchor.page_number), [])
            position = next(
                (
                    index
                    for index, block in enumerate(page_blocks)
                    if block.block_id == anchor.block_id
                ),
                None,
            )
            if position is None:
                blocks = [anchor]
            else:
                start = max(0, position - window)
                end = min(len(page_blocks), position + window + 1)
                blocks = page_blocks[start:end]
        block_ids = [block.block_id for block in blocks]
        source_text = "\n".join(block.text for block in blocks)
        components: dict[str, float] = {}
        for channel_name in _CHANNEL_ORDER:
            if channel_name in item.raw_scores:
                components[channel_name] = item.raw_scores[channel_name]
        components.update(item.rrf_scores)
        return HybridCandidate(
            document_id=anchor.document_id,
            page_number=anchor.page_number,
            block_ids=block_ids,
            source_text=source_text,
            score=item.score,
            material_type=anchor.material_type,
            matched_terms=list(item.matched_terms),
            channel_hits=[channel for channel in _CHANNEL_ORDER if channel in item.channels],
            score_components=components,
            anchor_block_id=anchor.block_id,
            anchor_block_type=anchor.block_type,
        )

    def _apply_diversity(
        self, candidates: list[HybridCandidate], *, pool_limit: int
    ) -> list[HybridCandidate]:
        doc_cap = self.config.max_candidates_per_document
        type_cap = self.config.max_candidates_per_document_block_type
        seen: set[tuple[str, str]] = set()
        deduped: list[HybridCandidate] = []
        for candidate in candidates:
            key = (candidate.document_id, candidate.anchor_block_id)
            if key in seen:
                continue
            seen.add(key)
            deduped.append(candidate)
        if doc_cap is None and type_cap is None:
            return deduped[:pool_limit]
        selected: list[tuple[int, HybridCandidate]] = []
        overflow: list[tuple[int, HybridCandidate]] = []
        doc_counts: dict[str, int] = {}
        type_counts: dict[tuple[str, str], int] = {}
        for index, candidate in enumerate(deduped):
            doc_key = candidate.document_id
            type_key = (candidate.document_id, candidate.anchor_block_type)
            doc_ok = doc_cap is None or doc_counts.get(doc_key, 0) < doc_cap
            type_ok = type_cap is None or type_counts.get(type_key, 0) < type_cap
            if doc_ok and type_ok:
                selected.append((index, candidate))
                doc_counts[doc_key] = doc_counts.get(doc_key, 0) + 1
                type_counts[type_key] = type_counts.get(type_key, 0) + 1
            else:
                overflow.append((index, candidate))
        if self.config.backfill_after_diversity and len(selected) < pool_limit:
            for index, candidate in overflow:
                if len(selected) >= pool_limit:
                    break
                selected.append((index, candidate))
        selected.sort(key=lambda entry: entry[0])
        return [candidate for _, candidate in selected[:pool_limit]]
