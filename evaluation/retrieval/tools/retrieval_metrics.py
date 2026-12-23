"""Pure retrieval metric helpers for P0 evaluation.

Candidate unit: a ranked block/window candidate. Gold unit: an evidence group
built from one or more adjudicated judgment items. A candidate hits a span when
document_id, page_number and at least one block_id match. Non-joint groups count
as hit when any span is hit; joint groups count only when every required span
has been hit (completion rank = max over first-hit ranks).
"""

from __future__ import annotations

import math
import random
from collections import defaultdict
from typing import Any

HIGH_COVERAGE_THRESHOLD = 0.8


def build_evidence_groups(judgments: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Group adjudicated/uncertain judgment items by query and evidence group.

    Only ``judgment_status == "adjudicated"`` rows are used for gold metrics; the
    caller decides whether to pass filtered rows.
    """

    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in judgments:
        grouped[(row["query_id"], row["evidence_group_id"])].append(row)

    by_query: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for (query_id, group_id), items in grouped.items():
        spans: list[dict[str, Any]] = []
        for item in items:
            for span in item.get("spans", []):
                spans.append(
                    {
                        "document_id": item["document_id"],
                        "page_number": span["page_number"],
                        "block_ids": list(span["block_ids"]),
                        "quote": span["quote"],
                        "span_type": span["span_type"],
                        "quality_flags": list(span.get("quality_flags", [])),
                    }
                )
        grades = [int(item["relevance_grade"]) for item in items]
        by_query[query_id].append(
            {
                "query_id": query_id,
                "evidence_group_id": group_id,
                "grade": max(grades),
                "decision_polarity": items[0].get("decision_polarity", "unknown"),
                "relation_type": items[0].get("relation_type", "none"),
                "joint_support": any(bool(item.get("joint_support")) for item in items),
                "document_ids": sorted({item["document_id"] for item in items}),
                "spans": spans,
                "items": items,
            }
        )
    for groups in by_query.values():
        groups.sort(key=lambda item: item["evidence_group_id"])
    return dict(by_query)


def candidate_hits_span(candidate: dict[str, Any], span: dict[str, Any]) -> bool:
    if candidate.get("document_id") != span["document_id"]:
        return False
    if candidate.get("page_number") != span["page_number"]:
        return False
    candidate_blocks = set(candidate.get("block_ids", []))
    return bool(candidate_blocks & set(span["block_ids"]))


def _first_span_rank(candidates: list[dict[str, Any]], spans: list[dict[str, Any]]) -> int | None:
    for rank, candidate in enumerate(candidates, start=1):
        if any(candidate_hits_span(candidate, span) for span in spans):
            return rank
    return None


def _joint_completion_rank(
    candidates: list[dict[str, Any]], spans: list[dict[str, Any]]
) -> int | None:
    if not spans:
        return None
    required_ranks: list[int] = []
    for span in spans:
        first = None
        for rank, candidate in enumerate(candidates, start=1):
            if candidate_hits_span(candidate, span):
                first = rank
                break
        if first is None:
            return None
        required_ranks.append(first)
    return max(required_ranks)


def group_hit_rank(candidates: list[dict[str, Any]], group: dict[str, Any]) -> int | None:
    if group["joint_support"]:
        return _joint_completion_rank(candidates, group["spans"])
    return _first_span_rank(candidates, group["spans"])


def _graded_candidates(
    candidates: list[dict[str, Any]],
    groups: list[dict[str, Any]],
    judgments_for_query: list[dict[str, Any]],
    k: int,
) -> tuple[list[int | None], int, int, int]:
    """Return (grades per top-k candidate, judged_count, returned_count, grade0_count).

    ``None`` means unjudged (not automatically 0). A candidate matching one or
    more graded evidence groups gets the max grade of the groups it newly hits;
    otherwise a document with an adjudicated grade-0 judgment is judged 0.
    """

    top = candidates[:k]
    positive_groups = [group for group in groups if group["grade"] >= 1]
    negative_docs = {
        row["document_id"]
        for row in judgments_for_query
        if int(row["relevance_grade"]) == 0
    }
    seen_groups: set[str] = set()
    grades: list[int | None] = []
    judged_count = 0
    grade0_count = 0

    for candidate in top:
        matched_groups = [
            group
            for group in positive_groups
            if any(candidate_hits_span(candidate, span) for span in group["spans"])
        ]
        # Deduplicate groups per candidate while preserving deterministic order.
        unique_groups: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        for group in matched_groups:
            group_id = group["evidence_group_id"]
            if group_id not in seen_ids:
                seen_ids.add(group_id)
                unique_groups.append(group)
        new_groups = [
            group
            for group in unique_groups
            if group["evidence_group_id"] not in seen_groups
        ]
        if new_groups:
            for group in new_groups:
                seen_groups.add(group["evidence_group_id"])
            grade = max(group["grade"] for group in new_groups)
            grades.append(grade)
            judged_count += 1
        elif candidate.get("document_id") in negative_docs:
            grades.append(0)
            judged_count += 1
            grade0_count += 1
        else:
            grades.append(None)
    return grades, judged_count, len(top), grade0_count


def _ndcg_at_k(
    candidates: list[dict[str, Any]],
    groups: list[dict[str, Any]],
    judgments_for_query: list[dict[str, Any]],
    k: int,
) -> tuple[float | None, float | None, int]:
    if not candidates[:k]:
        return None, None, 0
    grades, judged_count, returned_count, _ = _graded_candidates(
        candidates, groups, judgments_for_query, k
    )
    coverage = judged_count / returned_count if returned_count else None
    ideal_grades = sorted(
        (
            group["grade"]
            for group in groups
            if group["grade"] >= 1
        ),
        reverse=True,
    )[:k]
    idcg = sum(
        grade / math.log2(index + 2)
        for index, grade in enumerate(ideal_grades)
        if grade > 0
    )
    if idcg <= 0:
        return None, coverage, judged_count
    dcg = 0.0
    for rank, grade in enumerate(grades, start=1):
        if grade is None or grade <= 0:
            continue
        dcg += grade / math.log2(rank + 1)
    return round(dcg / idcg, 6), coverage, judged_count


def evaluate_query(
    query: dict[str, Any],
    candidates: list[dict[str, Any]],
    judgments: list[dict[str, Any]],
    *,
    k_values: list[int],
) -> dict[str, Any]:
    """Compute retrieval metrics for one query.

    ``judgments`` must already be filtered to adjudicated rows for this query.
    """

    groups = build_evidence_groups(judgments).get(query["query_id"], [])
    positive_groups = [group for group in groups if group["grade"] >= 2]
    decisive_groups = [group for group in groups if group["grade"] == 3]
    joint_positive_groups = [
        group for group in positive_groups if group["joint_support"]
    ]
    gold_documents = sorted(
        {span["document_id"] for group in positive_groups for span in group["spans"]}
    )
    gold_spans_by_document: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for group in positive_groups:
        for span in group["spans"]:
            gold_spans_by_document[span["document_id"]].append(span)

    hit_ranks = {
        group["evidence_group_id"]: group_hit_rank(candidates, group)
        for group in positive_groups
    }
    decisive_hit_ranks = {
        group["evidence_group_id"]: group_hit_rank(candidates, group)
        for group in decisive_groups
    }
    first_relevant_rank = min(
        (rank for rank in hit_ranks.values() if rank is not None),
        default=None,
    )
    mrr = (1.0 / first_relevant_rank) if first_relevant_rank is not None else (
        0.0 if positive_groups else None
    )

    by_k: dict[str, dict[str, Any]] = {}
    for k in k_values:
        if positive_groups:
            recall = sum(
                1 for rank in hit_ranks.values() if rank is not None and rank <= k
            ) / len(positive_groups)
            success = 1.0 if any(
                rank is not None and rank <= k for rank in hit_ranks.values()
            ) else 0.0
        else:
            recall = None
            success = None
        if decisive_groups:
            decisive_recall = sum(
                1 for rank in decisive_hit_ranks.values() if rank is not None and rank <= k
            ) / len(decisive_groups)
        else:
            decisive_recall = None
        if joint_positive_groups:
            joint_complete = sum(
                1
                for group in joint_positive_groups
                if hit_ranks[group["evidence_group_id"]] is not None
                and hit_ranks[group["evidence_group_id"]] <= k
            ) / len(joint_positive_groups)
        else:
            joint_complete = None

        top = candidates[:k]
        candidate_documents = {candidate["document_id"] for candidate in top}
        hit_gold_documents = [
            doc_id for doc_id in gold_documents if doc_id in candidate_documents
        ]
        if gold_documents:
            document_recall = len(hit_gold_documents) / len(gold_documents)
            document_success = 1.0 if hit_gold_documents else 0.0
            wrong_block_only_documents = []
            for doc_id in hit_gold_documents:
                overlaps_gold_span = any(
                    candidate["document_id"] == doc_id
                    and candidate_hits_span(
                        candidate,
                        {
                            **span,
                            "document_id": doc_id,
                        },
                    )
                    for candidate in top
                    for span in gold_spans_by_document[doc_id]
                )
                if not overlaps_gold_span:
                    wrong_block_only_documents.append(doc_id)
            document_hit_without_evidence_block = (
                bool(hit_gold_documents) and success == 0.0
            )
        else:
            document_recall = None
            document_success = None
            wrong_block_only_documents = []
            document_hit_without_evidence_block = None

        ndcg, coverage, judged_count = _ndcg_at_k(candidates, groups, judgments, k)
        _, _, returned_count, grade0_count = _graded_candidates(
            candidates, groups, judgments, k
        )
        fpr = (grade0_count / judged_count) if judged_count > 0 else None
        high_cov_fpr = (
            fpr
            if (
                fpr is not None
                and coverage is not None
                and coverage >= HIGH_COVERAGE_THRESHOLD
            )
            else None
        )
        by_k[str(k)] = {
            "evidence_recall": round(recall, 6) if recall is not None else None,
            "decisive_recall": (
                round(decisive_recall, 6) if decisive_recall is not None else None
            ),
            "requirement_success": (
                round(success, 6) if success is not None else None
            ),
            "joint_support_complete": (
                round(joint_complete, 6) if joint_complete is not None else None
            ),
            "gold_document_count": len(gold_documents),
            "document_recall": (
                round(document_recall, 6) if document_recall is not None else None
            ),
            "document_success": (
                round(document_success, 6) if document_success is not None else None
            ),
            "hit_gold_document_ids": hit_gold_documents,
            "wrong_block_only_gold_document_ids": wrong_block_only_documents,
            "wrong_block_only_gold_document_count": len(wrong_block_only_documents),
            "document_hit_without_evidence_block": document_hit_without_evidence_block,
            "ndcg": ndcg,
            "judged_coverage": round(coverage, 6) if coverage is not None else None,
            "judged_candidate_count": judged_count,
            "returned_count": returned_count,
            "false_positive_rate": round(fpr, 6) if fpr is not None else None,
            "high_coverage_false_positive_rate": (
                round(high_cov_fpr, 6) if high_cov_fpr is not None else None
            ),
        }

    no_evidence = None
    if (
        query.get("pool_status") == "no_relevant_evidence_in_pool"
        and not positive_groups
    ):
        _, judged_count, returned_count, grade0_count = _graded_candidates(
            candidates, groups, judgments, len(candidates)
        )
        no_evidence = {
            "candidate_count": returned_count,
            "judged_candidate_count": judged_count,
            "judged_false_count": grade0_count,
            "false_retrieval_rate": (
                round(grade0_count / judged_count, 6) if judged_count > 0 else None
            ),
        }

    return {
        "query_id": query["query_id"],
        "project_id": query["project_id"],
        "category": query.get("category"),
        "mandatory": bool(query.get("mandatory")),
        "pool_status": query.get("pool_status"),
        "has_positive_evidence": bool(positive_groups),
        "positive_group_count": len(positive_groups),
        "decisive_group_count": len(decisive_groups),
        "gold_document_ids": gold_documents,
        "returned_count": len(candidates),
        "mrr": round(mrr, 6) if mrr is not None else None,
        "by_k": by_k,
        "no_evidence": no_evidence,
    }


def citation_grounding_rate(
    candidates: list[dict[str, Any]], parsed_documents: dict[str, Any]
) -> tuple[float | None, int, int]:
    """Check returned candidate document/page/block locators against parsed docs."""

    if not candidates:
        return None, 0, 0
    grounded = 0
    for candidate in candidates:
        parsed = parsed_documents.get(candidate["document_id"])
        if parsed is None:
            continue
        page = next(
            (item for item in parsed.pages if item.page_number == candidate["page_number"]),
            None,
        )
        if page is None:
            continue
        block_ids = set(candidate.get("block_ids", []))
        page_ids = {block.block_id for block in page.blocks}
        if block_ids and block_ids <= page_ids:
            grounded += 1
    return grounded / len(candidates), grounded, len(candidates)


def _mean_or_none(values: list[float | None]) -> float | None:
    present = [value for value in values if value is not None]
    if not present:
        return None
    return round(sum(present) / len(present), 6)


def aggregate_query_metrics(
    query_metrics: list[dict[str, Any]], k_values: list[int]
) -> dict[str, Any]:
    """Macro-average query metrics overall and for diagnostics."""

    positive = [item for item in query_metrics if item["has_positive_evidence"]]
    no_evidence = [
        item for item in query_metrics if item.get("no_evidence") is not None
    ]
    result: dict[str, Any] = {
        "query_count": len(query_metrics),
        "positive_query_count": len(positive),
        "no_evidence_query_count": len(no_evidence),
        "mrr": _mean_or_none([item["mrr"] for item in positive]),
        "average_returned_candidates": _mean_or_none(
            [float(item["returned_count"]) for item in query_metrics]
        ),
        "by_k": {},
        "no_evidence": {
            "query_count": len(no_evidence),
            "average_candidate_count": _mean_or_none(
                [float(item["no_evidence"]["candidate_count"]) for item in no_evidence]
            ),
            "false_retrieval_rate": _mean_or_none(
                [item["no_evidence"]["false_retrieval_rate"] for item in no_evidence]
            ),
        },
        "citation_grounding_rate": _mean_or_none(
            [item.get("citation_grounding_rate") for item in query_metrics]
        ),
    }
    for k in k_values:
        key = str(k)
        rows = [item["by_k"][key] for item in query_metrics]
        positive_rows = [row for row in rows if row["gold_document_count"] > 0]
        result["by_k"][key] = {
            "evidence_recall": _mean_or_none([row["evidence_recall"] for row in rows]),
            "decisive_recall": _mean_or_none([row["decisive_recall"] for row in rows]),
            "requirement_success": _mean_or_none(
                [row["requirement_success"] for row in rows]
            ),
            "joint_support_complete": _mean_or_none(
                [row["joint_support_complete"] for row in rows]
            ),
            "document_recall": _mean_or_none(
                [row["document_recall"] for row in positive_rows]
            ),
            "document_success": _mean_or_none(
                [row["document_success"] for row in positive_rows]
            ),
            "document_hit_without_evidence_block_queries": sum(
                1
                for row in positive_rows
                if row["document_hit_without_evidence_block"]
            ),
            "wrong_block_only_gold_document_queries": sum(
                1
                for row in positive_rows
                if row["wrong_block_only_gold_document_count"] > 0
            ),
            "average_wrong_block_only_gold_documents": _mean_or_none(
                [
                    float(row["wrong_block_only_gold_document_count"])
                    for row in positive_rows
                ]
            ),
            "ndcg": _mean_or_none([row["ndcg"] for row in rows]),
            "judged_coverage": _mean_or_none([row["judged_coverage"] for row in rows]),
            "false_positive_rate": _mean_or_none(
                [row["false_positive_rate"] for row in rows]
            ),
            "high_coverage_false_positive_rate": _mean_or_none(
                [row["high_coverage_false_positive_rate"] for row in rows]
            ),
        }
    return result


def _quantile(sorted_values: list[float], fraction: float) -> float:
    if not sorted_values:
        return float("nan")
    position = (len(sorted_values) - 1) * fraction
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return sorted_values[lower]
    weight = position - lower
    return sorted_values[lower] * (1 - weight) + sorted_values[upper] * weight


def bootstrap_project_ci(
    query_metrics: list[dict[str, Any]],
    k_values: list[int],
    *,
    n_boot: int = 1000,
    seed: int = 42,
) -> dict[str, Any]:
    """Project-level bootstrap 95% CI for headline metrics.

    With fewer than two projects the interval is returned as null because a
    project-level bootstrap cannot be informative.
    """

    projects: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in query_metrics:
        projects[item["project_id"]].append(item)
    project_ids = sorted(projects)
    if len(project_ids) < 2:
        return {
            "n_projects": len(project_ids),
            "n_boot": 0,
            "note": "fewer than two projects; project-level CI not informative",
            "intervals": {},
        }

    targets: dict[str, float] = {}
    if any(item["has_positive_evidence"] for item in query_metrics):
        targets["mrr"] = 0.0
    for k in k_values:
        key = str(k)
        if any(item["has_positive_evidence"] for item in query_metrics):
            targets[f"evidence_recall@{k}"] = 0.0
            targets[f"decisive_recall@{k}"] = 0.0
            targets[f"requirement_success@{k}"] = 0.0
            targets[f"ndcg@{k}"] = 0.0

    rng = random.Random(seed)
    samples: dict[str, list[float]] = {name: [] for name in targets}
    for _ in range(n_boot):
        sampled_projects = [rng.choice(project_ids) for _ in project_ids]
        sampled_queries = [
            item for project_id in sampled_projects for item in projects[project_id]
        ]
        positive = [item for item in sampled_queries if item["has_positive_evidence"]]
        if positive:
            value = _mean_or_none([item["mrr"] for item in positive])
            if value is not None and "mrr" in samples:
                samples["mrr"].append(value)
        for k in k_values:
            key = str(k)
            rows = [item["by_k"][key] for item in sampled_queries]
            for metric_name, field_name in (
                ("evidence_recall", "evidence_recall"),
                ("decisive_recall", "decisive_recall"),
                ("requirement_success", "requirement_success"),
                ("ndcg", "ndcg"),
            ):
                target = f"{metric_name}@{k}"
                if target not in samples:
                    continue
                value = _mean_or_none([row[field_name] for row in rows])
                if value is not None:
                    samples[target].append(value)

    intervals: dict[str, dict[str, float]] = {}
    for name, values in samples.items():
        if not values:
            continue
        ordered = sorted(values)
        intervals[name] = {
            "low": round(_quantile(ordered, 0.025), 6),
            "high": round(_quantile(ordered, 0.975), 6),
        }
    return {
        "n_projects": len(project_ids),
        "n_boot": n_boot,
        "seed": seed,
        "note": "project-level bootstrap resampling with replacement",
        "intervals": intervals,
    }
