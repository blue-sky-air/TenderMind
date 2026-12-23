#!/usr/bin/env python3
"""Shadow-comparison evaluation for the P3 effect-first hybrid prototype.

Runs the same queries/split through P0 BM25 baseline, P2 Scheme A and one or more
P3 hybrid variants (local embedding + RRF + optional local reranker), reusing
the exact same retrieval metrics and citation-grounding checks. On the current
single-project synthetic pilot this is a functional/regression comparison only;
it cannot prove a real-corpus quality gain.
"""

from __future__ import annotations

import argparse
import sys
import time
from collections import defaultdict
from dataclasses import replace
from pathlib import Path
from typing import Any

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import (
    BACKEND_ROOT,
    DATASETS_DIR,
    DatasetError,
    canonical_sha256,
    default_blocks_dir,
    load_parsed_document,
    sha256_file,
    utc_now,
    write_json,
    write_jsonl,
)
from app.core.config import Settings, get_settings
from app.core.policy import ExternalProcessingDenied
from app.services.analysis.retrieval import MaterialRecord, RetrievalConfig
from app.services.retrieval.embedding import (
    DEFAULT_EMBEDDING_MODEL,
    EmbeddingProvider,
    describe_embedding_config,
)
from app.services.retrieval.hybrid import (
    HybridEvidenceRetriever,
    HybridRetrievalConfig,
    collect_material_blocks,
)
from app.services.retrieval.p2_rerank import P2RerankerRetriever
from app.services.retrieval.remote_policy import ensure_remote_processing_gate
from app.services.retrieval.remote_providers import (
    RemoteProviderConfigurationError,
    RemoteProviderRequestError,
    create_remote_embedding_provider,
    create_remote_reranker,
)
from app.services.retrieval.reranker import DEFAULT_RERANKER_MODEL
from baseline_adapter import (
    DEFAULT_MIN_SCORE,
    DEFAULT_TOP_K,
    build_requirement,
    create_retriever,
)
from evaluate_retriever import (
    REPORTS_DIR,
    _filter_split,
    _k_values,
    _load_dataset,
)
from evaluate_retriever_helpers import (
    build_slices,
    percentile,
    query_aux_flags,
)
from p3_ml_client import (
    P3MLClient,
    P3MLError,
    WorkerEmbeddingProvider,
    WorkerReranker,
)
from retrieval_metrics import (
    aggregate_query_metrics,
    bootstrap_project_ci,
    build_evidence_groups,
    citation_grounding_rate,
    evaluate_query,
    group_hit_rank,
)
from validate_dataset import validate_dataset


def _retrieval_config_for_p3_lexical_alias() -> dict[str, Any]:
    return {
        "policy": "P2 scheme_a_v1 reused as lexical+structured base channel",
        "base_policy": RetrievalConfig.scheme_a_v1().to_dict(),
        "base_policy_hash": RetrievalConfig.scheme_a_v1().config_hash,
    }


# Keep P3 variants explicit so every report row is reproducible from this mapping.
def _variant_definitions(
    *,
    top_k: int = DEFAULT_TOP_K,
    min_score: float = DEFAULT_MIN_SCORE,
    rerank_pool_k: int = 12,
    p2_rerank_candidate_pool_k: int = 12,
) -> dict[str, dict[str, Any]]:
    resolved_rerank_pool_k = max(int(rerank_pool_k), int(top_k))
    scheme_b_config = HybridRetrievalConfig(
        top_k=top_k,
        candidate_pool_k=max(20, top_k),
        rrf_k=60,
        bm25_weight=3.0,
        vector_weight=0.3,
        structured_weight=0.0,
        material_type_policy="hard_filter",
        material_type_prior_weight=0.0,
        min_bm25_score=min_score,
        vector_min_score=0.0,
        vector_standalone_min_score=0.6,
        context_window_blocks=1,
        max_candidates_per_document=3,
        max_candidates_per_document_block_type=1,
        backfill_after_diversity=True,
        rerank_pool_k=resolved_rerank_pool_k,
    )
    return {
        "bm25_baseline": {
            "kind": "baseline_preset",
            "retriever_name": "bm25_baseline",
            "description": "Frozen P0 BM25 baseline (hard material type + strong-term gate).",
        },
        "bm25_scheme_a": {
            "kind": "baseline_preset",
            "retriever_name": "bm25_scheme_a",
            "description": "P2 Scheme A lightweight hybrid (production default after P2).",
        },
        "p2_rerank": {
            "kind": "p2_rerank",
            "description": (
                "P2 Scheme A candidate pool reordered by the configured reranker "
                "(local or remote); no new recall channel, pool size = candidate_pool_k."
            ),
            "base_config": "scheme_a_v1",
            "use_reranker": True,
            "candidate_pool_k": max(int(p2_rerank_candidate_pool_k), int(top_k)),
        },
        "p3_hybrid_rrf": {
            "kind": "hybrid",
            "description": (
                "Scheme B: P2 Scheme A lexical/structured channel + embedding "
                "vector recall (local or remote), weighted RRF, same-page context and "
                "document/block-type diversity."
            ),
            "config": scheme_b_config,
            "base_config": "scheme_a_v1",
            "use_reranker": False,
        },
        "p3_hybrid_rrf_no_guard": {
            "kind": "hybrid",
            "description": (
                "Rejected ablation: identical to p3_hybrid_rrf but without standalone vector "
                "score guard, showing no-evidence false-retrieval cost."
            ),
            "config": replace(scheme_b_config, vector_standalone_min_score=-1.0),
            "base_config": "scheme_a_v1",
            "use_reranker": False,
        },
        "p3_hybrid_rrf_rerank": {
            "kind": "hybrid",
            "description": (
                "Scheme B + configured reranker over the bounded fused pool "
                "(pool size = config.rerank_pool_k)."
            ),
            "config": scheme_b_config,
            "base_config": "scheme_a_v1",
            "use_reranker": True,
        },
    }


VARIANT_ORDER = (
    "bm25_baseline",
    "bm25_scheme_a",
    "p2_rerank",
    "p3_hybrid_rrf",
    "p3_hybrid_rrf_no_guard",
    "p3_hybrid_rrf_rerank",
)


def _implementation_hashes() -> dict[str, str]:
    paths = {
        "analysis_retrieval": BACKEND_ROOT
        / "app"
        / "services"
        / "analysis"
        / "retrieval.py",
        "hybrid_retrieval": BACKEND_ROOT
        / "app"
        / "services"
        / "retrieval"
        / "hybrid.py",
        "embedding": BACKEND_ROOT / "app" / "services" / "retrieval" / "embedding.py",
        "reranker": BACKEND_ROOT / "app" / "services" / "retrieval" / "reranker.py",
        "vector_index": BACKEND_ROOT
        / "app"
        / "services"
        / "retrieval"
        / "vector_index.py",
        "p2_rerank": BACKEND_ROOT / "app" / "services" / "retrieval" / "p2_rerank.py",
        "remote_providers": BACKEND_ROOT
        / "app"
        / "services"
        / "retrieval"
        / "remote_providers.py",
        "remote_policy": BACKEND_ROOT
        / "app"
        / "services"
        / "retrieval"
        / "remote_policy.py",
    }
    return {name: sha256_file(path) for name, path in paths.items()}


def _stable_embedding_metadata(description: dict[str, Any]) -> dict[str, Any]:
    keys = (
        "provider",
        "task",
        "model_id",
        "model_revision",
        "endpoint",
        "device",
        "dtype",
        "max_length",
        "batch_size",
        "dimensions",
        "observed_dimension",
        "timeout_seconds",
        "max_retries",
        "local_files_only",
        "query_instruction_sha256",
        "external_provider_used",
        "dimension",
    )
    return {key: description.get(key) for key in keys if key in description}


