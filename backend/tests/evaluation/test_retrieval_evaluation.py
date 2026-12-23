from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
TOOLS_DIR = REPO_ROOT / "evaluation" / "retrieval" / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import _common  # noqa: E402
import compute_agreement  # noqa: E402
import evaluate_retriever  # noqa: E402
import make_blind_worksheet  # noqa: E402
import retrieval_metrics  # noqa: E402
import validate_dataset  # noqa: E402

from app.schemas.enums import (  # noqa: E402
    DocumentRole,
    MaterialType,
    RequirementCategory,
)
from app.schemas.evidence import EvidenceRef  # noqa: E402
from app.schemas.parsing import (  # noqa: E402
    ParsedBlock,
    ParsedDocument,
    ParsedPage,
    ParseMetadata,
)
from app.schemas.requirement import Requirement  # noqa: E402
from app.services.analysis.retrieval import EvidenceIndex, MaterialRecord  # noqa: E402
from tests.analysis.helpers import make_parsed_document  # noqa: E402


def _parsed(doc_id: str, role: DocumentRole, material_type: MaterialType | None, blocks):
    profile = _common.compute_parser_profile()
    return ParsedDocument(
        document_id=doc_id,
        file_name=f"{doc_id}.pdf",
        document_role=role,
        material_type=material_type,
        page_count=1,
        pages=[
            ParsedPage(
                page_number=1,
                text="\n".join(text for _, text in blocks),
                blocks=[
                    ParsedBlock(
                        block_id=block_id,
                        page_number=1,
                        block_type="text",
                        text=text,
                    )
                    for block_id, text in blocks
                ],
            )
        ],
        parser=ParseMetadata(
            provider=profile["provider"],
            version=profile["version"],
            mode="local",
            external_processing_used=False,
        ),
    )


