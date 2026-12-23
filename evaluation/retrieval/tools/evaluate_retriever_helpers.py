"""Slice, diagnostics and error-case helpers for evaluate_retriever.py."""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any

from retrieval_metrics import (
    aggregate_query_metrics,
    build_evidence_groups,
    group_hit_rank,
)


def query_aux_flags(
    query: dict[str, Any], judgments_for_query: list[dict[str, Any]]
) -> dict[str, Any]:
    groups = build_evidence_groups(judgments_for_query).get(query["query_id"], [])
    relation_types = sorted(
        {
            group.get("relation_type", "none")
            for group in groups
            if group.get("relation_type") and group.get("relation_type") != "none"
        }
    )
    multi_document = any(len(group["document_ids"]) > 1 for group in groups)
    has_table_or_ocr = False
    for group in groups:
        for span in group["spans"]:
            if span.get("span_type") in {"table_row", "table_cells"}:
                has_table_or_ocr = True
            if span.get("quality_flags"):
                has_table_or_ocr = True
    has_contradicts = any(
        group["grade"] >= 2
        and group.get("decision_polarity") in {"contradicts", "mixed"}
        for group in groups
    )
    return {
        "has_gold": bool(groups),
        "relation_types": relation_types,
        "is_multi_document": multi_document,
        "has_table_or_ocr_evidence": has_table_or_ocr,
        "has_contradicts_or_mixed": has_contradicts,
    }


def build_slices(
    query_metrics: list[dict[str, Any]],
    queries: list[dict[str, Any]],
    k_values: list[int],
) -> dict[str, dict[str, Any]]:
    queries_by_id = {query["query_id"]: query for query in queries}
    dimensions: dict[str, dict[str, list[dict[str, Any]]]] = {
        "by_category": defaultdict(list),
        "by_mandatory": defaultdict(list),
        "by_query_type": defaultdict(list),
        "by_expected_material_type": defaultdict(list),
        "by_evidence_structure": defaultdict(list),
        "by_table_or_ocr": defaultdict(list),
        "by_decision_polarity": defaultdict(list),
    }
    for metric in query_metrics:
        query = queries_by_id[metric["query_id"]]
        flags = metric.get("auxiliary_flags", {})
        dimensions["by_category"][str(query.get("category") or "unknown")].append(metric)
        dimensions["by_mandatory"][
            "mandatory" if query.get("mandatory") else "non_mandatory"
        ].append(metric)
        if metric.get("no_evidence") is not None:
            query_type = "no_evidence"
        elif metric.get("has_positive_evidence"):
            query_type = "positive_evidence"
        else:
            query_type = "no_gold"
        dimensions["by_query_type"][query_type].append(metric)
        for material_type in query.get("expected_material_types", []):
            dimensions["by_expected_material_type"][material_type].append(metric)
        if not flags.get("has_gold"):
            structure = "no_gold"
            table_or_ocr = "no_gold"
            polarity = "no_positive_gold"
        else:
            structure = (
                "multi_document" if flags.get("is_multi_document") else "single_document"
            )
            table_or_ocr = (
                "table_or_ocr" if flags.get("has_table_or_ocr_evidence") else "plain_text"
            )
            polarity = (
                "contains_contradicts_or_mixed"
                if flags.get("has_contradicts_or_mixed")
                else "supports_only"
            )
        dimensions["by_evidence_structure"][structure].append(metric)
        dimensions["by_table_or_ocr"][table_or_ocr].append(metric)
        dimensions["by_decision_polarity"][polarity].append(metric)

    result: dict[str, dict[str, Any]] = {}
    for dimension, buckets in dimensions.items():
        result[dimension] = {}
        for key in sorted(buckets):
            result[dimension][key] = aggregate_query_metrics(buckets[key], k_values)
    return result


def percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        value = ordered[lower]
    else:
        weight = position - lower
        value = ordered[lower] * (1 - weight) + ordered[upper] * weight
    return round(value, 3)