def _stable_reranker_metadata(description: dict[str, Any]) -> dict[str, Any]:
    keys = (
        "provider",
        "task",
        "model_id",
        "model_revision",
        "endpoint",
        "device",
        "dtype",
        "max_length",
        "batch_size",
        "timeout_seconds",
        "max_retries",
        "local_files_only",
        "instruction_sha256",
        "external_provider_used",
    )
    return {key: description.get(key) for key in keys if key in description}


def _provider_stats_snapshot(provider: Any | None) -> dict[str, Any] | None:
    if provider is None or not hasattr(provider, "stats"):
        return None
    try:
        stats = provider.stats()
    except Exception:
        return None
    return dict(stats) if isinstance(stats, dict) else None


def _stats_delta(
    before: dict[str, Any] | None, after: dict[str, Any] | None
) -> dict[str, Any] | None:
    if after is None:
        return None
    if before is None:
        return dict(after)
    delta: dict[str, Any] = {}
    for key, value in after.items():
        if key in {"last_latency_ms", "last_trace_id"}:
            delta[key] = value
            continue
        previous = before.get(key)
        if isinstance(value, (int, float)) and isinstance(previous, (int, float)):
            delta[key] = value - previous
        else:
            delta[key] = value
    return delta


def _usage_tokens(usage: dict[str, Any] | None) -> int:
    if not usage:
        return 0
    for key in ("total_tokens", "billed_units", "input_tokens"):
        value = usage.get(key)
        if isinstance(value, (int, float)) and value:
            return int(value)
    return 0


def _estimated_cost(
    usage: dict[str, Any] | None, *, price_per_million_tokens: float | None
) -> float | None:
    if price_per_million_tokens is None or usage is None:
        return None
    tokens = _usage_tokens(usage)
    if tokens <= 0:
        return 0.0
    return round(tokens / 1_000_000 * float(price_per_million_tokens), 6)


def _hybrid_config_hash(
    *,
    variant_name: str,
    config: HybridRetrievalConfig,
    base_policy: RetrievalConfig,
    embedding_meta: dict[str, Any],
    reranker_meta: dict[str, Any] | None,
    top_k: int,
    min_score: float,
) -> tuple[str, dict[str, Any]]:
    payload = {
        "retriever_name": variant_name,
        "hybrid_config": config.to_dict(),
        "base_retrieval_policy": base_policy.to_dict(),
        "base_retrieval_policy_hash": base_policy.config_hash,
        "embedding": embedding_meta,
        "reranker": reranker_meta,
        "top_k": top_k,
        "min_score": min_score,
        "implementation_sha256": _implementation_hashes(),
    }
    return canonical_sha256(payload), payload


def _collect_error_cases(
    queries: list[dict[str, Any]],
    query_metrics: list[dict[str, Any]],
    trace_rows: list[dict[str, Any]],
    adjudicated_judgments: list[dict[str, Any]],
    *,
    top_k: int,
) -> list[dict[str, Any]]:
    judgments_by_query: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in adjudicated_judgments:
        judgments_by_query[row["query_id"]].append(row)
    trace_by_query = {row["query_id"]: row for row in trace_rows}
    metrics_by_query = {row["query_id"]: row for row in query_metrics}
    cases: list[dict[str, Any]] = []
    for query in queries:
        query_id = query["query_id"]
        metric = metrics_by_query[query_id]
        trace = trace_by_query[query_id]
        candidates = trace["ranked_candidates"]
        groups = build_evidence_groups(judgments_by_query.get(query_id, [])).get(
            query_id, []
        )
        positive_groups = [group for group in groups if group["grade"] >= 2]
        for group in positive_groups:
            rank = group_hit_rank(candidates, group)
            if rank is None or rank > top_k:
                cases.append(
                    {
                        "type": "missed_evidence",
                        "query_id": query_id,
                        "detail": (
                            f"missed group {group['evidence_group_id']} "
                            f"(grade={group['grade']}, docs={group['document_ids']}, rank={rank})"
                        ),
                    }
                )
        if positive_groups and metric.get("mrr") is not None and metric["mrr"] > 0:
            first_rank = round(1 / metric["mrr"])
            if first_rank > 1:
                cases.append(
                    {
                        "type": "low_rank",
                        "query_id": query_id,
                        "detail": f"first relevant candidate rank={first_rank}",
                    }
                )
        no_ev = metric.get("no_evidence")
        if no_ev and no_ev["candidate_count"] > 0:
            cases.append(
                {
                    "type": "no_evidence_false_retrieval",
                    "query_id": query_id,
                    "detail": (
                        f"returned {no_ev['candidate_count']} candidates, "
                        f"judged_false={no_ev['judged_false_count']}"
                    ),
                }
            )
    return cases[:30]


def _trace_diagnostics_for_report(trace: dict[str, Any]) -> dict[str, Any]:
    diag = trace.get("diagnostics", {})
    if "total_blocks" in diag and "bm25_trace" in diag:
        bm25_trace = diag.get("bm25_trace") or {}
        return {
            "total_blocks": diag.get("total_blocks", 0),
            "excluded_project": diag.get("excluded_project", 0),
            "eligible_blocks": bm25_trace.get("eligible_blocks", 0),
            "channels_enabled": diag.get("channels_enabled", []),
            "bm25_candidates": diag.get("bm25_candidates", 0),
            "vector_candidates": diag.get("vector_candidates", 0),
            "vector_standalone_gated": diag.get("vector_standalone_gated", 0),
            "structured_candidates": diag.get("structured_candidates", 0),
            "fused_candidates": diag.get("fused_candidates", 0),
            "after_context_candidates": diag.get("after_context_candidates", 0),
            "after_diversity_candidates": diag.get("after_diversity_candidates", 0),
            "returned": diag.get("returned", 0),
            "strong_terms": diag.get("strong_terms", []),
            "material_type_policy": diag.get("material_type_policy"),
            "allowed_material_types": diag.get("allowed_material_types", []),
            "vector_error": diag.get("vector_error"),
            "rerank_applied": diag.get("rerank_applied", False),
            "rerank_error": diag.get("rerank_error"),
            "bm25_trace": bm25_trace,
            "query_embedding_ms": diag.get("query_embedding_ms", 0.0),
            "vector_search_ms": diag.get("vector_search_ms", 0.0),
            "rerank_ms": diag.get("rerank_ms", 0.0),
            "stage_timing_ms": diag.get("stage_timing_ms", {}),
        }
    return diag


