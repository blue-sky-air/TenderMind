"""Pure offline tests for monitor_retrieval_quality.py.

All fixture data is synthetic; no real tender/material text is embedded here.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
TOOLS_DIR = REPO_ROOT / "evaluation" / "retrieval" / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import monitor_retrieval_quality as monitor  # noqa: E402
from _common import load_jsonl, write_json, write_jsonl  # noqa: E402


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make_document(
    doc_id: str,
    *,
    project_id: str = "proj_a",
    material_type: str = "business_license",
    role: str = "enterprise_material",
) -> dict[str, Any]:
    return {
        "document_id": doc_id,
        "project_id": project_id,
        "document_role": role,
        "material_type": material_type,
        "title": "fixture document",
        "file_name": f"{doc_id}.pdf",
        "local_path": f"missing/{doc_id}.pdf",
        "sha256": "a" * 64,
        "page_count": 1,
        "data_origin": "synthetic",
        "synthetic": True,
        "public_source_url": None,
        "original_license": "test_only",
        "can_local_view_by_named_reviewers": True,
        "external_provider_allowed": False,
        "annotation_text_commit_allowed": True,
        "license_note": "synthetic test fixture; no real text",
        "template_group_id": None,
        "ocr_variant_group_id": None,
    }


def make_query(
    query_id: str,
    *,
    project_id: str = "proj_a",
    category: str = "qualification",
    pool_status: str | None = "has_positive_evidence",
    **extra: Any,
) -> dict[str, Any]:
    query = {
        "query_id": query_id,
        "query_group_id": query_id,
        "project_id": project_id,
        "tender_document_id": f"{project_id}_tender",
        "tender_sha256": "b" * 64,
        "requirement_id": query_id,
        "requirement_name": "synthetic requirement",
        "requirement_text": "synthetic requirement",
        "source_text": "synthetic source",
        "source_page_number": 1,
        "source_block_ids": ["t1"],
        "category": category,
        "mandatory": True,
        "package_scope": "test",
        "condition": None,
        "expected_material_types": ["business_license"],
        "search_aliases": [],
        "annotation_status": "adjudicated",
        "annotator_ids": ["human_a"],
        "reviewer_id": "human_reviewer",
        "annotation_version": "1.0.0",
        "pool_status": pool_status,
    }
    if pool_status == "no_relevant_evidence_in_pool":
        query.update(
            {
                "pool_document_ids": [f"{project_id}_m1"],
                "pool_frozen_at": "2026-01-01",
                "adjudicator_id": "human_reviewer",
                "adjudication_note": "fixture no evidence in pool",
            }
        )
    query.update(extra)
    return query


def make_judgment(
    query_id: str,
    group_id: str,
    doc_id: str,
    grade: int,
    *,
    status: str = "adjudicated",
    label_source: str | None = "human_adjudicated",
    block_ids: list[str] | None = None,
    page_number: int = 1,
    joint_support: bool = False,
    relation_type: str = "none",
) -> dict[str, Any]:
    spans: list[dict[str, Any]] = []
    if grade > 0:
        spans = [
            {
                "page_number": page_number,
                "block_ids": list(block_ids or ["b1"]),
                "quote": "fixture quote",
                "span_type": "text",
                "table_coordinates": None,
                "quality_flags": [],
            }
        ]
    row: dict[str, Any] = {
        "query_id": query_id,
        "evidence_group_id": group_id,
        "document_id": doc_id,
        "document_sha256": "a" * 64,
        "relevance_grade": grade,
        "decision_polarity": "supports" if grade > 0 else "unknown",
        "relation_type": relation_type,
        "joint_support": joint_support,
        "spans": spans,
        "negative_reason": "other" if grade == 0 else None,
        "judgment_status": status,
        "annotation_note": "fixture judgment",
    }
    if label_source is not None:
        row["label_source"] = label_source
    return row


def make_candidate(
    doc_id: str | None,
    *,
    block_ids: list[str] | None = None,
    rank: int = 1,
    page_number: int = 1,
    score: float = 1.0,
    material_type: str = "business_license",
    anchor_block_id: str | None = None,
) -> dict[str, Any]:
    candidate: dict[str, Any] = {
        "rank": rank,
        "document_id": doc_id,
        "page_number": page_number,
        "block_ids": list(block_ids if block_ids is not None else ["b1"]),
        "material_type": material_type,
        "score": score,
        "score_components": {"total": score},
        "matched_terms": ["fixture"],
        "channel_hits": ["bm25"],
        "evidence_group_id": None,
        "filter_trace": [],
        "source_sha256": "a" * 64,
    }
    if anchor_block_id:
        candidate["anchor_block_id"] = anchor_block_id
    return candidate


def make_trace_row(
    query_id: str,
    candidates: list[dict[str, Any]],
    *,
    retriever_name: str = "bm25_scheme_a",
    retrieval_config_hash: str = "cfg_hash_1",
    policy_hash: str | None = "policy_hash_1",
    config_version: str = "scheme_a_v1",
    top_k: int = 6,
    min_score: float = 0.05,
    diagnostics_extra: dict[str, Any] | None = None,
    latency_ms: float = 1.0,
) -> dict[str, Any]:
    diagnostics: dict[str, Any] = {
        "total_blocks": 10,
        "excluded_project": 0,
        "excluded_material_type": 0,
        "excluded_strong_term_document": 0,
        "eligible_blocks": 5,
        "excluded_below_min_score": 0,
        "excluded_no_matched_terms": 0,
        "excluded_strong_term_block": 0,
        "truncated_by_top_k": 0,
        "returned": len(candidates),
        "query_token_count": 2,
        "strong_terms": ["fixture"],
        "allowed_material_types": ["business_license"],
        "top_k": top_k,
        "min_score": min_score,
        "config_version": config_version,
        "config_hash": policy_hash,
        "strong_term_policy": "soft_coverage",
        "material_type_policy": "soft_fallback",
        "diversity_policy": "document_block_type",
        "expand_adjacent_blocks": 1,
        "strong_term_fallback_candidates": 0,
        "material_type_fallback_candidates": 0,
        "structured_boosted_candidates": 0,
        "diversity_suppressed": 0,
        "diversity_backfilled": 0,
        "context_expanded_candidates": 0,
        "deduplicated_candidates": 0,
    }
    diagnostics.update(diagnostics_extra or {})
    return {
        "query_id": query_id,
        "retriever_name": retriever_name,
        "retrieval_config_hash": retrieval_config_hash,
        "ranked_candidates": candidates,
        "latency_ms": latency_ms,
        "diagnostics": diagnostics,
    }


def write_dataset(
    root: Path,
    *,
    dataset_id: str,
    queries: list[dict[str, Any]],
    documents: list[dict[str, Any]],
    judgments: list[dict[str, Any]],
    status: str = "frozen",
    label_provenance: str = "human_adjudicated",
) -> Path:
    dataset_dir = root / "dataset"
    dataset_dir.mkdir(parents=True, exist_ok=True)
    write_json(
        dataset_dir / "manifest.json",
        {
            "dataset_id": dataset_id,
            "schema_version": "1.0.0",
            "created_at": "2026-01-01",
            "status": status,
            "report_label": "synthetic unit test fixture",
            "purpose": "offline_evidence_retrieval_evaluation",
            "source_revision": "fixture-revision",
            "annotation_guide_version": "1.0.0",
            "parser_profiles": [
                {
                    "provider": "fixture",
                    "version": "1",
                    "config_hash": "c" * 64,
                }
            ],
            "license_policy": "per_document_manifest",
            "split_method": "pilot_single_project",
            "counts": {
                "projects": len({doc["project_id"] for doc in documents}),
                "queries": len(queries),
                "documents": len(documents),
                "evidence_groups": 0,
                "judgments": len(judgments),
            },
            "label_provenance": label_provenance,
        },
    )
    write_jsonl(dataset_dir / "queries.jsonl", queries)
    write_jsonl(dataset_dir / "documents.jsonl", documents)
    write_jsonl(dataset_dir / "judgments.jsonl", judgments)
    write_json(
        dataset_dir / "splits.json",
        {
            "dataset_id": dataset_id,
            "split_method": "pilot_single_project",
            "created_at": "2026-01-01",
            "split_status": "pilot_single_project_not_statistically_independent",
            "assignments": {
                "project": {},
                "template_group": {},
                "ocr_variant_group": {},
            },
            "notes": "fixture",
        },
    )
    return dataset_dir


def write_blocks(
    root: Path,
    blocks_by_doc: dict[str, dict[int, list[str]]],
) -> Path:
    blocks_dir = root / "blocks"
    blocks_dir.mkdir(parents=True, exist_ok=True)
    for doc_id, pages in blocks_by_doc.items():
        write_json(
            blocks_dir / f"{doc_id}.json",
            {
                "document_id": doc_id,
                "pages": [
                    {
                        "page_number": page_number,
                        "blocks": [
                            {"block_id": block_id} for block_id in block_ids
                        ],
                    }
                    for page_number, block_ids in sorted(pages.items())
                ],
            },
        )
    return blocks_dir


def write_trace(root: Path, name: str, rows: list[dict[str, Any]]) -> Path:
    path = root / name
    write_jsonl(path, rows)
    return path


def build_fixture_report(
    tmp_path: Path,
    *,
    dataset_dir: Path,
    trace_path: Path,
    blocks_dir: Path,
    report_path: Path | None = None,
    window_id: str = "fixture_window",
    **kwargs: Any,
) -> dict[str, Any]:
    return monitor.build_report(
        dataset_dir=dataset_dir,
        trace_path=trace_path,
        report_path=report_path,
        blocks_dir=blocks_dir,
        variant_name=None,
        data_source_option="auto",
        window_id=window_id,
        window_start="2026-01-01",
        window_end="2026-01-02",
        owner="unit-test",
        cli_top_k=None,
        bootstrap_samples=kwargs.pop("bootstrap_samples", 20),
        seed=42,
        min_reviewed_denominator=kwargs.pop("min_reviewed_denominator", 30),
        min_projects_for_project_ratios=kwargs.pop("min_projects_for_project_ratios", 3),
        min_reviewed_queries_per_project=kwargs.pop("min_reviewed_queries_per_project", 30),
        label_coverage_threshold=kwargs.pop("label_coverage_threshold", 0.6),
    )


# ---------------------------------------------------------------------------
# Pilot run & formula cross-checks
# ---------------------------------------------------------------------------


def test_pilot_offline_report_reproduces_counts_and_marks_pilot_limits(
    tmp_path: Path,
) -> None:
    pilot_dir = REPO_ROOT / "evaluation" / "retrieval" / "datasets" / "retrieval_pilot_v0"
    trace_path = (
        REPO_ROOT
        / "evaluation"
        / "retrieval"
        / "reports"
        / "retrieval_pilot_v0_p2_06_scheme_a_trace.jsonl"
    )
    report_path = (
        REPO_ROOT
        / "evaluation"
        / "retrieval"
        / "reports"
        / "retrieval_pilot_v0_p2_06_scheme_a.json"
    )
    # Build a local block cache with only candidate block IDs (no real text).
    trace_rows = load_jsonl(trace_path)
    blocks_by_doc: dict[str, dict[int, list[str]]] = {}
    for row in trace_rows:
        for candidate in row["ranked_candidates"]:
            doc_id = candidate["document_id"]
            page = candidate["page_number"]
            blocks_by_doc.setdefault(doc_id, {}).setdefault(page, [])
            for block_id in candidate.get("block_ids", []):
                if block_id not in blocks_by_doc[doc_id][page]:
                    blocks_by_doc[doc_id][page].append(block_id)
    blocks_dir = write_blocks(tmp_path, blocks_by_doc)

    report = build_fixture_report(
        tmp_path,
        dataset_dir=pilot_dir,
        trace_path=trace_path,
        report_path=report_path,
        blocks_dir=blocks_dir,
        window_id="pilot_v0_scheme_a_all",
    )
    assert report["data_source"] == "pilot"
    assert report["quality_conclusion_allowed"] is False
    assert "pilot" in report["quality_scope_note"]
    assert report["mixed_config_groups"] is False
    config = report["config"]
    assert config["retrieval_config_hash"].startswith("624b123e")
    assert config["retrieval_policy_hash"].startswith("89d757eb")
    assert config["implementation_sha256"].startswith("d0047b7d")
    assert config["top_k"] == 6
    assert report["label_status"]["label_source_values"] == ["synthetic_generator"]
    assert "rq_tender001_r21" in report["query_accounting"]["excluded_submission_query_ids"]

    metrics = report["metrics"]
    assert metrics["ne"]["Q_noev"] == 7
    assert metrics["pe"]["Q_pos"] == 7
    assert metrics["pe"]["Q_dec"] == 6
    assert metrics["pe"]["G_dec"] == 7
    assert metrics["joint"]["G_joint"] == 1

    ne1 = metrics["ne"]["NE-1"]
    assert (ne1["numerator"], ne1["denominator"]) == (1, 7)
    assert ne1["ratio"] is None and ne1["status"] == "insufficient_sample"
    assert ne1["returned_query_ids"] == ["rq_tender001_r07"]

    ne2 = metrics["ne"]["NE-2"]
    assert ne2["candidate_distribution"]["0"]["count"] == 6
    assert ne2["candidate_distribution"][">=6"]["count"] == 1
    assert ne2["judged_candidate_count"] == 6
    assert ne2["judged_false_count"] == 6
    assert ne2["unrelated_candidate_rate"]["ratio"] is None
    assert ne2["average_candidate_count"]["value"] is None  # denominator 7 < 30

    pe1 = metrics["pe"]["PE-1"]
    assert pe1["group_level"]["numerator"] == 7
    assert pe1["group_level"]["denominator"] == 7
    assert pe1["query_level"]["numerator"] == 6
    assert pe1["query_level"]["denominator"] == 6
    assert pe1["group_level"]["ratio"] is None
    pe2 = metrics["pe"]["PE-2"]
    assert pe2["query_buckets"]["1"]["count"] == 3
    assert pe2["query_buckets"]["2-3"]["count"] == 2
    assert pe2["query_buckets"]["4-6"]["count"] == 1
    assert pe2["near_threshold_rank_eq_k_query_ids"] == ["rq_tender001_cross_subject"]
    pe3 = metrics["pe"]["PE-3"]
    assert pe3["missed"]["numerator"] == 0
    assert pe3["missed"]["denominator"] == 7
    assert pe3["missed"]["ratio"] is None

    dup = metrics["dup"]["candidate_weighted"]
    assert (dup["numerator"], dup["denominator"]) == (31, 47)
    assert dup["ratio"] == pytest.approx(31 / 47, abs=1e-6)
    assert dup["context"]["label_source"] == "not_required_trace_only"
    assert metrics["dup"]["macro_average"]["value"] is None

    cit = metrics["cit"]["CIT-1"]
    assert cit["failed_candidate_count"] == 0
    assert cit["grounded_candidate_count"] == 47
    assert cit["evaluator_pooled_grounded"] == 47
    assert cit["evaluator_pooled_returned"] == 47
    assert cit["evaluator_citation_grounding_rate_macro"] == 1.0

    iso1 = metrics["iso"]["ISO-1"]
    assert iso1["value"] == 0
    assert iso1["isolation_event_status"] == "ok_zero_violations"

    joint = metrics["joint"]["JOINT-1"]
    assert (joint["numerator"], joint["denominator"]) == (1, 1)
    assert joint["ratio"] is None

    gate = report["project_gate"]
    assert gate["n_projects"] == 1
    assert gate["status"] == "single_project_counts_only"
    assert gate["project_ratios_allowed"] is False
    assert report["bootstrap"]["n_boot"] == 0
    assert report["bootstrap"]["assessment"]["status"] == "not_computable_fewer_than_two_projects"
    project_slice = report["project_slices"]["proj_tender_001"]
    assert project_slice["metrics"]["NE-1"]["ratio"] is None
    assert project_slice["metrics"]["NE-1"]["status"] == "suppressed"

    # No original query/source text or quote fields are serialized.
    serialized = json.dumps(report, ensure_ascii=False)
    markdown = monitor.render_markdown(report)
    for query in load_jsonl(pilot_dir / "queries.jsonl"):
        assert query["requirement_text"] not in serialized
        assert query["source_text"] not in serialized
        assert query["requirement_text"] not in markdown
        assert query["source_text"] not in markdown
    forbidden_keys = {
        "quote",
        "spans",
        "matched_terms",
        "requirement_text",
        "requirement_name",
        "source_text",
        "title",
    }

    def _keys(node: Any) -> set[str]:
        if isinstance(node, dict):
            keys = set(node.keys())
            for value in node.values():
                keys |= _keys(value)
            return keys
        if isinstance(node, list):
            keys: set[str] = set()
            for value in node:
                keys |= _keys(value)
            return keys
        return set()

    assert not (_keys(report) & forbidden_keys)
    assert "仅计数" in markdown
    assert "pilot" in markdown
    for trigger in ("NO_EVIDENCE_RETURNED", "DECISIVE_LOW_RANK"):
        assert trigger in markdown
    assert {case["query_id"] for case in report["cases"]} >= {
        "rq_tender001_r07",
        "rq_tender001_r01",
        "rq_tender001_r17",
        "rq_tender001_cross_subject",
    }


# ---------------------------------------------------------------------------
# Label status / denominators / missing fields / zero denominator
# ---------------------------------------------------------------------------


def test_label_states_are_preserved_and_not_treated_as_negative(
    tmp_path: Path,
) -> None:
    documents = [
        make_document("proj_a_m1", project_id="proj_a"),
        make_document("proj_b_m1", project_id="proj_b"),
    ]
    queries = [
        make_query("q_pos", pool_status="has_positive_evidence"),
        make_query("q_noev_return", pool_status="no_relevant_evidence_in_pool"),
        make_query("q_noev_zero", pool_status="no_relevant_evidence_in_pool"),
        make_query("q_pending", pool_status="pending_review"),
        make_query("q_draft", pool_status="has_positive_evidence"),
        make_query("q_uncertain", pool_status="pending_review"),
        make_query("q_conflict", pool_status="no_relevant_evidence_in_pool"),
        make_query("q_noev_incomplete", pool_status="no_relevant_evidence_in_pool"),
        make_query("q_missing_field", pool_status="has_positive_evidence"),
        make_query("q_submission", category="submission", pool_status="pending_review"),
        make_query("q_missing_trace", pool_status="has_positive_evidence"),
    ]
    # Incomplete no-evidence metadata must not become confirmed no-evidence.
    queries[7].pop("pool_frozen_at")
    judgments = [
        make_judgment("q_pos", "eg_pos", "proj_a_m1", 3),
        make_judgment(
            "q_noev_return",
            "eg_neg",
            "proj_a_m1",
            0,
            label_source="human_adjudicated",
        ),
        make_judgment("q_draft", "eg_draft", "proj_a_m1", 3, status="draft"),
        make_judgment("q_uncertain", "eg_uncertain", "proj_a_m1", 3, status="uncertain"),
        make_judgment("q_conflict", "eg_conflict", "proj_a_m1", 3),
        make_judgment("q_missing_field", "eg_missing", "proj_a_m1", 3, label_source=None),
        make_judgment("q_missing_trace", "eg_untraced", "proj_a_m1", 3),
    ]
    dataset_dir = write_dataset(
        tmp_path,
        dataset_id="fixture_labels",
        queries=queries,
        documents=documents,
        judgments=judgments,
    )
    trace_rows = [
        make_trace_row(
            "q_pos",
            [
                make_candidate("proj_a_m1", block_ids=["b1"], rank=1),
                make_candidate("proj_a_m1", block_ids=["b2"], rank=2),
                make_candidate("proj_b_m1", block_ids=["b1"], rank=3),
            ],
        ),
        make_trace_row(
            "q_noev_return",
            [make_candidate("proj_a_m1", block_ids=["b1"], rank=1)],
        ),
        make_trace_row("q_noev_zero", []),
        make_trace_row("q_pending", [make_candidate("proj_a_m1")]),
        make_trace_row("q_draft", [make_candidate("proj_a_m1")]),
        make_trace_row("q_uncertain", [make_candidate("proj_a_m1")]),
        make_trace_row("q_conflict", [make_candidate("proj_a_m1")]),
        make_trace_row("q_noev_incomplete", [make_candidate("proj_a_m1")]),
        make_trace_row("q_missing_field", [make_candidate("proj_a_m1")]),
        make_trace_row("q_submission", []),
        make_trace_row("q_orphan", []),
    ]
    trace_path = write_trace(tmp_path, "trace.jsonl", trace_rows)
    blocks_dir = write_blocks(
        tmp_path,
        {
            "proj_a_m1": {1: ["b1", "b2"]},
            "proj_b_m1": {1: ["b1"]},
        },
    )
    report = build_fixture_report(
        tmp_path,
        dataset_dir=dataset_dir,
        trace_path=trace_path,
        blocks_dir=blocks_dir,
    )
    status_counts = report["label_status"]["query_status_counts"]
    assert status_counts["confirmed_positive_evidence"] == 1
    assert status_counts["confirmed_no_evidence"] == 2
    assert status_counts["pending_review"] == 1
    assert status_counts["draft_labels_pending_review"] == 1
    assert status_counts["labels_uncertain"] == 1
    assert status_counts["label_conflict"] == 1
    assert status_counts["no_evidence_incomplete_metadata"] == 1
    assert status_counts["incomplete_or_invalid_labels"] == 1
    assert status_counts["excluded_submission"] == 1
    assert status_counts["missing_trace"] == 1
    assert report["label_status"]["excluded_judgment_reasons"].get(
        "missing_fields:label_source"
    ) == 1
    # q_pos + q_noev_return grade0 + q_conflict + q_missing_trace are structurally valid,
    # but only confirmed query statuses enter formal denominators.
    assert report["label_status"]["qualified_judgments"] == 4
    assert report["query_accounting"]["orphan_trace_rows"] == ["q_orphan"]
    assert report["query_accounting"]["missing_trace_query_ids"] == ["q_missing_trace"]
    assert report["data_quality"]["candidate_field_issues"] == {}

    metrics = report["metrics"]
    assert metrics["ne"]["Q_noev"] == 2
    assert metrics["pe"]["Q_pos"] == 1
    ne1 = metrics["ne"]["NE-1"]
    assert (ne1["numerator"], ne1["denominator"]) == (1, 2)
    assert ne1["ratio"] is None
    assert ne1["returned_query_ids"] == ["q_noev_return"]
    assert ne1["zero_candidate_query_ids"] == ["q_noev_zero"]
    ne2 = metrics["ne"]["NE-2"]
    assert ne2["unrelated_candidate_rate"]["numerator"] == 1
    assert ne2["unrelated_candidate_rate"]["denominator"] == 1
    assert ne2["unrelated_candidate_rate"]["ratio"] is None
    # Pending/draft/uncertain/conflict/incomplete are not counted as no-evidence negatives.
    matrix = report["query_outcome_matrix"]
    assert matrix["confirmed_no_evidence"]["returned_ge1_count"] == 1
    assert matrix["confirmed_no_evidence"]["zero_candidate_count"] == 1
    assert matrix["unreviewed_or_other"]["returned_ge1_count"] >= 5
    assert metrics["pe"]["PE-3"]["missed"]["denominator"] == 1
    assert metrics["pe"]["PE-2"]["query_buckets"]["1"]["count"] == 1

    # Trace-only metrics include all traced non-submission rows, separate from label status.
    assert metrics["dup"]["candidate_weighted"]["numerator"] == 1
    assert metrics["dup"]["candidate_weighted"]["denominator"] == 10
    cit = metrics["cit"]["CIT-1"]
    assert cit["failed_candidate_count"] == 0
    assert cit["grounded_candidate_count"] == 10
    iso = metrics["iso"]["ISO-1"]
    assert iso["value"] == 1
    assert iso["isolation_event_status"] == "ISOLATION_EVENT_ISOLATE_AND_INVESTIGATE"
    assert iso["events"][0]["query_id"] == "q_pos"
    assert iso["events"][0]["candidate_project_id"] == "proj_b"
    assert any(
        case["priority"] == "P0" and "CROSS_PROJECT_CANDIDATE" in case["triggers"]
        for case in report["cases"]
    )


def test_zero_denominator_is_na_and_missing_candidate_fields_are_preserved(
    tmp_path: Path,
) -> None:
    documents = [make_document("proj_a_m1")]
    queries = [make_query("q_pos", pool_status="has_positive_evidence")]
    judgments = [make_judgment("q_pos", "eg_pos", "proj_a_m1", 3)]
    dataset_dir = write_dataset(
        tmp_path,
        dataset_id="fixture_zero",
        queries=queries,
        documents=documents,
        judgments=judgments,
    )
    # Candidate missing document_id; diagnostics missing some fields too.
    bad_candidate = make_candidate("proj_a_m1")
    bad_candidate.pop("document_id")
    trace_rows = [
        make_trace_row(
            "q_pos",
            [bad_candidate],
            diagnostics_extra={"returned": 1},
        )
    ]
    trace_rows[0]["diagnostics"].pop("config_hash")
    trace_rows[0]["diagnostics"].pop("config_version")
    trace_path = write_trace(tmp_path, "trace.jsonl", trace_rows)
    blocks_dir = write_blocks(tmp_path, {"proj_a_m1": {1: ["b1"]}})
    report = build_fixture_report(
        tmp_path,
        dataset_dir=dataset_dir,
        trace_path=trace_path,
        blocks_dir=blocks_dir,
    )
    ne1 = report["metrics"]["ne"]["NE-1"]
    assert ne1["denominator"] == 0
    assert ne1["status"] == "not_applicable"
    assert ne1["ratio"] is None
    assert "N/A" in ne1["display"]
    assert report["metrics"]["joint"]["JOINT-1"]["denominator"] == 0
    assert report["metrics"]["joint"]["JOINT-1"]["status"] == "not_applicable"
    assert report["data_quality"]["candidate_field_issues"].get(
        "candidate.document_id_missing"
    ) == 1
    assert report["data_quality"]["trace_field_missing"].get(
        "diagnostics.config_hash"
    ) == 1
    assert set(report["config"]["missing_fields"]) == {
        "config_version",
        "retrieval_policy_hash",
        "implementation_sha256",
        "facts_summary",
    }
    cit = report["metrics"]["cit"]["CIT-1"]
    assert cit["missing_locator_fields_count"] == 1
    assert cit["failed_candidate_count"] == 0
    assert cit["unverifiable_missing_parsed_document_count"] == 0
    iso = report["metrics"]["iso"]["ISO-1"]
    assert iso["unmapped_document_candidate_count"] == 0
    assert iso["classified_candidate_count"] == 0
    assert iso["coverage"]["numerator"] == 0
    assert iso["coverage"]["denominator"] == 1


# ---------------------------------------------------------------------------
# Small sample threshold (29 vs 30)
# ---------------------------------------------------------------------------


def _make_positive_dataset(
    tmp_path: Path,
    *,
    query_count: int,
    dataset_id: str = "fixture_threshold",
) -> tuple[Path, Path, Path]:
    documents = [make_document("proj_a_m1")]
    queries = [
        make_query(f"q_{index:03d}", pool_status="has_positive_evidence")
        for index in range(query_count)
    ]
    judgments = [
        make_judgment(f"q_{index:03d}", f"eg_{index:03d}", "proj_a_m1", 3)
        for index in range(query_count)
    ]
    dataset_dir = write_dataset(
        tmp_path,
        dataset_id=dataset_id,
        queries=queries,
        documents=documents,
        judgments=judgments,
    )
    trace_rows = [
        make_trace_row(
            f"q_{index:03d}",
            [make_candidate("proj_a_m1", block_ids=["b1"], rank=1)],
        )
        for index in range(query_count)
    ]
    trace_path = write_trace(tmp_path, "trace.jsonl", trace_rows)
    blocks_dir = write_blocks(tmp_path, {"proj_a_m1": {1: ["b1"]}})
    return dataset_dir, trace_path, blocks_dir


def test_small_sample_threshold_29_suppresses_and_30_reports_observed_ratio(
    tmp_path: Path,
) -> None:
    dir_29 = tmp_path / "n29"
    dataset_dir, trace_path, blocks_dir = _make_positive_dataset(
        dir_29, query_count=29
    )
    report_29 = build_fixture_report(
        dir_29,
        dataset_dir=dataset_dir,
        trace_path=trace_path,
        blocks_dir=blocks_dir,
        window_id="win_29",
    )
    pe1_group_29 = report_29["metrics"]["pe"]["PE-1"]["group_level"]
    assert pe1_group_29["denominator"] == 29
    assert pe1_group_29["status"] == "insufficient_sample"
    assert pe1_group_29["ratio"] is None
    assert pe1_group_29["value"] is None
    pe3_missed_29 = report_29["metrics"]["pe"]["PE-3"]["missed"]
    assert pe3_missed_29["denominator"] == 29
    assert pe3_missed_29["ratio"] is None
    assert report_29["data_source"] == "offline_replay"
    assert report_29["quality_conclusion_allowed"] is True

    dir_30 = tmp_path / "n30"
    dataset_dir, trace_path, blocks_dir = _make_positive_dataset(
        dir_30, query_count=30
    )
    report_30 = build_fixture_report(
        dir_30,
        dataset_dir=dataset_dir,
        trace_path=trace_path,
        blocks_dir=blocks_dir,
        window_id="win_30",
    )
    pe1_group_30 = report_30["metrics"]["pe"]["PE-1"]["group_level"]
    assert pe1_group_30["denominator"] == 30
    assert pe1_group_30["status"] == "observed"
    assert pe1_group_30["numerator"] == 30
    assert pe1_group_30["ratio"] == 1.0
    assert pe1_group_30["value"] == 1.0
    assert "不自动声称统计显著" in pe1_group_30["conclusion"]
    context = pe1_group_30["context"]
    assert context["dataset_id"] == "fixture_threshold"
    assert context["window_id"] == "win_30"
    assert context["retrieval_config_hash"] == "cfg_hash_1"
    assert context["retrieval_policy_hash"] == "policy_hash_1"
    assert context["label_source"] == "human_adjudicated"
    pe3_missed_30 = report_30["metrics"]["pe"]["PE-3"]["missed"]
    assert pe3_missed_30["denominator"] == 30
    assert pe3_missed_30["status"] == "observed"
    assert pe3_missed_30["ratio"] == 0.0

    # One project still cannot present project-level ratios even if metric denom >= 30.
    project_slice = report_30["project_slices"]["proj_a"]
    assert project_slice["metrics"]["PE-1"]["query_level"]["ratio"] is None
    assert report_30["project_gate"]["status"] == "single_project_counts_only"


# ---------------------------------------------------------------------------
# Project count gates and bootstrap reliability labels
# ---------------------------------------------------------------------------


def _make_multi_project_fixture(
    tmp_path: Path,
    *,
    project_query_counts: dict[str, int],
    dataset_id: str = "fixture_projects",
) -> tuple[Path, list[dict[str, Any]], dict[str, dict[int, list[str]]]]:
    documents: list[dict[str, Any]] = []
    queries: list[dict[str, Any]] = []
    judgments: list[dict[str, Any]] = []
    trace_rows: list[dict[str, Any]] = []
    blocks: dict[str, dict[int, list[str]]] = {}
    for project_id, count in project_query_counts.items():
        doc_id = f"{project_id}_m1"
        documents.append(make_document(doc_id, project_id=project_id))
        blocks[doc_id] = {1: ["b1"]}
        for index in range(count):
            qid = f"{project_id}_q_{index:03d}"
            queries.append(make_query(qid, project_id=project_id))
            judgments.append(
                make_judgment(qid, f"{project_id}_eg_{index:03d}", doc_id, 3)
            )
            trace_rows.append(
                make_trace_row(
                    qid,
                    [make_candidate(doc_id, block_ids=["b1"], rank=1)],
                )
            )
    dataset_dir = tmp_path / dataset_id / "dataset"
    dataset_dir = write_dataset(
        tmp_path / dataset_id,
        dataset_id=dataset_id,
        queries=queries,
        documents=documents,
        judgments=judgments,
    )
    return dataset_dir, trace_rows, blocks


def test_project_gates_one_two_three_projects_and_bootstrap_assessment(
    tmp_path: Path,
) -> None:
    base_dir = tmp_path / "multi"
    dataset_dir, all_rows, blocks = _make_multi_project_fixture(
        base_dir,
        project_query_counts={"proj_a": 30, "proj_b": 30, "proj_c": 30},
    )
    blocks_dir = write_blocks(base_dir, blocks)

    # 1 project (only proj_a rows traced).
    dir_1 = tmp_path / "one"
    dir_1.mkdir()
    trace_1 = write_trace(
        dir_1,
        "trace.jsonl",
        [row for row in all_rows if row["query_id"].startswith("proj_a_")],
    )
    report_1 = build_fixture_report(
        dir_1,
        dataset_dir=dataset_dir,
        trace_path=trace_1,
        blocks_dir=blocks_dir,
        window_id="proj_one",
        bootstrap_samples=10,
    )
    assert report_1["project_gate"]["n_projects"] == 1
    assert report_1["project_gate"]["status"] == "single_project_counts_only"
    assert report_1["bootstrap"]["n_boot"] == 0
    assert report_1["bootstrap"]["assessment"]["status"] == "not_computable_fewer_than_two_projects"
    assert report_1["project_slices"]["proj_a"]["metrics"]["PE-1"]["query_level"]["ratio"] is None
    slice_a_1 = report_1["project_slices"]["proj_a"]["metrics"]["PE-1"]["query_level"]
    assert slice_a_1["status"] == "suppressed"

    # 2 projects (proj_a + proj_b).
    dir_2 = tmp_path / "two"
    dir_2.mkdir()
    trace_2 = write_trace(
        dir_2,
        "trace.jsonl",
        [
            row
            for row in all_rows
            if row["query_id"].startswith(("proj_a_", "proj_b_"))
        ],
    )
    report_2 = build_fixture_report(
        dir_2,
        dataset_dir=dataset_dir,
        trace_path=trace_2,
        blocks_dir=blocks_dir,
        window_id="proj_two",
        bootstrap_samples=20,
    )
    gate_2 = report_2["project_gate"]
    assert gate_2["n_projects"] == 2
    assert gate_2["status"] == "two_projects_descriptive_only"
    assert gate_2["project_ratio_scope"] == "descriptive_only_not_stable"
    assert report_2["bootstrap"]["n_boot"] == 20
    assessment_2 = report_2["bootstrap"]["assessment"]
    assert assessment_2["status"] == "computable_but_not_reliable"
    assert assessment_2["reliability"] == "not_reliable"
    assert "不能把可计算性描述为可靠性" in assessment_2["note"]
    # Descriptive project ratio is allowed only because each slice denom >= 30.
    slice_2 = report_2["project_slices"]["proj_a"]["metrics"]["PE-1"]["query_level"]
    assert slice_2["status"] == "observed"
    assert slice_2["ratio"] == 1.0
    assert slice_2["context"]["project_gate_scope"] == "descriptive_only_not_stable"
    markdown_2 = monitor.render_markdown(report_2)
    assert "computable_but_not_reliable" in markdown_2
    assert "不是稳定推断" in markdown_2 or "不作稳定不确定性" in markdown_2

    # 3 projects, each with 30 reviewed queries.
    dir_3 = tmp_path / "three"
    dir_3.mkdir()
    trace_3 = write_trace(dir_3, "trace.jsonl", all_rows)
    report_3 = build_fixture_report(
        dir_3,
        dataset_dir=dataset_dir,
        trace_path=trace_3,
        blocks_dir=blocks_dir,
        window_id="proj_three",
        bootstrap_samples=20,
    )
    gate_3 = report_3["project_gate"]
    assert gate_3["n_projects"] == 3
    assert gate_3["status"] == "three_or_more_exploratory"
    assert gate_3["project_ratio_scope"] == "exploratory_only"
    assessment_3 = report_3["bootstrap"]["assessment"]
    assert assessment_3["status"] == "exploratory_auxiliary"
    assert assessment_3["exploratory_only"] is True
    assert report_3["bootstrap"]["intervals"]
    slice_a_3 = report_3["project_slices"]["proj_a"]["metrics"]["PE-1"]["query_level"]
    assert slice_a_3["status"] == "observed"
    markdown_3 = monitor.render_markdown(report_3)
    assert "exploratory_auxiliary" in markdown_3
    assert "探索性辅助" in markdown_3

    # 3 projects but one has < 30 reviewed queries: not exploratory.
    dir_3_insufficient = tmp_path / "three_insufficient"
    dir_3_insufficient.mkdir()
    trace_insufficient = write_trace(
        dir_3_insufficient,
        "trace.jsonl",
        [
            row
            for row in all_rows
            if row["query_id"].startswith(("proj_a_", "proj_b_"))
            or row["query_id"] in {"proj_c_q_000", "proj_c_q_001", "proj_c_q_002"}
        ],
    )
    report_insufficient = build_fixture_report(
        dir_3_insufficient,
        dataset_dir=dataset_dir,
        trace_path=trace_insufficient,
        blocks_dir=blocks_dir,
        window_id="proj_three_insufficient",
        bootstrap_samples=20,
    )
    gate_insufficient = report_insufficient["project_gate"]
    assert gate_insufficient["n_projects"] == 3
    assert gate_insufficient["status"] == "three_or_more_insufficient_project_samples"
    assert gate_insufficient["project_ratios_allowed"] is False
    assert report_insufficient["bootstrap"]["assessment"]["status"] == (
        "computable_but_insufficient_project_samples"
    )
    slice_ins = report_insufficient["project_slices"]["proj_a"]["metrics"]["PE-1"]["query_level"]
    assert slice_ins["ratio"] is None
    assert slice_ins["status"] == "suppressed"


# ---------------------------------------------------------------------------
# Mixed configs & CLI
# ---------------------------------------------------------------------------


def test_mixed_config_groups_are_not_merged(tmp_path: Path) -> None:
    documents = [make_document("proj_a_m1"), make_document("proj_a_m2")]
    queries = [
        make_query("q_cfg_a", pool_status="has_positive_evidence"),
        make_query("q_cfg_b", pool_status="has_positive_evidence"),
    ]
    judgments = [
        make_judgment("q_cfg_a", "eg_a", "proj_a_m1", 3),
        make_judgment("q_cfg_b", "eg_b", "proj_a_m2", 3),
    ]
    dataset_dir = write_dataset(
        tmp_path,
        dataset_id="fixture_mixed",
        queries=queries,
        documents=documents,
        judgments=judgments,
    )
    trace_rows = [
        make_trace_row(
            "q_cfg_a",
            [make_candidate("proj_a_m1", rank=1)],
            retriever_name="retriever_a",
            retrieval_config_hash="cfg_a",
            policy_hash="policy_a",
            config_version="v_a",
        ),
        make_trace_row(
            "q_cfg_b",
            [make_candidate("proj_a_m2", rank=1)],
            retriever_name="retriever_b",
            retrieval_config_hash="cfg_b",
            policy_hash="policy_b",
            config_version="v_b",
        ),
    ]
    trace_path = write_trace(tmp_path, "trace.jsonl", trace_rows)
    blocks_dir = write_blocks(
        tmp_path, {"proj_a_m1": {1: ["b1"]}, "proj_a_m2": {1: ["b1"]}}
    )
    report = build_fixture_report(
        tmp_path,
        dataset_dir=dataset_dir,
        trace_path=trace_path,
        blocks_dir=blocks_dir,
        window_id="win_mixed",
    )
    assert report["mixed_config_groups"] is True
    assert report["aggregate_merged_across_configs"] is False
    assert len(report["config_groups"]) == 2
    assert "metrics" not in report
    assert report["config"]["mixed"] is True
    hashes = {group["config"]["retrieval_config_hash"] for group in report["config_groups"]}
    assert hashes == {"cfg_a", "cfg_b"}
    for group in report["config_groups"]:
        pe1_query = group["metrics"]["pe"]["PE-1"]["query_level"]
        assert pe1_query["numerator"] == 1
        assert pe1_query["denominator"] == 1
        assert pe1_query["ratio"] is None
        assert pe1_query["context"]["retrieval_config_hash"] in {"cfg_a", "cfg_b"}
    markdown = monitor.render_markdown(report)
    assert "混合配置组" in markdown
    assert "aggregate_merged_across_configs=false" in markdown
    # Every displayed ratio context still identifies dataset/window/config/label source.
    serialized = json.dumps(report, ensure_ascii=False)
    assert "cfg_a" in serialized and "cfg_b" in serialized


def test_cli_writes_outputs_without_modifying_inputs(tmp_path: Path) -> None:
    dataset_dir = tmp_path / "cli" / "dataset"
    dataset_dir = write_dataset(
        tmp_path / "cli",
        dataset_id="fixture_cli",
        queries=[make_query("q_1")],
        documents=[make_document("proj_a_m1")],
        judgments=[make_judgment("q_1", "eg_1", "proj_a_m1", 3)],
    )
    trace_path = write_trace(
        tmp_path / "cli",
        "trace.jsonl",
        [make_trace_row("q_1", [make_candidate("proj_a_m1", rank=1)])],
    )
    blocks_dir = write_blocks(tmp_path / "cli", {"proj_a_m1": {1: ["b1"]}})
    input_paths = [
        dataset_dir / "manifest.json",
        dataset_dir / "queries.jsonl",
        dataset_dir / "documents.jsonl",
        dataset_dir / "judgments.jsonl",
        trace_path,
    ]
    before = {str(path): _sha(path) for path in input_paths}
    output_dir = tmp_path / "cli_out"
    exit_code = monitor.main(
        [
            "--dataset",
            str(dataset_dir),
            "--trace",
            str(trace_path),
            "--blocks-dir",
            str(blocks_dir),
            "--window-id",
            "cli_window",
            "--bootstrap-samples",
            "5",
            "--output-dir",
            str(output_dir),
            "--report-prefix",
            "cli_report",
        ]
    )
    assert exit_code == 0
    json_path = output_dir / "cli_report.json"
    md_path = output_dir / "cli_report.md"
    assert json_path.is_file() and md_path.is_file()
    after = {str(path): _sha(path) for path in input_paths}
    assert before == after
    report = json.loads(json_path.read_text(encoding="utf-8"))
    assert report["report_type"] == "p2_retrieval_quality_monitoring"
    assert report["window"]["window_id"] == "cli_window"
    assert report["metrics"]["pe"]["Q_pos"] == 1
    markdown = md_path.read_text(encoding="utf-8")
    assert "# P2 检索质量窗口报告：cli_window" in markdown
    assert "NE-1" in markdown and "ISO-1" in markdown and "JOINT-1" in markdown


def test_duplicate_trace_query_ids_fail_explicitly(tmp_path: Path) -> None:
    dataset_dir = write_dataset(
        tmp_path,
        dataset_id="fixture_dup_trace",
        queries=[make_query("q_1")],
        documents=[make_document("proj_a_m1")],
        judgments=[make_judgment("q_1", "eg_1", "proj_a_m1", 3)],
    )
    trace_path = write_trace(
        tmp_path,
        "trace.jsonl",
        [
            make_trace_row("q_1", [make_candidate("proj_a_m1")]),
            make_trace_row("q_1", [make_candidate("proj_a_m1")]),
        ],
    )
    blocks_dir = write_blocks(tmp_path, {"proj_a_m1": {1: ["b1"]}})
    with pytest.raises(monitor.DatasetError):
        build_fixture_report(
            tmp_path,
            dataset_dir=dataset_dir,
            trace_path=trace_path,
            blocks_dir=blocks_dir,
        )
    # CLI returns non-zero instead of silently merging duplicate rows.
    exit_code = monitor.main(
        [
            "--dataset",
            str(dataset_dir),
            "--trace",
            str(trace_path),
            "--blocks-dir",
            str(blocks_dir),
            "--output-dir",
            str(tmp_path / "dup_out"),
            "--report-prefix",
            "dup",
        ]
    )
    assert exit_code == 1
