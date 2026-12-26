#!/usr/bin/env python3
"""Build retrieval-schema gold + E2E expectations for synthetic_e2e_v1.

Run with the backend environment (needs pdfplumber + backend app):

    backend/.venv/bin/python evaluation/synthetic_e2e/generator/build_gold.py

Flow: render the tender first (render_tender.py), freeze local parses of the
tender and the seed synthetic materials, locate every fact quote inside the
parsed blocks of its stated page, then emit documents/queries/judgments in
the existing retrieval_dataset schema plus parser-agnostic expected.jsonl.
Scanned twins are deliberately excluded from documents.jsonl (image-only
pages cannot ground spans for pdfplumber); their parsing expectations go to
expected.jsonl and exclusions.jsonl.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]
RETRIEVAL_TOOLS = REPO_ROOT / "evaluation" / "retrieval" / "tools"
DATASET_DIR = (
    REPO_ROOT / "evaluation" / "synthetic_e2e" / "datasets" / "synthetic_e2e_v1"
)
if str(RETRIEVAL_TOOLS) not in sys.path:
    sys.path.insert(0, str(RETRIEVAL_TOOLS))
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

import pdfplumber
from _common import (
    compute_parser_profile,
    norm_ws,
    parse_pdf_document,
    resolve_local_path,
    sha256_file,
    write_json,
    write_jsonl,
)


def page_count(path: Path) -> int:
    with pdfplumber.open(path) as pdf:
        return len(pdf.pages)


def find_span(parsed: Any, page_number: int, quote: str) -> list[str]:
    page = next(item for item in parsed.pages if item.page_number == page_number)
    concatenated = ""
    block_ranges: list[tuple[int, int, str]] = []
    for block in page.blocks:
        normalized = norm_ws(block.text)
        start = len(concatenated)
        concatenated += normalized
        block_ranges.append((start, len(concatenated), block.block_id))
    needle = norm_ws(quote)
    index = concatenated.find(needle)
    if index < 0:
        raise ValueError(f"quote not found on page {page_number}: {quote[:60]!r}")
    end = index + len(needle)
    return [
        block_id
        for start, stop, block_id in block_ranges
        if stop > index and start < end
    ]


def document_record(
    *,
    document_id: str,
    project_id: str,
    role: str,
    material_type: str | None,
    title: str,
    file_name: str,
    local_path: str,
    template_group_id: str | None,
) -> dict[str, Any]:
    path = resolve_local_path(local_path)
    return {
        "document_id": document_id,
        "project_id": project_id,
        "document_role": role,
        "material_type": material_type,
        "title": title,
        "file_name": file_name,
        "local_path": local_path,
        "sha256": sha256_file(path),
        "page_count": page_count(path),
        "data_origin": "synthetic",
        "synthetic": True,
        "public_source_url": None,
        "original_license": "synthetic_generated_no_real_world_effect",
        "can_local_view_by_named_reviewers": True,
        "external_provider_allowed": True,
        "annotation_text_commit_allowed": True,
        "license_note": "合成生成器生成的虚构材料，无真实证照效力；四类外发目标均已授权，仅用于本地评测。",
        "template_group_id": template_group_id,
        "ocr_variant_group_id": None,
    }


def build_project(facts, project):
    project_id = project["project_id"]
    tender_spec = project["tender"]

    documents: list[dict[str, Any]] = [
        document_record(
            document_id=tender_spec["document_id"],
            project_id=project_id,
            role="tender",
            material_type=None,
            title=tender_spec["title"],
            file_name=tender_spec["file_name"],
            local_path=tender_spec["local_path"],
            template_group_id=None,
        )
    ]
    for material in project["materials"]:
        documents.append(
            document_record(
                document_id=material["document_id"],
                project_id=project_id,
                role="enterprise_material",
                material_type=material["material_type"],
                title=material["title"],
                file_name=material["file_name"],
                local_path=material["local_path"],
                template_group_id=material["template_group_id"],
            )
        )
    by_id = {record["document_id"]: record for record in documents}
    material_ids = [item["document_id"] for item in project["materials"]]
    parsed_by_id = {
        doc_id: parse_pdf_document(record) for doc_id, record in by_id.items()
    }
    tender_sha = by_id[tender_spec["document_id"]]["sha256"]

    queries: list[dict[str, Any]] = []
    judgments: list[dict[str, Any]] = []
    expected_rows: list[dict[str, Any]] = []
    for requirement in project["requirements"]:
        source_block_ids = find_span(
            parsed_by_id[tender_spec["document_id"]],
            requirement["source_page"],
            requirement["source_quote"],
        )
        has_positive = any(item["grade"] >= 2 for item in requirement["evidence"])
        queries.append(
            {
                "query_id": requirement["query_id"],
                "query_group_id": requirement["requirement_id"],
                "project_id": project_id,
                "tender_document_id": tender_spec["document_id"],
                "tender_sha256": tender_sha,
                "requirement_id": requirement["requirement_id"],
                "requirement_name": requirement["name"],
                "requirement_text": requirement["text"],
                "source_text": requirement["source_quote"],
                "source_page_number": requirement["source_page"],
                "source_block_ids": source_block_ids,
                "category": requirement["category"],
                "mandatory": requirement["mandatory"],
                "package_scope": "合成端到端项目通用",
                "condition": None,
                "expected_material_types": requirement["expected_material_types"],
                "search_aliases": [],
                "annotation_status": "generated",
                "annotator_ids": ["synthetic_generator"],
                "reviewer_id": "synthetic_generator",
                "annotation_version": "1.0.0",
                "pool_status": (
                    "has_positive_evidence"
                    if has_positive
                    else "no_relevant_evidence_in_pool"
                ),
                "pool_document_ids": material_ids,
                "pool_frozen_at": facts["created_at"],
                "adjudicator_id": "synthetic_generator",
                "adjudication_note": (
                    "合成生成器自动金标：材料池中存在等级 2/3 证据。"
                    if has_positive
                    else "合成生成器自动金标：事实库确认当前材料池无对应证据。"
                ),
                "related_requirement_ids": [requirement["requirement_id"]],
                "tags": ["pilot"],
                "atomicity_note": "合成生成器定义的原子要求。",
                "derivation_note": None,
            }
        )
        evidence_by_doc = {
            item["document_id"]: item for item in requirement["evidence"]
        }
        for doc_id in material_ids:
            record = by_id[doc_id]
            spec = evidence_by_doc.get(doc_id)
            spans: list[dict[str, Any]] = []
            if spec:
                pages = parsed_by_id[doc_id].pages
                for quote in spec["quotes"]:
                    located_page = None
                    located_blocks: list[str] = []
                    for page in pages:
                        try:
                            located_blocks = find_span(
                                parsed_by_id[doc_id], page.page_number, quote
                            )
                            located_page = page.page_number
                            break
                        except ValueError:
                            continue
                    if located_page is None:
                        raise ValueError(
                            f"evidence quote not found in {doc_id}: {quote[:60]!r}"
                        )
                    spans.append(
                        {
                            "page_number": located_page,
                            "block_ids": located_blocks,
                            "quote": quote,
                            "span_type": "text",
                            "table_coordinates": None,
                            "quality_flags": [],
                        }
                    )
                judgments.append(
                    {
                        "query_id": requirement["query_id"],
                        "evidence_group_id": spec.get(
                            "joint_group_id", f"eg_{requirement['query_id']}_{doc_id}"
                        ),
                        "document_id": doc_id,
                        "document_sha256": record["sha256"],
                        "relevance_grade": spec["grade"],
                        "decision_polarity": spec["polarity"],
                        "relation_type": spec["relation_type"],
                        "joint_support": spec["joint_support"],
                        "spans": spans,
                        "negative_reason": spec.get("negative_reason"),
                        "judgment_status": "adjudicated",
                        "label_source": "synthetic_generator",
                        "annotation_note": spec["note"],
                        "annotator_ids": ["synthetic_generator"],
                        "reviewer_id": "synthetic_generator",
                        "annotation_version": "1.0.0",
                    }
                )
            else:
                judgments.append(
                    {
                        "query_id": requirement["query_id"],
                        "evidence_group_id": f"eg_{requirement['query_id']}_{doc_id}",
                        "document_id": doc_id,
                        "document_sha256": record["sha256"],
                        "relevance_grade": 0,
                        "decision_polarity": "unknown",
                        "relation_type": "none",
                        "joint_support": False,
                        "spans": [],
                        "negative_reason": "wrong_scope",
                        "judgment_status": "adjudicated",
                        "label_source": "synthetic_generator",
                        "annotation_note": "该材料与本条要求无实质关系，作为无关判例标注。",
                        "annotator_ids": ["synthetic_generator"],
                        "reviewer_id": "synthetic_generator",
                        "annotation_version": "1.0.0",
                    }
                )
        expected_rows.append(
            {
                "item_type": "requirement",
                "project_id": project_id,
                "requirement_id": requirement["requirement_id"],
                "query_id": requirement["query_id"],
                "category": requirement["category"],
                "mandatory": requirement["mandatory"],
                "expected_status": requirement["expected_status"],
                "source_page": requirement["source_page"],
                "source_quote": requirement["source_quote"],
                "evidence": [
                    {
                        "document_id": item["document_id"],
                        "grade": item["grade"],
                        "polarity": item["polarity"],
                        "quotes": item["quotes"],
                    }
                    for item in requirement["evidence"]
                ],
            }
        )

    exclusions: list[dict[str, Any]] = []
    for twin in project.get("scanned_twins", []):
        if twin.get("relative_path"):
            twin_path = REPO_ROOT / twin["relative_path"]
        else:
            twin_path = DATASET_DIR / "pdfs" / "scanned" / twin["output_file_name"]
        if not twin_path.is_file():
            raise FileNotFoundError(
                f"scanned twin missing (run render scripts): {twin_path}"
            )
        expected_rows.append(
            {
                "item_type": twin.get(
                    "expected_item_type", "scanned_document_expectation"
                ),
                "project_id": project_id,
                "source_document_id": twin["source_document_id"],
                "file_name": twin["output_file_name"],
                "relative_path": twin.get("relative_path"),
                "expected_needs_ocr_pages": [1],
                "gold_quotes": twin["gold_quotes"],
                "degradation": twin.get("degradation"),
            }
        )
        exclusions.append(
            {
                "item_type": "document",
                "item_id": twin["output_file_name"],
                "reason": "image-only scanned twin excluded from pdfplumber retrieval slice; parsing expectations recorded in expected.jsonl",
                "recorded_at": facts["created_at"],
                "recorded_by": "synthetic_generator",
            }
        )

    return documents, queries, judgments, expected_rows, exclusions


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write", action="store_true", help="write dataset files (default: dry run)"
    )
    args = parser.parse_args()

    facts = json.loads((HERE / "facts.v1.json").read_text(encoding="utf-8"))
    documents: list[dict[str, Any]] = []
    queries: list[dict[str, Any]] = []
    judgments: list[dict[str, Any]] = []
    expected_rows: list[dict[str, Any]] = []
    exclusions: list[dict[str, Any]] = []
    project_splits: dict[str, str] = {}
    template_splits: dict[str, str] = {}
    for project_item in facts["projects"]:
        split = project_item.get("split", "dev")
        project_splits[project_item["project_id"]] = split
        for material in project_item["materials"]:
            template_splits[material["template_group_id"]] = split
        p_docs, p_queries, p_judgments, p_expected, p_exclusions = build_project(
            facts, project_item
        )
        documents.extend(p_docs)
        queries.extend(p_queries)
        judgments.extend(p_judgments)
        expected_rows.extend(p_expected)
        exclusions.extend(p_exclusions)

    manifest = {
        "dataset_id": "synthetic_e2e_v1",
        "schema_version": "1.0.0",
        "created_at": facts["created_at"],
        "status": "main",
        "report_label": "合成受控自动金标（多项目合成招标与材料；非人工双盲）",
        "purpose": "offline_evidence_retrieval_evaluation",
        "source_revision": subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip(),
        "annotation_guide_version": "1.0.0",
        "parser_profiles": [compute_parser_profile()],
        "license_policy": "per_document_manifest",
        "split_method": "group_by_tender_project",
        "evaluation_reference_date": facts["reference_date"],
        "evaluation_reference_date_basis": "合成生成器事实库固定的参考日期",
        "label_provenance": "synthetic_generator",
        "counts": {
            "projects": len(project_splits),
            "queries": len(queries),
            "documents": len(documents),
            "evidence_groups": len(
                {(j["query_id"], j["evidence_group_id"]) for j in judgments}
            ),
            "judgments": len(judgments),
        },
        "notes": "多项目合成集：开发项目用于调参，留出项目冻结配置后验收；仍为合成受控自动金标，不作真实质量结论。",
    }
    splits = {
        "dataset_id": "synthetic_e2e_v1",
        "split_method": "group_by_tender_project",
        "created_at": facts["created_at"],
        "split_status": "frozen",
        "assignments": {
            "project": project_splits,
            "template_group": template_splits,
            "ocr_variant_group": {},
        },
        "folds": [],
        "notes": "按项目分组切分：proj_synthetic_e2e_001-004 为 dev，005-006 为 holdout；模板组与所属项目同 split。",
    }

    if not args.write:
        print(
            f"dry run: {len(documents)} documents, {len(queries)} queries, "
            f"{len(judgments)} judgments, {len(expected_rows)} expected rows"
        )
        return 0

    DATASET_DIR.mkdir(parents=True, exist_ok=True)
    write_json(DATASET_DIR / "manifest.json", manifest)
    write_json(DATASET_DIR / "splits.json", splits)
    write_jsonl(DATASET_DIR / "documents.jsonl", documents)
    write_jsonl(DATASET_DIR / "queries.jsonl", queries)
    write_jsonl(DATASET_DIR / "judgments.jsonl", judgments)
    write_jsonl(DATASET_DIR / "expected.jsonl", expected_rows)
    write_jsonl(DATASET_DIR / "exclusions.jsonl", exclusions)
    write_jsonl(DATASET_DIR / "disagreements.jsonl", [])
    (DATASET_DIR / "facts.snapshot.json").write_text(
        json.dumps(facts, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"wrote dataset to {DATASET_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