def _run_variant(
    variant_name: str,
    definition: dict[str, Any],
    *,
    data: dict[str, Any],
    parsed_docs: dict[str, Any],
    queries: list[dict[str, Any]],
    judgments_by_query: dict[str, list[dict[str, Any]]],
    all_judgments_by_query: dict[str, list[dict[str, Any]]],
    documents_by_id: dict[str, dict[str, Any]],
    records: list[MaterialRecord],
    embedder: EmbeddingProvider | None,
    precomputed_embeddings: dict[tuple[str, str], list[float]] | None,
    reranker: Any | None,
    top_k: int,
    min_score: float,
    k_values: list[int],
    bootstrap_samples: int,
    seed: int,
    embedding_price_per_1m_tokens: float | None = None,
    reranker_price_per_1m_tokens: float | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    kind = definition["kind"]
    variant_started = time.perf_counter()
    retriever: Any
    index_stats: dict[str, Any] = {}
    embedding_meta: dict[str, Any] | None = None
    reranker_meta: dict[str, Any] | None = None
    if kind == "baseline_preset":
        retriever_name = definition["retriever_name"]
        retriever = create_retriever(
            retriever_name,
            data["documents"],
            parsed_docs,
            top_k=top_k,
            min_score=min_score,
        )
        config = retriever.config
        config_hash = config["config_hash"]
    elif kind == "p2_rerank":
        if reranker is None:
            raise P3MLError(
                f"variant {variant_name} requires a reranker provider; "
                "configure --reranker-provider or inject one in tests"
            )
        base_policy = RetrievalConfig.scheme_a_v1()
        candidate_pool_k = int(definition.get("candidate_pool_k", max(12, top_k)))
        reranker_meta = _stable_reranker_metadata(reranker.describe())
        hash_payload = {
            "retriever_name": variant_name,
            "kind": "p2_rerank",
            "base_retrieval_policy": base_policy.to_dict(),
            "base_retrieval_policy_hash": base_policy.config_hash,
            "candidate_pool_k": candidate_pool_k,
            "top_k": top_k,
            "min_score": min_score,
            "reranker": reranker_meta,
            "implementation_sha256": _implementation_hashes(),
        }
        config_hash = canonical_sha256(hash_payload)
        retriever = P2RerankerRetriever(
            records,
            reranker=reranker,
            base_policy=base_policy,
            top_k=top_k,
            candidate_pool_k=candidate_pool_k,
            min_score=min_score,
        )
        index_stats = {
            "p2_candidate_pool_k": candidate_pool_k,
            "blocks_total": sum(
                len(page.blocks)
                for record in records
                for page in record.document.pages
                if any(block.text.strip() for block in page.blocks)
            ),
        }
        config = {
            "retriever_name": variant_name,
            "kind": "p2_rerank",
            "candidate_pool_k": candidate_pool_k,
            "base_retrieval": _retrieval_config_for_p3_lexical_alias(),
            "embedding": None,
            "reranker": reranker_meta,
            "top_k": top_k,
            "min_score": min_score,
            "implementation_sha256": _implementation_hashes(),
            "config_hash": config_hash,
        }
    else:
        if embedder is None:
            raise P3MLError(
                f"variant {variant_name} requires an embedding provider; "
                "set --ml-python / --embedding-provider or inject a provider in tests"
            )
        base_policy = RetrievalConfig.scheme_a_v1()
        config = definition["config"]
        use_reranker = bool(definition.get("use_reranker"))
        embedding_meta = _stable_embedding_metadata(describe_embedding_config(embedder))
        reranker_meta = (
            _stable_reranker_metadata(reranker.describe())
            if use_reranker and reranker
            else None
        )
        config_hash, hash_payload = _hybrid_config_hash(
            variant_name=variant_name,
            config=config,
            base_policy=base_policy,
            embedding_meta=embedding_meta,
            reranker_meta=reranker_meta,
            top_k=top_k,
            min_score=min_score,
        )
        retriever = HybridEvidenceRetriever(
            records,
            embedder=embedder,
            reranker=reranker if use_reranker else None,
            config=config,
            precomputed_embeddings=precomputed_embeddings,
            base_retrieval_config=base_policy,
        )
        index_stats = retriever.index_stats
        config = {
            "retriever_name": variant_name,
            "hybrid_config": config.to_dict(),
            "base_retrieval": _retrieval_config_for_p3_lexical_alias(),
            "embedding": embedding_meta,
            "reranker": reranker_meta,
            "top_k": top_k,
            "min_score": min_score,
            "implementation_sha256": _implementation_hashes(),
            "config_hash": config_hash,
        }

    trace_rows: list[dict[str, Any]] = []
    query_metrics: list[dict[str, Any]] = []
    per_query_diagnostics: list[dict[str, Any]] = []
    latencies: list[float] = []
    query_embedding_times: list[float] = []
    vector_search_times: list[float] = []
    rerank_times: list[float] = []
    stage_times: dict[str, list[float]] = defaultdict(list)
    cross_project_candidate_count = 0
    vector_error_queries = 0
    rerank_error_queries = 0
    provider_stats_before = {
        "embedding": _provider_stats_snapshot(embedder),
        "reranker": _provider_stats_snapshot(reranker)
        if kind != "baseline_preset"
        else None,
    }
    document_projects = {
        doc_id: doc["project_id"] for doc_id, doc in documents_by_id.items()
    }

    for query in queries:
        query_id = query["query_id"]
        if kind == "baseline_preset":
            trace = retriever.retrieve(query)
            candidates = trace["ranked_candidates"]
            latency_ms = float(trace["latency_ms"])
            diagnostics = trace["diagnostics"]
        else:
            requirement = build_requirement(query)
            started = time.perf_counter()
            hybrid_candidates, hybrid_trace = retriever.search_with_trace(
                project_id=query["project_id"],
                requirement=requirement,
                top_k=top_k,
            )
            latency_ms = round((time.perf_counter() - started) * 1000, 3)
            candidates = []
            for rank, candidate in enumerate(hybrid_candidates, start=1):
                doc = documents_by_id.get(candidate.document_id, {})
                entry = candidate.to_eval_dict(
                    rank=rank, source_sha256=doc.get("sha256")
                )
                candidates.append(entry)
            diagnostics = hybrid_trace.to_dict()
            if diagnostics.get("vector_error"):
                vector_error_queries += 1
            if diagnostics.get("rerank_error"):
                rerank_error_queries += 1
            if kind == "hybrid":
                query_embedding_times.append(
                    float(diagnostics.get("query_embedding_ms", 0.0))
                )
                vector_search_times.append(
                    float(diagnostics.get("vector_search_ms", 0.0))
                )
            if "rerank_ms" in diagnostics:
                rerank_times.append(float(diagnostics.get("rerank_ms", 0.0)))
            for key, value in (diagnostics.get("stage_timing_ms") or {}).items():
                stage_times[key].append(float(value))
            trace = {
                "query_id": query_id,
                "retriever_name": variant_name,
                "retrieval_config_hash": config_hash,
                "ranked_candidates": candidates,
                "latency_ms": latency_ms,
                "diagnostics": diagnostics,
            }
        trace_rows.append(trace)
        cross_project_candidate_count += sum(
            1
            for candidate in candidates
            if document_projects.get(candidate["document_id"]) != query["project_id"]
        )
        latencies.append(latency_ms)
        grounding_rate, grounded, returned = citation_grounding_rate(
            candidates, parsed_docs
        )
        metrics = evaluate_query(
            query,
            candidates,
            judgments_by_query.get(query_id, []),
            k_values=k_values,
        )
        metrics["citation_grounding_rate"] = (
            round(grounding_rate, 6) if grounding_rate is not None else None
        )
        metrics["citation_grounded_candidates"] = grounded
        metrics["citation_returned_candidates"] = returned
        metrics["latency_ms"] = latency_ms
        metrics["auxiliary_flags"] = query_aux_flags(
            query, all_judgments_by_query.get(query_id, [])
        )
        query_metrics.append(metrics)
        per_query_diagnostics.append(
            {
                "query_id": query_id,
                "returned": len(candidates),
                "top_documents": list(
                    dict.fromkeys(
                        candidate["document_id"] for candidate in candidates[:3]
                    )
                ),
                "diagnostics": _trace_diagnostics_for_report(trace),
                "latency_ms": latency_ms,
            }
        )

    has_judgments = bool(judgments_by_query)
    if has_judgments:
        aggregate = aggregate_query_metrics(query_metrics, k_values)
        slices = build_slices(query_metrics, queries, k_values)
        bootstrap = bootstrap_project_ci(
            query_metrics,
            k_values,
            n_boot=bootstrap_samples,
            seed=seed,
        )
    else:
        aggregate = aggregate_query_metrics(query_metrics, k_values)
        aggregate["note"] = "no adjudicated judgments; quality metrics unavailable"
        slices = {}
        bootstrap = {
            "n_projects": len({query["project_id"] for query in queries}),
            "n_boot": 0,
            "note": "no adjudicated judgments; bootstrap skipped",
            "intervals": {},
        }
    error_cases = _collect_error_cases(
        queries,
        query_metrics,
        trace_rows,
        [row for rows in judgments_by_query.values() for row in rows],
        top_k=top_k,
    )
    returned_counts = [row["returned"] for row in per_query_diagnostics]
    diagnostics_summary = {
        "average_returned": round(sum(returned_counts) / len(returned_counts), 3)
        if returned_counts
        else None,
        "zero_candidate_queries": sum(1 for count in returned_counts if count == 0),
        "latency_ms_p50": percentile(latencies, 0.50),
        "latency_ms_p95": percentile(latencies, 0.95),
        "cross_project_candidate_count": cross_project_candidate_count,
        "vector_error_queries": vector_error_queries,
        "rerank_error_queries": rerank_error_queries,
        "per_query": per_query_diagnostics,
    }
    provider_stats_after = {
        "embedding": _provider_stats_snapshot(embedder) if kind == "hybrid" else None,
        "reranker": _provider_stats_snapshot(reranker)
        if kind != "baseline_preset"
        else None,
    }
    embedding_usage_delta = (
        _stats_delta(
            provider_stats_before["embedding"], provider_stats_after["embedding"]
        )
        if kind == "hybrid"
        else None
    )
    reranker_usage_delta = (
        _stats_delta(
            provider_stats_before["reranker"], provider_stats_after["reranker"]
        )
        if kind != "baseline_preset"
        else None
    )
    embedding_estimated_cost = _estimated_cost(
        embedding_usage_delta,
        price_per_million_tokens=embedding_price_per_1m_tokens,
    )
    reranker_estimated_cost = _estimated_cost(
        reranker_usage_delta,
        price_per_million_tokens=reranker_price_per_1m_tokens,
    )
    estimated_cost_total = (
        round(embedding_estimated_cost + reranker_estimated_cost, 6)
        if embedding_estimated_cost is not None and reranker_estimated_cost is not None
        else embedding_estimated_cost
        if reranker_estimated_cost is None and embedding_estimated_cost is not None
        else reranker_estimated_cost
    )
    latency_breakdown: dict[str, Any] = {
        "total_wall_latency_ms": {
            "p50": percentile(latencies, 0.50),
            "p95": percentile(latencies, 0.95),
        },
    }
    if query_embedding_times:
        latency_breakdown["query_embedding_ms"] = {
            "p50": percentile(query_embedding_times, 0.50),
            "p95": percentile(query_embedding_times, 0.95),
        }
        latency_breakdown["vector_search_ms"] = {
            "p50": percentile(vector_search_times, 0.50),
            "p95": percentile(vector_search_times, 0.95),
        }
    if rerank_times:
        latency_breakdown["rerank_ms"] = {
            "p50": percentile(rerank_times, 0.50),
            "p95": percentile(rerank_times, 0.95),
        }
    if stage_times:
        latency_breakdown["stage_p50_p95_ms"] = {
            key: {"p50": percentile(values, 0.50), "p95": percentile(values, 0.95)}
            for key, values in sorted(stage_times.items())
        }

    report = {
        "variant_name": variant_name,
        "description": definition.get("description"),
        "retriever_name": (
            definition["retriever_name"] if kind == "baseline_preset" else variant_name
        ),
        "retrieval_config": config,
        "retrieval_config_hash": config_hash,
        "top_k": top_k,
        "k_values": k_values,
        "metrics_available": has_judgments,
        "aggregate": aggregate,
        "slices": slices,
        "bootstrap": bootstrap,
        "diagnostics": diagnostics_summary,
        "latency_breakdown": latency_breakdown,
        "cross_project_candidate_count": cross_project_candidate_count,
        "error_cases": error_cases,
        "per_query": query_metrics,
        "index_stats": index_stats,
        "provider_usage": {
            "embedding": embedding_usage_delta,
            "reranker": reranker_usage_delta,
            "estimated_cost_embedding": embedding_estimated_cost,
            "estimated_cost_reranker": reranker_estimated_cost,
            "estimated_cost_total": estimated_cost_total,
        },
        "variant_wall_seconds": round(time.perf_counter() - variant_started, 3),
    }
    return report, trace_rows


def run_p3_evaluation(
    dataset_dir: Path,
    *,
    blocks_dir: Path | None = None,
    split: str = "all",
    top_k: int = DEFAULT_TOP_K,
    min_score: float = DEFAULT_MIN_SCORE,
    bootstrap_samples: int = 1000,
    seed: int = 42,
    variants: list[str] | None = None,
    embedder: EmbeddingProvider | None = None,
    reranker: Any | None = None,
    ml_python: str | None = None,
    embedding_provider: str = "local",
    reranker_provider: str = "local",
    external_processing_confirmed: bool = False,
    remote_settings: Settings | None = None,
    embedding_model: str | None = None,
    embedding_device: str = "auto",
    embedding_dtype: str = "auto",
    embedding_max_length: int = 512,
    embedding_batch_size: int | None = None,
    embedding_base_url: str | None = None,
    embedding_dimensions: int | None = None,
    embedding_timeout_seconds: float | None = None,
    embedding_max_retries: int | None = None,
    query_instruction: str | None = None,
    reranker_model: str | None = None,
    reranker_device: str = "auto",
    reranker_dtype: str = "auto",
    reranker_max_length: int = 512,
    reranker_batch_size: int | None = None,
    reranker_base_url: str | None = None,
    reranker_instruction: str | None = None,
    reranker_timeout_seconds: float | None = None,
    reranker_max_retries: int | None = None,
    reranker_max_documents_per_request: int | None = None,
    local_files_only: bool = True,
    rerank_pool_k: int = 12,
    p2_rerank_candidate_pool_k: int = 12,
    embedding_price_per_1m_tokens: float | None = None,
    reranker_price_per_1m_tokens: float | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    if embedding_provider not in {"local", "remote"}:
        raise DatasetError("embedding_provider must be local or remote")
    if reranker_provider not in {"local", "remote"}:
        raise DatasetError("reranker_provider must be local or remote")
    validation = validate_dataset(dataset_dir, blocks_dir=blocks_dir)
    if not validation.ok:
        raise DatasetError(
            "dataset validation failed; run validate_dataset.py first:\n"
            + "\n".join(validation.errors)
        )
    data = _load_dataset(dataset_dir, blocks_dir)
    manifest = data["manifest"]
    dataset_id = manifest["dataset_id"]
    effective_blocks_dir = blocks_dir or default_blocks_dir(dataset_id)
    parsed_docs: dict[str, Any] = {}
    for doc in data["documents"]:
        try:
            parsed_docs[doc["document_id"]] = load_parsed_document(
                doc, effective_blocks_dir
            )
        except (FileNotFoundError, DatasetError):
            continue
    queries = _filter_split(data["queries"], data["splits"], split)
    if not queries:
        raise DatasetError(f"no queries found for split {split!r}")
    selected_query_ids = {query["query_id"] for query in queries}
    judgments = data["judgments"]
    adjudicated = [
        row
        for row in judgments
        if row.get("judgment_status") == "adjudicated"
        and row["query_id"] in selected_query_ids
    ]
    judgments_by_query: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in adjudicated:
        judgments_by_query[row["query_id"]].append(row)
    all_judgments_by_query: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in judgments:
        all_judgments_by_query[row["query_id"]].append(row)
    documents_by_id = {doc["document_id"]: doc for doc in data["documents"]}
    records: list[MaterialRecord] = []
    for doc in data["documents"]:
        if doc["document_role"] != "enterprise_material":
            continue
        parsed = parsed_docs.get(doc["document_id"])
        if parsed is not None:
            records.append(
                MaterialRecord(
                    project_id=doc["project_id"], document=parsed, facts_summary=""
                )
            )

    variant_names = list(variants or VARIANT_ORDER)
    definitions = _variant_definitions(
        top_k=top_k,
        min_score=min_score,
        rerank_pool_k=rerank_pool_k,
        p2_rerank_candidate_pool_k=p2_rerank_candidate_pool_k,
    )
    unknown = [name for name in variant_names if name not in definitions]
    if unknown:
        raise DatasetError(f"unknown P3 variant(s): {unknown}")

    needs_embedding = any(
        definitions[name]["kind"] == "hybrid" for name in variant_names
    )
    needs_reranker = any(
        definitions[name]["kind"] == "p2_rerank"
        or (
            definitions[name]["kind"] == "hybrid"
            and definitions[name].get("use_reranker")
        )
        for name in variant_names
    )
    active_embedder = embedder
    active_reranker = reranker
    using_remote_embedding = needs_embedding and (
        (
            active_embedder is not None
            and bool(active_embedder.describe().get("external_provider_used"))
        )
        or (active_embedder is None and embedding_provider == "remote")
    )
    using_remote_reranker = needs_reranker and (
        (
            active_reranker is not None
            and bool(active_reranker.describe().get("external_provider_used"))
        )
        or (active_reranker is None and reranker_provider == "remote")
    )
    external_targets: list[str] = []
    if using_remote_embedding:
        external_targets.append("embedding")
    if using_remote_reranker:
        external_targets.append("reranker")
    external_decision = None
    if external_targets:
        involved_document_ids = {
            doc["document_id"]
            for doc in data["documents"]
            if doc["document_role"] == "enterprise_material"
        } | {query["tender_document_id"] for query in queries}
        external_decision = ensure_remote_processing_gate(
            data["documents"],
            involved_document_ids,
            targets=external_targets,  # type: ignore[arg-type]
            confirmed_by_cli=external_processing_confirmed,
        )

    client: P3MLClient | None = None
    remote_providers_to_close: list[Any] = []
    embedding_meta_extra: dict[str, Any] = {}
    reranker_meta_extra: dict[str, Any] = {}
    block_embedding_usage: dict[str, Any] | None = None
    block_embedding_cost: float | None = None
    try:
        settings = remote_settings or (get_settings() if external_targets else None)
        if needs_embedding and active_embedder is None:
            if embedding_provider == "remote":
                if settings is None:
                    raise RemoteProviderConfigurationError(
                        "remote embedding settings unavailable"
                    )
                active_embedder = create_remote_embedding_provider(
                    settings,
                    base_url=embedding_base_url,
                    model_id=embedding_model,
                    dimensions=embedding_dimensions,
                    timeout_seconds=embedding_timeout_seconds,
                    max_retries=embedding_max_retries,
                    batch_size=embedding_batch_size,
                    query_instruction=query_instruction,
                )
                remote_providers_to_close.append(active_embedder)
            else:
                client = P3MLClient(ml_python)
                active_embedder = WorkerEmbeddingProvider.load(
                    client,
                    model_id=embedding_model or DEFAULT_EMBEDDING_MODEL,
                    device=embedding_device,
                    dtype=embedding_dtype,
                    max_length=embedding_max_length,
                    batch_size=embedding_batch_size or 16,
                    query_instruction=query_instruction,
                    local_files_only=local_files_only,
                )
            embedding_meta_extra = dict(active_embedder.describe())
        elif active_embedder is not None:
            embedding_meta_extra = dict(active_embedder.describe())
        if needs_reranker and active_reranker is None:
            if reranker_provider == "remote":
                if settings is None:
                    raise RemoteProviderConfigurationError(
                        "remote reranker settings unavailable"
                    )
                active_reranker = create_remote_reranker(
                    settings,
                    base_url=reranker_base_url,
                    model_id=reranker_model,
                    instruction=reranker_instruction,
                    timeout_seconds=reranker_timeout_seconds,
                    max_retries=reranker_max_retries,
                    max_documents_per_request=reranker_max_documents_per_request,
                )
                remote_providers_to_close.append(active_reranker)
            else:
                if client is None:
                    client = P3MLClient(ml_python)
                active_reranker = WorkerReranker.load(
                    client,
                    model_id=reranker_model or DEFAULT_RERANKER_MODEL,
                    device=reranker_device,
                    dtype=reranker_dtype,
                    max_length=reranker_max_length,
                    batch_size=reranker_batch_size or 16,
                    local_files_only=local_files_only,
                )
            reranker_meta_extra = dict(active_reranker.describe())
        elif active_reranker is not None:
            reranker_meta_extra = dict(active_reranker.describe())

        precomputed_embeddings: dict[tuple[str, str], list[float]] | None = None
        block_embedding_seconds: float | None = None
        if needs_embedding:
            if active_embedder is None:
                raise P3MLError("embedding provider unavailable")
            blocks = collect_material_blocks(records)
            embed_stats_before = _provider_stats_snapshot(active_embedder)
            started_embed = time.perf_counter()
            vectors = active_embedder.embed_documents([block.text for block in blocks])
            block_embedding_seconds = time.perf_counter() - started_embed
            embed_stats_after = _provider_stats_snapshot(active_embedder)
            block_embedding_usage = _stats_delta(embed_stats_before, embed_stats_after)
            block_embedding_cost = _estimated_cost(
                block_embedding_usage,
                price_per_million_tokens=embedding_price_per_1m_tokens,
            )
            embedding_meta_extra = dict(active_embedder.describe())
            if len(vectors) != len(blocks):
                raise P3MLError(
                    f"embedding provider returned {len(vectors)} vectors for {len(blocks)} blocks"
                )
            precomputed_embeddings = {
                (block.document_id, block.block_id): [float(value) for value in vector]
                for block, vector in zip(blocks, vectors, strict=True)
            }

        k_values = _k_values(top_k)
        variant_reports: dict[str, Any] = {}
        all_traces: list[dict[str, Any]] = []
        for variant_name in variant_names:
            report, traces = _run_variant(
                variant_name,
                definitions[variant_name],
                data=data,
                parsed_docs=parsed_docs,
                queries=queries,
                judgments_by_query=judgments_by_query,
                all_judgments_by_query=all_judgments_by_query,
                documents_by_id=documents_by_id,
                records=records,
                embedder=active_embedder,
                precomputed_embeddings=precomputed_embeddings,
                reranker=active_reranker,
                top_k=top_k,
                min_score=min_score,
                k_values=k_values,
                bootstrap_samples=bootstrap_samples,
                seed=seed,
                embedding_price_per_1m_tokens=embedding_price_per_1m_tokens,
                reranker_price_per_1m_tokens=reranker_price_per_1m_tokens,
            )
            variant_reports[variant_name] = report
            for row in traces:
                all_traces.append({"variant_name": variant_name, **row})
    finally:
        if client is not None:
            client.close()
        for provider_instance in remote_providers_to_close:
            close = getattr(provider_instance, "close", None)
            if callable(close):
                close()

    project_count = len({query["project_id"] for query in queries})
    report_label = manifest.get("report_label") or ""
    quality_conclusion_allowed = not (
        manifest.get("status") == "pilot"
        or manifest.get("label_provenance") == "synthetic_generator"
        or project_count < 2
    )
    license_policy = {
        "embedding_provider": (
            "siliconflow_remote"
            if using_remote_embedding
            else "local_transformers_only"
            if needs_embedding
            else None
        ),
        "reranker_provider": (
            "siliconflow_remote"
            if using_remote_reranker
            else "local_transformers_only"
            if needs_reranker
            else None
        ),
        "external_provider_used": bool(external_targets),
        "local_files_only": bool(local_files_only and not external_targets),
        "external_processing": external_decision.to_dict()
        if external_decision is not None
        else None,
        "note": (
            "本次评测使用了远程 embedding/reranker（SiliconFlow）；文本发送仅限已确认许可的测试集，"
            "API key 不写入报告；远程服务用量、重试、失败与延迟见 provider_usage。"
            if external_targets
            else "原型只使用本地模型文件，requirement/material 文本仅在本地进程/本机 ML worker "
            "间传输；远程 embedding/reranker 未启用，需独立 Provider、许可闸门、超时重试、"
            "日志脱敏与数据驻留评审。"
        ),
    }
    embeddings_meta = (
        _stable_embedding_metadata(
            {
                **embedding_meta_extra,
                "dimension": (
                    active_embedder.dimension
                    if active_embedder is not None and needs_embedding
                    else None
                ),
            }
        )
        if needs_embedding and embedding_meta_extra
        else None
    )
    remote_limitations = (
        [
            "本次远程 API 试验会向 SiliconFlow 发送 query 和候选文本；"
            "当前 pilot 的 manifest 外发许可字段全部为 false，"
            "若通过 --confirm-external-processing 运行，仅代表操作者确认测试用途，"
            "不代表生产外发许可或数据驻留审查通过。"
        ]
        if external_targets
        else [
            "P3 embedding/reranker 只使用本地模型；远程服务路径未实现，也未做外发许可验证。"
        ]
    )
    report = {
        "generated_at": utc_now(),
        "dataset_id": dataset_id,
        "dataset_status": manifest.get("status"),
        "report_label": report_label,
        "label_provenance": manifest.get("label_provenance", "human_blind"),
        "evaluation_reference_date": manifest.get("evaluation_reference_date"),
        "source_revision": manifest.get("source_revision"),
        "annotation_guide_version": manifest.get("annotation_guide_version"),
        "split": split,
        "top_k": top_k,
        "k_values": k_values,
        "counts": {
            "queries": len(queries),
            "projects": project_count,
            "documents": len(data["documents"]),
            "judgments_total": len(judgments),
            "judgments_adjudicated": len(adjudicated),
            "positive_queries": sum(
                1
                for query in queries
                if query.get("pool_status") == "has_positive_evidence"
            ),
            "no_evidence_queries": sum(
                1
                for query in queries
                if query.get("pool_status") == "no_relevant_evidence_in_pool"
            ),
        },
        "quality_conclusion_allowed": quality_conclusion_allowed,
        "quality_scope_note": (
            "合成单项目 pilot：本报告只用于功能回归/方案相对比较，不能证明真实语料上的质量增益；"
            "当前不存在统计独立留出集，项目级置信区间不可用。"
            if not quality_conclusion_allowed
            else "多项目非合成留出集；仍须结合人工/领域复核与置信区间判断。"
        ),
        "license_policy": license_policy,
        "pricing": {
            "embedding_price_per_1m_tokens": embedding_price_per_1m_tokens,
            "reranker_price_per_1m_tokens": reranker_price_per_1m_tokens,
            "note": "未提供单价时 estimated_cost 字段为 null；usage token 数来自 provider 响应。",
        },
        "embedding_model": embeddings_meta,
        "reranker_model": _stable_reranker_metadata(reranker_meta_extra)
        if needs_reranker and reranker_meta_extra
        else None,
        "retrieval_build": {
            "material_blocks": len(collect_material_blocks(records))
            if needs_embedding
            else None,
            "block_embedding_seconds": round(block_embedding_seconds, 4)
            if block_embedding_seconds is not None
            else None,
            "embedding_usage": block_embedding_usage,
            "estimated_cost_embedding": block_embedding_cost,
        },
        "variants": variant_reports,
        "limitations": [
            "标注来源为 synthetic_generator 自动金标，不是人工双盲主集；不计算标注者一致性/kappa。",
            "当前数据集只有 1 个项目、15 条 query（7 条正证据、8 条无证据），不构成统计独立留出集；"
            "项目级 bootstrap 置信区间不可用。",
            "P2 Scheme A 在 pilot 上 Evidence Recall@6 已达 1.0，存在明显天花板效应，"
            "无法用该 pilot 证明方案 B/远程模型在真实语料上的质量增益。",
            *remote_limitations,
            "延迟为当前网络/本机原型测量（含远程 HTTP 往返或本地 ML worker IPC），"
            "不等同于生产容量/SLA 结论。",
        ],
    }
    return report, all_traces


def _variant_metric_row(report: dict[str, Any], *, top_k: int) -> dict[str, Any]:
    aggregate = report["aggregate"]
    row = aggregate["by_k"][str(top_k)]
    no_ev = aggregate["no_evidence"]
    latency = report["latency_breakdown"]["total_wall_latency_ms"]
    breakdown = report["latency_breakdown"]
    return {
        "evidence_recall": row.get("evidence_recall"),
        "decisive_recall": row.get("decisive_recall"),
        "requirement_success": row.get("requirement_success"),
        "joint_support_complete": row.get("joint_support_complete"),
        "mrr": aggregate.get("mrr"),
        "ndcg": row.get("ndcg"),
        "false_positive_rate": row.get("false_positive_rate"),
        "judged_coverage": row.get("judged_coverage"),
        "no_evidence_average_candidates": no_ev.get("average_candidate_count"),
        "no_evidence_false_retrieval_rate": no_ev.get("false_retrieval_rate"),
        "latency_p50_ms": latency.get("p50"),
        "latency_p95_ms": latency.get("p95"),
        "query_embedding_p50_ms": (breakdown.get("query_embedding_ms") or {}).get(
            "p50"
        ),
        "vector_search_p50_ms": (breakdown.get("vector_search_ms") or {}).get("p50"),
        "rerank_p50_ms": (breakdown.get("rerank_ms") or {}).get("p50"),
        "rerank_p95_ms": (breakdown.get("rerank_ms") or {}).get("p95"),
        "cross_project_candidate_count": report["cross_project_candidate_count"],
        "citation_grounding_rate": aggregate.get("citation_grounding_rate"),
    }


def _format_usage_line(usage: dict[str, Any] | None) -> str:
    if not usage:
        return "-"
    tokens = _usage_tokens(usage)
    return (
        f"{usage.get('requests', 0)}/"
        f"{usage.get('retries', 0)}/"
        f"{usage.get('failures', 0)}/"
        f"{tokens}"
    )


def render_markdown(report: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append(f"# P3 效果优先混合检索对照评测：{report['dataset_id']}")
    lines.append("")
    lines.append(f"- 生成时间：{report['generated_at']}")
    lines.append(
        f"- 数据版本：`{report['dataset_id']}`（status=`{report['dataset_status']}`）"
    )
    lines.append(f"- 来源 revision：`{report['source_revision']}`")
    lines.append(
        f"- 范围：{report['counts']['projects']} 个项目、{report['counts']['queries']} 条 query、"
        f"{report['counts']['documents']} 个文档；split=`{report['split']}`；"
        f"top_k={report['top_k']}"
    )
    lines.append(
        f"- 质量结论可用于真实语料判断：`{report['quality_conclusion_allowed']}`"
    )
    lines.append("")
    if report.get("report_label"):
        lines.append(f"> **报告级别**：{report['report_label']}")
        lines.append("")
    if report.get("label_provenance") == "synthetic_generator":
        lines.append(
            "> **重要说明**：本报告使用合成生成器自动金标，且为单项目 pilot，"
            "仅用于功能回归和方案相对比较，**不能证明真实语料上的质量增益**；"
            "当前没有统计独立留出集，项目级置信区间不可用。"
        )
        lines.append("")
    if not report.get("quality_conclusion_allowed", True):
        lines.append(f"> **结论边界**：{report.get('quality_scope_note')}")
        lines.append("")

    lines.append("## 1. 对照指标")
    lines.append("")
    lines.append(
        "| Variant | Recall@K | decisive Recall@K | Success@K | Joint@K | MRR | nDCG@K | "
        "FPR@K | 无证据均候选 | 无证据误召回率 | P50/P95 ms | 引用回查 | 跨项目候选 |"
    )
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|")
    for variant_name, variant in report["variants"].items():
        row = _variant_metric_row(variant, top_k=report["top_k"])
        lines.append(
            f"| `{variant_name}` | {row['evidence_recall']} | {row['decisive_recall']} | "
            f"{row['requirement_success']} | {row['joint_support_complete']} | "
            f"{row['mrr']} | {row['ndcg']} | {row['false_positive_rate']} | "
            f"{row['no_evidence_average_candidates']} | "
            f"{row['no_evidence_false_retrieval_rate']} | "
            f"{row['latency_p50_ms']}/{row['latency_p95_ms']} | "
            f"{row['citation_grounding_rate']} | {row['cross_project_candidate_count']} |"
        )
    lines.append("")
    lines.append("### 1.1 P3 变体配置与延迟分项")
    lines.append("")
    lines.append(
        "| Variant | 配置 hash | 模型（revision/device/dtype） | 总延迟 P50/P95 ms | "
        "query embedding P50 ms | vector search P50 ms | rerank P50/P95 ms | "
        "索引行数 | 索引构建 ms |"
    )
    lines.append("|---|---|---|---:|---:|---:|---|---:|---:|")
    for variant_name, variant in report["variants"].items():
        row = _variant_metric_row(variant, top_k=report["top_k"])
        index_stats = variant.get("index_stats") or {}
        vector_index = index_stats.get("vector_index") or {}
        embedding = (variant.get("retrieval_config") or {}).get("embedding") or {}
        reranker = (variant.get("retrieval_config") or {}).get("reranker") or {}
        model_bits = []
        if embedding:
            emb_rev = (
                f"@{embedding.get('model_revision')}"
                if embedding.get("model_revision")
                else ""
            )
            emb_loc = embedding.get("endpoint") or (
                f"{embedding.get('device')}/{embedding.get('dtype')}"
            )
            model_bits.append(f"emb={embedding.get('model_id')}{emb_rev} ({emb_loc})")
        if reranker:
            rr_rev = (
                f"@{reranker.get('model_revision')}"
                if reranker.get("model_revision")
                else ""
            )
            rr_loc = reranker.get("endpoint") or (
                f"{reranker.get('device')}/{reranker.get('dtype')}"
            )
            model_bits.append(f"rr={reranker.get('model_id')}{rr_rev} ({rr_loc})")
        index_build_ms = (
            round(float(vector_index.get("build_seconds", 0.0)) * 1000, 3)
            if vector_index
            else "-"
        )
        lines.append(
            f"| `{variant_name}` | `{variant['retrieval_config_hash'][:12]}` | "
            f"{'; '.join(model_bits) or '-'} | "
            f"{row['latency_p50_ms']}/{row['latency_p95_ms']} | "
            f"{row['query_embedding_p50_ms'] if row['query_embedding_p50_ms'] is not None else '-'} | "
            f"{row['vector_search_p50_ms'] if row['vector_search_p50_ms'] is not None else '-'} | "
            f"{row['rerank_p50_ms'] if row['rerank_p50_ms'] is not None else '-'}/"
            f"{row['rerank_p95_ms'] if row['rerank_p95_ms'] is not None else '-'} | "
            f"{vector_index.get('rows', '-')} | {index_build_ms} |"
        )
    lines.append("")
    lines.append("### 1.2 变体说明")
    lines.append("")
    for variant_name, variant in report["variants"].items():
        lines.append(f"- `{variant_name}`：{variant.get('description')}")
    lines.append("")
    lines.append("### 1.3 远程调用用量与成本")
    lines.append("")
    build_usage = (report.get("retrieval_build") or {}).get("embedding_usage")
    if build_usage:
        lines.append(
            "- 材料建索引 embedding 用量："
            + _format_usage_line(build_usage)
            + f"；估算成本：{(report.get('retrieval_build') or {}).get('estimated_cost_embedding')}"
        )
    has_usage = bool(build_usage) or any(
        (variant.get("provider_usage") or {}).get("embedding")
        or (variant.get("provider_usage") or {}).get("reranker")
        for variant in report["variants"].values()
    )
    if has_usage:
        lines.append("")
        lines.append(
            "| Variant | embedding 请求/重试/失败/tokens | "
            "reranker 请求/重试/失败/tokens | 估算成本（embedding/reranker/total） |"
        )
        lines.append("|---|---|---|---|")
        for variant_name, variant in report["variants"].items():
            usage = variant.get("provider_usage") or {}
            emb_usage = usage.get("embedding")
            rr_usage = usage.get("reranker")
            lines.append(
                f"| `{variant_name}` | "
                f"{_format_usage_line(emb_usage) if emb_usage else '-'} | "
                f"{_format_usage_line(rr_usage) if rr_usage else '-'} | "
                f"{usage.get('estimated_cost_embedding')}/"
                f"{usage.get('estimated_cost_reranker')}/"
                f"{usage.get('estimated_cost_total')} |"
            )
    else:
        lines.append("- 未使用远程 Provider 或 Provider 未返回 usage 统计。")
    if report.get("pricing"):
        lines.append(
            f"- 价格口径（每百万 token）：embedding="
            f"{report['pricing'].get('embedding_price_per_1m_tokens')}，reranker="
            f"{report['pricing'].get('reranker_price_per_1m_tokens')}；"
            f"{report['pricing'].get('note')}"
        )
    lines.append("")

    lines.append("## 2. 分片指标（@top_k）")
    lines.append("")
    for dimension in ("by_query_type", "by_category", "by_evidence_structure"):
        lines.append(f"### {dimension}")
        lines.append("")
        lines.append(
            "| 切片 | "
            + " | ".join(f"`{name}` Recall / MRR" for name in report["variants"])
            + " |"
        )
        lines.append("|---|" + "|".join("---" for _ in report["variants"]) + "|")
        slice_names = sorted(
            {
                key
                for variant in report["variants"].values()
                for key in (variant.get("slices", {}).get(dimension, {}) or {})
            }
        )
        for slice_name in slice_names:
            cells = []
            for variant in report["variants"].values():
                metrics = (variant.get("slices", {}).get(dimension, {}) or {}).get(
                    slice_name
                )
                if not metrics:
                    cells.append("-")
                    continue
                by_k = metrics["by_k"][str(report["top_k"])]
                cells.append(f"{by_k.get('evidence_recall')} / {metrics.get('mrr')}")
            lines.append(f"| {slice_name} | " + " | ".join(cells) + " |")
        lines.append("")

    lines.append("## 3. 诊断与错误案例")
    lines.append("")
    for variant_name, variant in report["variants"].items():
        diagnostics = variant["diagnostics"]
        total_ret: dict[str, int] = defaultdict(int)
        for row in diagnostics["per_query"]:
            for key in (
                "bm25_candidates",
                "vector_candidates",
                "vector_standalone_gated",
                "structured_candidates",
                "fused_candidates",
                "after_context_candidates",
                "after_diversity_candidates",
                "returned",
            ):
                total_ret[key] += int((row.get("diagnostics") or {}).get(key, 0) or 0)
        lines.append(f"### `{variant_name}`")
        lines.append("")
        lines.append(
            f"- 平均返回候选：{diagnostics['average_returned']}；0 候选 query："
            f"{diagnostics['zero_candidate_queries']}；跨项目候选："
            f"{diagnostics['cross_project_candidate_count']}；"
            f"vector_error query={diagnostics.get('vector_error_queries', 0)}；"
            f"rerank_error query={diagnostics.get('rerank_error_queries', 0)}"
        )
        nonzero_ret = {key: value for key, value in total_ret.items() if value}
        lines.append(
            "- 诊断计数（所有 query 求和）："
            + (", ".join(f"{key}={value}" for key, value in nonzero_ret.items()) or "-")
        )
        if variant.get("error_cases"):
            for case in variant["error_cases"][:10]:
                lines.append(f"- `{case['type']}` {case['query_id']}: {case['detail']}")
        else:
            lines.append("- 当前没有可列出的错误案例。")
        lines.append("")

    lines.append("## 4. 数据策略、许可与回退")
    lines.append("")
    license_policy = report["license_policy"]
    if license_policy.get("external_provider_used"):
        external = license_policy.get("external_processing") or {}
        lines.append(
            f"- 远程 Provider：embedding={license_policy.get('embedding_provider')}，"
            f"reranker={license_policy.get('reranker_provider')}；"
            f"`external_provider_used=True`；"
            f"外发确认：confirmed_by_cli={external.get('confirmed_by_cli')}，"
            f"manifest 未授权但被确认覆盖的文档数="
            f"{len(external.get('overridden_document_ids', []))}。"
        )
        lines.append(f"- 数据策略：{license_policy.get('note')}")
    else:
        lines.append(
            f"- embedding/reranker：local-only，"
            f"`local_files_only={license_policy['local_files_only']}`；"
            f"未调用外部 Provider。"
        )
    lines.append(
        "- 回退：P3 原型未接入默认分析路径；默认保持 P2 `bm25_scheme_a`。"
        "embedding/reranker 不可用或抛错时，检索优雅降级为剩余通道/融合排序；"
        "彻底回退时关闭 vector/reranker 配置，使用现有 `EvidenceIndex` 后端即可。"
    )
    lines.append("")
    lines.append("## 5. 已知限制")
    lines.append("")
    for limitation in report["limitations"]:
        lines.append(f"- {limitation}")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dataset", type=Path, default=DATASETS_DIR / "retrieval_pilot_v0"
    )
    parser.add_argument("--blocks-dir", type=Path, default=None)
    parser.add_argument(
        "--split",
        default="all",
        choices=["all", "train", "dev", "val", "holdout", "pilot"],
    )
    parser.add_argument("--top-k", type=int, default=DEFAULT_TOP_K)
    parser.add_argument("--min-score", type=float, default=DEFAULT_MIN_SCORE)
    parser.add_argument("--bootstrap-samples", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--variants",
        default="all",
        help=f"comma-separated variants or 'all'; available: {', '.join(VARIANT_ORDER)}",
    )
    parser.add_argument("--ml-python", default=None)
    parser.add_argument(
        "--embedding-provider",
        choices=["local", "remote"],
        default="local",
        help="local = local Transformers model; remote = SiliconFlow embedding API",
    )
    parser.add_argument(
        "--reranker-provider",
        choices=["local", "remote"],
        default="local",
        help="local = local Transformers reranker; remote = SiliconFlow rerank API",
    )
    parser.add_argument(
        "--confirm-external-processing",
        action="store_true",
        help=(
            "explicitly confirm query/material text may be sent to the remote provider; "
            "required when dataset documents have external_provider_allowed=false "
            "(e.g. current synthetic pilot). Recorded in report."
        ),
    )
    parser.add_argument("--embedding-model", default=None)
    parser.add_argument("--embedding-device", default="auto")
    parser.add_argument("--embedding-dtype", default="auto")
    parser.add_argument("--embedding-max-length", type=int, default=512)
    parser.add_argument("--embedding-batch-size", type=int, default=None)
    parser.add_argument("--embedding-base-url", default=None)
    parser.add_argument("--embedding-dimensions", type=int, default=None)
    parser.add_argument("--embedding-timeout-seconds", type=float, default=None)
    parser.add_argument("--embedding-max-retries", type=int, default=None)
    parser.add_argument("--query-instruction", default=None)
    parser.add_argument("--reranker-model", default=None)
    parser.add_argument("--reranker-device", default="auto")
    parser.add_argument("--reranker-dtype", default="auto")
    parser.add_argument("--reranker-max-length", type=int, default=512)
    parser.add_argument("--reranker-batch-size", type=int, default=None)
    parser.add_argument("--reranker-base-url", default=None)
    parser.add_argument("--reranker-instruction", default=None)
    parser.add_argument("--reranker-timeout-seconds", type=float, default=None)
    parser.add_argument("--reranker-max-retries", type=int, default=None)
    parser.add_argument("--reranker-max-documents-per-request", type=int, default=None)
    parser.add_argument("--rerank-pool-k", type=int, default=12)
    parser.add_argument("--p2-rerank-candidate-pool-k", type=int, default=12)
    parser.add_argument("--embedding-price-per-1m-tokens", type=float, default=None)
    parser.add_argument("--reranker-price-per-1m-tokens", type=float, default=None)
    parser.add_argument(
        "--allow-download",
        action="store_true",
        help="allow Hugging Face model download; default is local_files_only=True",
    )
    parser.add_argument("--output-dir", type=Path, default=REPORTS_DIR)
    parser.add_argument("--report-prefix", default=None)
    args = parser.parse_args(argv)
    if args.top_k < 1:
        parser.error("--top-k must be >= 1")
    if args.variants == "all":
        variant_names = list(VARIANT_ORDER)
    else:
        variant_names = [
            name.strip() for name in args.variants.split(",") if name.strip()
        ]
    try:
        report, traces = run_p3_evaluation(
            args.dataset,
            blocks_dir=args.blocks_dir,
            split=args.split,
            top_k=args.top_k,
            min_score=args.min_score,
            bootstrap_samples=args.bootstrap_samples,
            seed=args.seed,
            variants=variant_names,
            ml_python=args.ml_python,
            embedding_provider=args.embedding_provider,
            reranker_provider=args.reranker_provider,
            external_processing_confirmed=args.confirm_external_processing,
            embedding_model=args.embedding_model,
            embedding_device=args.embedding_device,
            embedding_dtype=args.embedding_dtype,
            embedding_max_length=args.embedding_max_length,
            embedding_batch_size=args.embedding_batch_size,
            embedding_base_url=args.embedding_base_url,
            embedding_dimensions=args.embedding_dimensions,
            embedding_timeout_seconds=args.embedding_timeout_seconds,
            embedding_max_retries=args.embedding_max_retries,
            query_instruction=args.query_instruction,
            reranker_model=args.reranker_model,
            reranker_device=args.reranker_device,
            reranker_dtype=args.reranker_dtype,
            reranker_max_length=args.reranker_max_length,
            reranker_batch_size=args.reranker_batch_size,
            reranker_base_url=args.reranker_base_url,
            reranker_instruction=args.reranker_instruction,
            reranker_timeout_seconds=args.reranker_timeout_seconds,
            reranker_max_retries=args.reranker_max_retries,
            reranker_max_documents_per_request=args.reranker_max_documents_per_request,
            rerank_pool_k=args.rerank_pool_k,
            p2_rerank_candidate_pool_k=args.p2_rerank_candidate_pool_k,
            embedding_price_per_1m_tokens=args.embedding_price_per_1m_tokens,
            reranker_price_per_1m_tokens=args.reranker_price_per_1m_tokens,
            local_files_only=not args.allow_download,
        )
    except (
        DatasetError,
        P3MLError,
        FileNotFoundError,
        ExternalProcessingDenied,
        RemoteProviderConfigurationError,
        RemoteProviderRequestError,
    ) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    prefix = args.report_prefix or f"{report['dataset_id']}_p3_hybrid_comparison"
    args.output_dir.mkdir(parents=True, exist_ok=True)
    json_path = args.output_dir / f"{prefix}.json"
    md_path = args.output_dir / f"{prefix}.md"
    trace_path = args.output_dir / f"{prefix}_trace.jsonl"
    write_json(json_path, report)
    md_path.write_text(render_markdown(report), encoding="utf-8")
    write_jsonl(trace_path, traces)
    print(
        f"[OK] {report['dataset_id']} variants={len(report['variants'])} "
        f"queries={report['counts']['queries']} quality_conclusion_allowed="
        f"{report['quality_conclusion_allowed']}"
    )
    print(f"report: {json_path}")
    print(f"markdown: {md_path}")
    print(f"trace: {trace_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