def diagnostics_summary(
    per_query_diagnostics: list[dict[str, Any]], latencies: list[float]
) -> dict[str, Any]:
    filter_keys = [
        "total_blocks",
        "excluded_project",
        "excluded_material_type",
        "excluded_strong_term_document",
        "eligible_blocks",
        "excluded_below_min_score",
        "excluded_no_matched_terms",
        "excluded_strong_term_block",
        "truncated_by_top_k",
        "returned",
        "strong_term_fallback_candidates",
        "material_type_fallback_candidates",
        "structured_boosted_candidates",
        "diversity_suppressed",
        "diversity_backfilled",
        "context_expanded_candidates",
        "deduplicated_candidates",
    ]
    totals = {key: 0 for key in filter_keys}
    for row in per_query_diagnostics:
        diag = row["diagnostics"]
        for key in filter_keys:
            totals[key] += int(diag.get(key, 0))
    returned = [row["returned"] for row in per_query_diagnostics]
    return {
        "average_returned": round(sum(returned) / len(returned), 3) if returned else None,
        "zero_candidate_queries": sum(1 for count in returned if count == 0),
        "latency_ms_p50": percentile(latencies, 0.50),
        "latency_ms_p95": percentile(latencies, 0.95),
        "filter_totals": totals,
        "per_query": per_query_diagnostics,
    }


def collect_error_cases(
    queries: list[dict[str, Any]],
    query_metrics: list[dict[str, Any]],
    trace_rows: list[dict[str, Any]],
    adjudicated_judgments: list[dict[str, Any]],
    *,
    top_k: int,
) -> list[dict[str, Any]]:
    trace_by_query = {row["query_id"]: row for row in trace_rows}
    metrics_by_query = {row["query_id"]: row for row in query_metrics}
    cases: list[dict[str, Any]] = []

    if not adjudicated_judgments:
        for query in queries:
            metric = metrics_by_query[query["query_id"]]
            if metric["returned_count"] == 0:
                diag = trace_by_query[query["query_id"]]["diagnostics"]
                cases.append(
                    {
                        "type": "no_candidates",
                        "query_id": query["query_id"],
                        "detail": (
                            "0 candidates; "
                            f"strong_term_doc_excluded={diag['excluded_strong_term_document']}, "
                            f"material_type_excluded={diag['excluded_material_type']}, "
                            f"below_min_score={diag['excluded_below_min_score']}"
                        ),
                    }
                )
        return cases[:20]

    judgments_by_query: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in adjudicated_judgments:
        judgments_by_query[row["query_id"]].append(row)
    missed_cases: list[dict[str, Any]] = []
    low_rank_cases: list[dict[str, Any]] = []
    no_evidence_cases: list[dict[str, Any]] = []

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
                missed_cases.append(
                    {
                        "type": "missed_evidence",
                        "query_id": query_id,
                        "detail": (
                            f"missed group {group['evidence_group_id']} "
                            f"(grade={group['grade']}, docs={group['document_ids']}, "
                            f"rank={rank})"
                        ),
                    }
                )
        if positive_groups and metric.get("mrr") is not None:
            first_rank = round(1 / metric["mrr"]) if metric["mrr"] > 0 else None
            if first_rank is not None and first_rank > 1:
                low_rank_cases.append(
                    {
                        "type": "low_rank",
                        "query_id": query_id,
                        "detail": f"first relevant candidate rank={first_rank}",
                    }
                )
        no_ev = metric.get("no_evidence")
        if no_ev and no_ev["candidate_count"] > 0:
            no_evidence_cases.append(
                {
                    "type": "no_evidence_false_retrieval",
                    "query_id": query_id,
                    "detail": (
                        f"returned {no_ev['candidate_count']} candidates, "
                        f"judged_false={no_ev['judged_false_count']}"
                    ),
                }
            )
    cases.extend(missed_cases)
    cases.extend(low_rank_cases)
    cases.extend(no_evidence_cases)
    return cases[:20]
