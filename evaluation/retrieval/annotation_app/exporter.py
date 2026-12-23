"""Export adjudicated annotation results back to a retrieval dataset."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from dataset_loader import read_jsonl
from storage import AnnotationStore


def _final_judgment_record(
    row: dict[str, Any], dataset: dict[str, Any]
) -> dict[str, Any]:
    document = dataset["documents"][row["document_id"]]
    version = dataset["manifest"].get("annotation_guide_version", "1.0.0")
    return {
        "query_id": row["query_id"],
        "evidence_group_id": row["evidence_group_id"],
        "document_id": row["document_id"],
        "document_sha256": document["sha256"],
        "relevance_grade": row["relevance_grade"],
        "decision_polarity": row["decision_polarity"],
        "relation_type": row["relation_type"],
        "joint_support": bool(row["joint_support"]),
        "spans": row["spans"],
        "negative_reason": row["negative_reason"],
        "judgment_status": row["judgment_status"],
        "annotation_note": row["annotation_note"],
        "annotator_ids": ["annotator_a", "annotator_b"],
        "reviewer_id": "reviewer",
        "annotation_version": version,
    }


def build_export_payload(
    dataset: dict[str, Any], store: AnnotationStore
) -> dict[str, Any]:
    manifest = dict(dataset["manifest"])
    dataset_dir = Path(dataset["dataset_dir"])
    version = manifest.get("annotation_guide_version", "1.0.0")
    final_rows = store.list_judgments(owner_role="adjudicated")
    final_by_query: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in final_rows:
        final_by_query[row["query_id"]].append(row)
    final_pool_reviews = {
        row["query_id"]: row
        for row in store.list_pool_reviews(owner_role="adjudicated")
    }

    judgments: list[dict[str, Any]] = []
    for row in sorted(
        final_rows,
        key=lambda item: (
            item["query_id"],
            item["evidence_group_id"],
            item["document_id"],
        ),
    ):
        judgments.append(_final_judgment_record(row, dataset))

    updated_queries: list[dict[str, Any]] = []
    complete_query_ids: list[str] = []
    incomplete_queries: list[dict[str, Any]] = []
    for query in dataset["queries"]:
        query_id = query["query_id"]
        updated = dict(query)
        docs_with_final = {
            row["document_id"] for row in final_by_query.get(query_id, [])
        }
        missing_docs = sorted(set(query["pool_document_ids"]) - docs_with_final)
        if not missing_docs:
            complete_query_ids.append(query_id)
            review = final_pool_reviews.get(query_id)
            updated["annotation_status"] = "adjudicated"
            updated["annotator_ids"] = ["annotator_a", "annotator_b"]
            updated["reviewer_id"] = "reviewer"
            updated["annotation_version"] = version
            if review is not None:
                pool_status = review["pool_status"]
                updated["pool_status"] = pool_status
                updated["pool_document_ids"] = list(query["pool_document_ids"])
                updated["pool_frozen_at"] = (
                    query.get("pool_frozen_at") or review["updated_at"][:10]
                )
                updated["adjudicator_id"] = "reviewer"
                updated["adjudication_note"] = (
                    review.get("note") or query.get("adjudication_note")
                )
            else:
                has_positive = any(
                    row["relevance_grade"] >= 2
                    for row in final_by_query.get(query_id, [])
                )
                updated["pool_status"] = (
                    "has_positive_evidence" if has_positive else "pending_review"
                )
        else:
            incomplete_queries.append(
                {"query_id": query_id, "missing_document_ids": missing_docs}
            )
        updated_queries.append(updated)

    dataset_documents = (
        read_jsonl(dataset_dir / "documents.jsonl")
        if (dataset_dir / "documents.jsonl").is_file()
        else list(dataset["documents"].values())
    )
    documents_count = len(dataset_documents)
    projects = {row["project_id"] for row in dataset_documents} | {
        query["project_id"] for query in updated_queries
    }
    evidence_groups = {
        (row["query_id"], row["evidence_group_id"]) for row in judgments
    }
    manifest["counts"] = {
        "projects": len(projects),
        "queries": len(updated_queries),
        "documents": documents_count,
        "evidence_groups": len(evidence_groups),
        "judgments": len(judgments),
    }
    return {
        "dataset_id": dataset["dataset_id"],
        "manifest": manifest,
        "queries": updated_queries,
        "judgments": judgments,
        "complete_query_ids": complete_query_ids,
        "incomplete_queries": incomplete_queries,
        "stats": {
            "adjudicated_judgments": len(judgments),
            "adjudicated_evidence_groups": len(evidence_groups),
            "complete_queries": len(complete_query_ids),
            "total_queries": len(updated_queries),
            "annotator_a_judgments": len(
                store.list_judgments(owner_role="annotator_a")
            ),
            "annotator_b_judgments": len(
                store.list_judgments(owner_role="annotator_b")
            ),
        },
    }


def write_export_payload(dataset_dir: Path, payload: dict[str, Any]) -> None:
    dataset_dir.mkdir(parents=True, exist_ok=True)
    (dataset_dir / "manifest.json").write_text(
        json.dumps(payload["manifest"], ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    with (dataset_dir / "queries.jsonl").open("w", encoding="utf-8") as handle:
        for row in payload["queries"]:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    with (dataset_dir / "judgments.jsonl").open("w", encoding="utf-8") as handle:
        for row in payload["judgments"]:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