def make_fixture_dataset(tmp_path: Path) -> Path:
    dataset_dir = tmp_path / "fixture_dataset"
    dataset_dir.mkdir(parents=True, exist_ok=True)
    blocks_dir = tmp_path / "blocks"
    blocks_dir.mkdir(parents=True, exist_ok=True)
    profile = _common.compute_parser_profile()
    docs = [
        {
            "document_id": "tender_t",
            "project_id": "proj_t",
            "document_role": "tender",
            "material_type": None,
            "title": "测试招标文件",
            "file_name": "tender_t.pdf",
            "local_path": "missing/tender_t.pdf",
            "sha256": "1" * 64,
            "page_count": 1,
            "data_origin": "public_real",
            "synthetic": False,
            "public_source_url": "https://example.invalid/tender",
            "original_license": "test_only",
            "can_local_view_by_named_reviewers": True,
            "external_provider_allowed": False,
            "annotation_text_commit_allowed": True,
            "license_note": "测试夹具，无真实原文",
            "template_group_id": None,
            "ocr_variant_group_id": None,
        },
        {
            "document_id": "mat_a",
            "project_id": "proj_t",
            "document_role": "enterprise_material",
            "material_type": "business_license",
            "title": "营业执照（测试）",
            "file_name": "mat_a.pdf",
            "local_path": "missing/mat_a.pdf",
            "sha256": "2" * 64,
            "page_count": 1,
            "data_origin": "synthetic",
            "synthetic": True,
            "public_source_url": None,
            "original_license": "synthetic_generated_no_real_world_effect",
            "can_local_view_by_named_reviewers": True,
            "external_provider_allowed": False,
            "annotation_text_commit_allowed": True,
            "license_note": "合成测试夹具",
            "template_group_id": "tpl_a",
            "ocr_variant_group_id": None,
        },
        {
            "document_id": "mat_b",
            "project_id": "proj_t",
            "document_role": "enterprise_material",
            "material_type": "certification",
            "title": "认证证书（测试）",
            "file_name": "mat_b.pdf",
            "local_path": "missing/mat_b.pdf",
            "sha256": "3" * 64,
            "page_count": 1,
            "data_origin": "synthetic",
            "synthetic": True,
            "public_source_url": None,
            "original_license": "synthetic_generated_no_real_world_effect",
            "can_local_view_by_named_reviewers": True,
            "external_provider_allowed": False,
            "annotation_text_commit_allowed": True,
            "license_note": "合成测试夹具",
            "template_group_id": "tpl_b",
            "ocr_variant_group_id": None,
        },
    ]
    queries = [
        {
            "query_id": "rq_t_001",
            "query_group_id": "req_t_001",
            "project_id": "proj_t",
            "tender_document_id": "tender_t",
            "tender_sha256": "1" * 64,
            "requirement_id": "req_t_001",
            "requirement_name": "提供营业执照副本扫描件",
            "requirement_text": "提供营业执照副本扫描件",
            "source_text": "1. 提供营业执照副本扫描件。",
            "source_page_number": 1,
            "source_block_ids": ["block_0001_0001"],
            "category": "qualification",
            "mandatory": True,
            "package_scope": "通用",
            "condition": None,
            "expected_material_types": ["business_license"],
            "search_aliases": [],
            "annotation_status": "draft",
            "annotator_ids": [],
            "reviewer_id": None,
            "annotation_version": "1.0.0",
            "pool_status": "pending_review",
            "pool_document_ids": ["mat_a", "mat_b"],
            "pool_frozen_at": "2026-12-22",
            "adjudicator_id": None,
            "adjudication_note": None,
            "tags": ["pilot"],
            "atomicity_note": None,
            "derivation_note": None,
        }
    ]
    manifest = {
        "dataset_id": "fixture_dataset",
        "schema_version": "1.0.0",
        "created_at": "2026-12-22",
        "status": "pilot",
        "report_label": "小样本开发基线（测试夹具）",
        "purpose": "offline_evidence_retrieval_evaluation",
        "source_revision": "0" * 40,
        "annotation_guide_version": "1.0.0",
        "parser_profiles": [profile],
        "license_policy": "per_document_manifest",
        "split_method": "pilot_single_project",
        "counts": {
            "projects": 1,
            "queries": 1,
            "documents": 3,
            "evidence_groups": 0,
            "judgments": 0,
        },
        "notes": "test fixture",
    }
    splits = {
        "dataset_id": "fixture_dataset",
        "split_method": "pilot_single_project",
        "created_at": "2026-12-22",
        "split_status": "pilot_single_project_not_statistically_independent",
        "assignments": {
            "project": {"proj_t": "pilot"},
            "template_group": {"tpl_a": "pilot", "tpl_b": "pilot"},
            "ocr_variant_group": {},
        },
        "folds": [],
        "notes": "test fixture",
    }
    _common.write_json(dataset_dir / "manifest.json", manifest)
    _common.write_jsonl(dataset_dir / "documents.jsonl", docs)
    _common.write_jsonl(dataset_dir / "queries.jsonl", queries)
    _common.write_jsonl(dataset_dir / "judgments.jsonl", [])
    _common.write_json(dataset_dir / "splits.json", splits)
    (dataset_dir / "disagreements.jsonl").write_text("", encoding="utf-8")
    (dataset_dir / "exclusions.jsonl").write_text("", encoding="utf-8")

    parsed_docs = {
        "tender_t": _parsed(
            "tender_t",
            DocumentRole.tender,
            None,
            [
                ("block_0001_0001", "1. 提供营业执照副本扫描件。"),
                ("block_0001_0002", "2. 提供 ISO9001 质量管理体系认证证书。"),
            ],
        ),
        "mat_a": _parsed(
            "mat_a",
            DocumentRole.enterprise_material,
            MaterialType.business_license,
            [
                (
                    "block_0001_0001",
                    "营业执照 副本 名称 测试公司 统一社会信用代码 TEST-001",
                )
            ],
        ),
        "mat_b": _parsed(
            "mat_b",
            DocumentRole.enterprise_material,
            MaterialType.certification,
            [
                (
                    "block_0001_0001",
                    "质量管理体系认证证书 ISO 9001:2015 有效期至 2027年05月31日",
                )
            ],
        ),
    }
    for doc_id, parsed in parsed_docs.items():
        _common.write_json(blocks_dir / f"{doc_id}.json", parsed.model_dump(mode="json"))
    return dataset_dir


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )


def _judgment(
    *,
    query_id: str = "rq_t_001",
    group_id: str = "eg_a",
    document_id: str = "mat_a",
    sha: str = "2" * 64,
    grade: int = 3,
    polarity: str = "supports",
    relation_type: str = "none",
    joint: bool = False,
    block_ids: list[str] | None = None,
    quote: str = "营业执照 副本",
    negative_reason: str | None = None,
) -> dict[str, Any]:
    spans = []
    if grade >= 1:
        spans.append(
            {
                "page_number": 1,
                "block_ids": block_ids or ["block_0001_0001"],
                "quote": quote,
                "span_type": "text",
                "table_coordinates": None,
                "quality_flags": [],
            }
        )
    return {
        "query_id": query_id,
        "evidence_group_id": group_id,
        "document_id": document_id,
        "document_sha256": sha,
        "relevance_grade": grade,
        "decision_polarity": polarity,
        "relation_type": relation_type,
        "joint_support": joint,
        "spans": spans,
        "negative_reason": negative_reason,
        "judgment_status": "adjudicated",
        "annotation_note": "测试标注说明",
        "annotator_ids": ["ann_a", "ann_b"],
        "reviewer_id": "reviewer_1",
        "annotation_version": "1.0.0",
    }


def test_valid_dataset_validates(tmp_path: Path) -> None:
    dataset_dir = make_fixture_dataset(tmp_path)
    result = validate_dataset.validate_dataset(
        dataset_dir, blocks_dir=tmp_path / "blocks"
    )
    assert result.ok, result.errors
    assert result.stats["queries"] == 1
    assert result.stats["documents"] == 3


def test_validator_reports_schema_and_semantic_errors(tmp_path: Path) -> None:
    dataset_dir = make_fixture_dataset(tmp_path)
    query_path = dataset_dir / "queries.jsonl"
    original_queries = _read_jsonl(query_path)

    # Schema error: invalid category.
    bad = [dict(original_queries[0], category="not_a_category")]
    _write_jsonl(query_path, bad)
    result = validate_dataset.validate_dataset(
        dataset_dir, blocks_dir=tmp_path / "blocks"
    )
    assert not result.ok
    assert any("category" in error for error in result.errors)

    # Block/page/quote checks.
    for mutation, expected in (
        ({"source_page_number": 99}, "out of range"),
        ({"source_block_ids": ["block_missing"]}, "not found on page"),
        ({"source_text": "完全不存在的原文"}, "not a contiguous substring"),
    ):
        row = dict(original_queries[0], **mutation)
        _write_jsonl(query_path, [row])
        result = validate_dataset.validate_dataset(
            dataset_dir, blocks_dir=tmp_path / "blocks"
        )
        assert not result.ok
        assert any(expected in error for error in result.errors), result.errors

    _write_jsonl(query_path, original_queries)

    # Split leakage between project and synthetic template group.
    splits_path = dataset_dir / "splits.json"
    splits = json.loads(splits_path.read_text(encoding="utf-8"))
    splits["assignments"]["template_group"]["tpl_b"] = "holdout"
    splits_path.write_text(json.dumps(splits, ensure_ascii=False), encoding="utf-8")
    result = validate_dataset.validate_dataset(
        dataset_dir, blocks_dir=tmp_path / "blocks"
    )
    assert not result.ok
    assert any("leakage" in error for error in result.errors)

    # Document hash error.
    splits_path.write_text(
        json.dumps(
            {
                **splits,
                "assignments": {
                    "project": {"proj_t": "pilot"},
                    "template_group": {"tpl_a": "pilot", "tpl_b": "pilot"},
                    "ocr_variant_group": {},
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    docs_path = dataset_dir / "documents.jsonl"
    docs = _read_jsonl(docs_path)
    docs[0]["sha256"] = "not-a-hash"
    _write_jsonl(docs_path, docs)
    result = validate_dataset.validate_dataset(
        dataset_dir, blocks_dir=tmp_path / "blocks"
    )
    assert not result.ok
    assert any("sha256" in error for error in result.errors)


def test_validator_checks_judgments_and_no_evidence_queries(tmp_path: Path) -> None:
    dataset_dir = make_fixture_dataset(tmp_path)
    judgments_path = dataset_dir / "judgments.jsonl"

    # Grade 0 without negative_reason.
    bad_judgment = _judgment(grade=0, block_ids=[], quote="")
    _write_jsonl(judgments_path, [bad_judgment])
    result = validate_dataset.validate_dataset(
        dataset_dir, blocks_dir=tmp_path / "blocks"
    )
    assert not result.ok
    assert any("negative_reason" in error for error in result.errors)

    # Valid judgment quote mismatch.
    bad_quote = _judgment(quote="证书编号不存在")
    _write_jsonl(judgments_path, [bad_quote])
    result = validate_dataset.validate_dataset(
        dataset_dir, blocks_dir=tmp_path / "blocks"
    )
    assert not result.ok
    assert any("quote" in error for error in result.errors)

    # Valid judgment updates counts? Counts are still 0 in manifest; expect count error only.
    _write_jsonl(judgments_path, [_judgment()])
    result = validate_dataset.validate_dataset(
        dataset_dir, blocks_dir=tmp_path / "blocks"
    )
    assert any("counts" in error for error in result.errors)

    # No-evidence query requires two annotators and frozen pool.
    _write_jsonl(judgments_path, [])
    query_path = dataset_dir / "queries.jsonl"
    queries = _read_jsonl(query_path)
    queries[0]["pool_status"] = "no_relevant_evidence_in_pool"
    _write_jsonl(query_path, queries)
    result = validate_dataset.validate_dataset(
        dataset_dir, blocks_dir=tmp_path / "blocks"
    )
    assert not result.ok
    assert any("requires at least 2 annotator_ids" in error for error in result.errors)


def _candidate(doc_id: str, block_id: str, page: int = 1) -> dict[str, Any]:
    return {
        "document_id": doc_id,
        "page_number": page,
        "block_ids": [block_id],
    }


def test_metrics_recall_mrr_ndcg_and_judged_coverage() -> None:
    query = {
        "query_id": "rq_t_001",
        "project_id": "proj_t",
        "category": "qualification",
        "mandatory": True,
        "pool_status": "pending_review",
    }
    judgments = [
        _judgment(
            group_id="eg_grade2",
            document_id="mat_b",
            sha="3" * 64,
            grade=2,
            quote="质量管理体系认证证书",
        ),
        _judgment(
            group_id="eg_grade3",
            document_id="mat_a",
            sha="2" * 64,
            grade=3,
            quote="营业执照 副本",
        ),
    ]
    groups = retrieval_metrics.build_evidence_groups(judgments)["rq_t_001"]
    assert [group["grade"] for group in groups] == [2, 3]

    candidates = [
        _candidate("mat_b", "block_0001_0001"),
        _candidate("mat_a", "block_0001_0001"),
        _candidate("mat_unjudged", "block_0001_0001"),
    ]
    metrics = retrieval_metrics.evaluate_query(
        query, candidates, judgments, k_values=[1, 3]
    )
    assert metrics["by_k"]["1"]["evidence_recall"] == 0.5
    assert metrics["by_k"]["1"]["decisive_recall"] == 0.0
    assert metrics["by_k"]["1"]["requirement_success"] == 1.0
    assert metrics["by_k"]["3"]["evidence_recall"] == 1.0
    assert metrics["by_k"]["3"]["decisive_recall"] == 1.0
    assert metrics["mrr"] == 1.0
    assert metrics["by_k"]["1"]["judged_coverage"] == 1.0
    assert metrics["by_k"]["3"]["judged_coverage"] == pytest.approx(2 / 3, abs=1e-6)
    assert metrics["by_k"]["1"]["ndcg"] == pytest.approx(2 / 3, abs=1e-6)
    assert metrics["by_k"]["1"]["document_recall"] == 0.5
    assert metrics["by_k"]["1"]["document_success"] == 1.0
    assert metrics["by_k"]["1"]["wrong_block_only_gold_document_ids"] == []
    assert metrics["by_k"]["1"]["document_hit_without_evidence_block"] is False


def test_document_hit_but_wrong_block_is_recorded_separately() -> None:
    query = {
        "query_id": "rq_wrong_block",
        "project_id": "proj_t",
        "category": "qualification",
        "mandatory": True,
        "pool_status": "pending_review",
    }
    judgments = [
        _judgment(
            query_id="rq_wrong_block",
            group_id="eg_a",
            document_id="mat_a",
            sha="2" * 64,
            grade=3,
            quote="营业执照 副本",
        )
    ]
    # Same document returned, but with a different block than the judged span.
    candidates = [
        _candidate("mat_a", "block_other", page=1),
    ]
    metrics = retrieval_metrics.evaluate_query(
        query, candidates, judgments, k_values=[1]
    )
    row = metrics["by_k"]["1"]
    assert row["document_recall"] == 1.0
    assert row["document_success"] == 1.0
    assert row["evidence_recall"] == 0.0
    assert row["requirement_success"] == 0.0
    assert row["wrong_block_only_gold_document_ids"] == ["mat_a"]
    assert row["document_hit_without_evidence_block"] is True

    aggregate = retrieval_metrics.aggregate_query_metrics([metrics], [1])
    agg_k = aggregate["by_k"]["1"]
    assert agg_k["document_recall"] == 1.0
    assert agg_k["evidence_recall"] == 0.0
    assert agg_k["wrong_block_only_gold_document_queries"] == 1
    assert agg_k["document_hit_without_evidence_block_queries"] == 1


def test_metrics_joint_support_requires_all_spans() -> None:
    query = {
        "query_id": "rq_joint",
        "project_id": "proj_t",
        "pool_status": "pending_review",
    }
    judgments = [
        _judgment(
            query_id="rq_joint",
            group_id="eg_joint",
            document_id="mat_a",
            sha="2" * 64,
            grade=3,
            relation_type="joint_support",
            joint=True,
            quote="营业执照 副本",
        ),
        _judgment(
            query_id="rq_joint",
            group_id="eg_joint",
            document_id="mat_b",
            sha="3" * 64,
            grade=3,
            relation_type="joint_support",
            joint=True,
            quote="质量管理体系认证证书",
        ),
    ]
    one_candidate = [_candidate("mat_a", "block_0001_0001")]
    partial = retrieval_metrics.evaluate_query(
        query, one_candidate, judgments, k_values=[1]
    )
    assert partial["by_k"]["1"]["evidence_recall"] == 0.0
    assert partial["by_k"]["1"]["joint_support_complete"] == 0.0

    both = one_candidate + [_candidate("mat_b", "block_0001_0001")]
    complete = retrieval_metrics.evaluate_query(query, both, judgments, k_values=[2])
    assert complete["by_k"]["2"]["evidence_recall"] == 1.0
    assert complete["by_k"]["2"]["joint_support_complete"] == 1.0
    assert complete["mrr"] == 0.5  # completion rank is max(first-hit ranks) = 2


def test_metrics_no_evidence_false_retrieval() -> None:
    query = {
        "query_id": "rq_none",
        "project_id": "proj_t",
        "pool_status": "no_relevant_evidence_in_pool",
    }
    judgment = _judgment(
        query_id="rq_none",
        group_id="eg_neg",
        grade=0,
        block_ids=[],
        quote="",
        negative_reason="wrong_certificate_scope",
    )
    metrics = retrieval_metrics.evaluate_query(
        query, [_candidate("mat_a", "block_0001_0001")], [judgment], k_values=[1]
    )
    assert metrics["no_evidence"]["candidate_count"] == 1
    assert metrics["no_evidence"]["judged_false_count"] == 1
    assert metrics["no_evidence"]["false_retrieval_rate"] == 1.0


def test_bootstrap_project_ci_requires_multiple_projects() -> None:
    single = [
        {
            "query_id": "rq1",
            "project_id": "proj_a",
            "has_positive_evidence": True,
            "mrr": 1.0,
            "by_k": {
                "1": {
                    "evidence_recall": 1.0,
                    "decisive_recall": 1.0,
                    "requirement_success": 1.0,
                    "ndcg": 1.0,
                }
            },
        }
    ]
    empty = retrieval_metrics.bootstrap_project_ci(single, [1])
    assert empty["n_boot"] == 0

    multi = [
        single[0],
        {
            **single[0],
            "query_id": "rq2",
            "project_id": "proj_b",
            "mrr": 0.5,
            "by_k": {
                "1": {
                    "evidence_recall": 0.0,
                    "decisive_recall": 0.0,
                    "requirement_success": 0.0,
                    "ndcg": 0.0,
                }
            },
        },
    ]
    result = retrieval_metrics.bootstrap_project_ci(multi, [1], n_boot=50, seed=7)
    assert result["n_projects"] == 2
    assert result["n_boot"] == 50
    assert "mrr" in result["intervals"]
    assert result["intervals"]["mrr"]["low"] <= result["intervals"]["mrr"]["high"]


def test_weighted_kappa_and_agreement() -> None:
    raw, kappa = compute_agreement.weighted_cohen_kappa(
        [(0, 0), (1, 1), (2, 2), (3, 3)]
    )
    assert raw == 1.0
    assert kappa == 1.0
    raw, kappa = compute_agreement.weighted_cohen_kappa([(0, 1), (1, 0), (2, 2), (3, 3)])
    assert raw == 0.5
    assert kappa is not None and 0 < kappa < 1

    cells_a = {
        ("rq1", "mat_a"): {"grade": 3, "pages": {1}, "blocks": {"b1"}},
        ("rq1", "mat_b"): {"grade": 0, "pages": set(), "blocks": set()},
    }
    cells_b = {
        ("rq1", "mat_a"): {"grade": 3, "pages": {1}, "blocks": {"b1"}},
        ("rq1", "mat_b"): {"grade": 1, "pages": set(), "blocks": set()},
    }
    report = compute_agreement.compute_agreement(cells_a, cells_b)
    assert report["summary"]["key_evidence_existence_agreement"] == 1.0
    assert report["summary"]["positive_locator_agreement"] == 1.0
    assert report["grade_disagreements"]


def test_retrieval_trace_matches_search_without_behavior_change() -> None:
    def mat(doc_id, material_type, text, project_id="proj_1"):
        return MaterialRecord(
            project_id=project_id,
            document=make_parsed_document(
                doc_id,
                role=DocumentRole.enterprise_material,
                material_type=material_type,
                pages=[[(f"{doc_id}_b1", text)]],
            ),
        )

    index = EvidenceIndex(
        [
            mat(
                "syn_001",
                MaterialType.business_license,
                "营业执照 名称 测试公司 统一社会信用代码 DEMO-001",
            ),
            mat(
                "syn_002",
                MaterialType.certification,
                "质量管理体系认证证书 ISO 9001:2015 有效期至 2027年05月31日",
            ),
            mat(
                "foreign",
                MaterialType.business_license,
                "营业执照 其他公司",
                project_id="proj_other",
            ),
        ]
    )
    requirement = Requirement(
        id="req_1",
        project_id="proj_1",
        category=RequirementCategory.qualification,
        name="营业执照",
        description="投标人应提供营业执照副本扫描件",
        mandatory=True,
        source=EvidenceRef(
            document_id="tender_1",
            page_number=1,
            block_ids=["tender_block"],
            source_text="提供营业执照副本扫描件",
        ),
    )
    plain = index.search(project_id="proj_1", requirement=requirement, top_k=2)
    traced, trace = index.search_with_trace(
        project_id="proj_1", requirement=requirement, top_k=2
    )
    assert [(item.document_id, item.block_ids, item.score) for item in plain] == [
        (item.document_id, item.block_ids, item.score) for item in traced
    ]
    diag = trace.to_dict()
    assert diag["total_blocks"] == 3
    assert diag["excluded_project"] == 1
    assert diag["excluded_material_type"] >= 1
    assert (
        diag["excluded_project"]
        + diag["excluded_material_type"]
        + diag["excluded_strong_term_document"]
        + diag["eligible_blocks"]
        == diag["total_blocks"]
    )


def test_blind_worksheet_and_evaluate_cli_on_fixture(tmp_path: Path) -> None:
    dataset_dir = make_fixture_dataset(tmp_path)
    blocks_dir = tmp_path / "blocks"
    worksheets_dir = make_blind_worksheet.generate_worksheets(
        dataset_dir,
        blocks_dir=blocks_dir,
        output_dir=tmp_path / "worksheets",
    )
    assert (worksheets_dir / "worksheet_A.csv").is_file()
    assert (worksheets_dir / "query_list.md").read_text(encoding="utf-8")
    worksheet_text = (worksheets_dir / "worksheet_A.csv").read_text(encoding="utf-8-sig")
    assert "rq_t_001,mat_a" in worksheet_text
    assert "score" not in worksheet_text.lower()
    materials_text = (worksheets_dir / "materials" / "mat_a.md").read_text(encoding="utf-8")
    assert "block_0001_0001" in materials_text

    # Add one adjudicated judgment and update manifest counts to test metrics output.
    judgment = _judgment()
    _write_jsonl(dataset_dir / "judgments.jsonl", [judgment])
    manifest = json.loads((dataset_dir / "manifest.json").read_text(encoding="utf-8"))
    manifest["counts"]["evidence_groups"] = 1
    manifest["counts"]["judgments"] = 1
    (dataset_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False), encoding="utf-8"
    )
    report, traces = evaluate_retriever.run_evaluation(
        dataset_dir, blocks_dir=blocks_dir, top_k=6
    )
    assert report["metrics_available"] is True
    assert report["counts"]["judgments_adjudicated"] == 1
    assert report["aggregate"]["by_k"]["6"]["evidence_recall"] == 1.0
    assert report["aggregate"]["mrr"] == 1.0
    assert len(traces) == 1
    markdown = evaluate_retriever.render_markdown(report)
    assert "P0 检索基线报告" in markdown
    assert "Evidence Recall" in markdown


def test_evaluate_retriever_supports_p2_presets_with_distinct_config_hash(
    tmp_path: Path,
) -> None:
    import baseline_adapter

    dataset_dir = make_fixture_dataset(tmp_path)
    blocks_dir = tmp_path / "blocks"
    judgment = _judgment()
    _write_jsonl(dataset_dir / "judgments.jsonl", [judgment])
    manifest = json.loads((dataset_dir / "manifest.json").read_text(encoding="utf-8"))
    manifest["counts"]["evidence_groups"] = 1
    manifest["counts"]["judgments"] = 1
    (dataset_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False), encoding="utf-8"
    )

    baseline_report, baseline_traces = evaluate_retriever.run_evaluation(
        dataset_dir,
        blocks_dir=blocks_dir,
        top_k=6,
        retriever_name="bm25_baseline",
    )
    scheme_report, scheme_traces = evaluate_retriever.run_evaluation(
        dataset_dir,
        blocks_dir=blocks_dir,
        top_k=6,
        retriever_name="bm25_scheme_a",
    )
    assert baseline_report["retriever_name"] == "bm25_baseline"
    assert scheme_report["retriever_name"] == "bm25_scheme_a"
    assert (
        baseline_report["retrieval_config"]["config_version"]
        == "baseline_v1"
    )
    assert scheme_report["retrieval_config"]["config_version"] == "scheme_a_v1"
    assert (
        baseline_report["retrieval_config_hash"]
        != scheme_report["retrieval_config_hash"]
    )
    assert (
        scheme_report["retrieval_config"]["retrieval_policy_hash"]
        == baseline_adapter.RETRIEVER_PRESETS["bm25_scheme_a"].config_hash
    )
    assert scheme_report["aggregate"]["by_k"]["6"]["evidence_recall"] == 1.0
    assert scheme_report["acceptance_checks"]["cross_project_candidate_count"] == 0
    assert baseline_report["aggregate"]["citation_grounding_rate"] == 1.0
    assert scheme_report["aggregate"]["citation_grounding_rate"] == 1.0
    assert scheme_traces[0]["diagnostics"]["config_version"] == "scheme_a_v1"
    assert (
        scheme_traces[0]["diagnostics"]["config_hash"]
        == baseline_adapter.RETRIEVER_PRESETS["bm25_scheme_a"].config_hash
    )
    assert len(baseline_traces) == 1
