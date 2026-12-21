#!/usr/bin/env python3
"""Run the P1-01 local pdfplumber channel on tender_001 and trace 25 GT snippets.

Usage (from repository root):
    PYTHONPATH=backend /path/to/python evaluation/parsing/evaluate_local_tender_001.py

Outputs:
- evaluation/parsing/local_tender_001_results.json (committed summary)
- data/tmp/evaluation/tender_001.parsed.json (ignored full raw parsed output)
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.ports import ParseDocumentInput
from app.schemas.document import DataPolicy, Document
from app.schemas.evidence import EvidenceRef
from app.schemas.parsing import ParsedDocument, ParsedPage
from app.schemas.project import Project
from app.schemas.validation import (
    EvidenceValidationError,
    normalize_whitespace,
    verify_evidence_ref,
)
from app.services.parsing import DocumentParsingService

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PDF = (
    REPO_ROOT / "data" / "seed" / "tenders" / "raw" / "henan_ai_support_platform_tender_2025.pdf"
)
DEFAULT_GT = (
    REPO_ROOT / "data" / "seed" / "annotations" / "tender_001" / "requirements.json"
)
DEFAULT_OUTPUT = REPO_ROOT / "evaluation" / "parsing" / "local_tender_001_results.json"
DEFAULT_RAW_OUTPUT = REPO_ROOT / "data" / "tmp" / "evaluation" / "tender_001.parsed.json"

_TABLE_WARNING_CODES = {
    "empty_table",
    "irregular_table_rows",
    "missing_cells",
    "table_bbox_unusable",
    "table_extraction_failed",
}


def _display_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(REPO_ROOT))
    except ValueError:
        return str(path)


def _build_request(pdf_path: Path) -> ParseDocumentInput:
    data = pdf_path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    project = Project(
        id="proj_eval_tender_001",
        name="P1-01 本地解析评估（tender_001）",
    )
    document = Document(
        id="tender_001",
        project_id=project.id,
        file_name=pdf_path.name,
        document_role="tender",
        data_origin="public_real",
        external_processing_allowed=False,
        external_processing_note="仅本地解析；未授权外发，公开样本再分发许可待确认。",
        sha256=digest,
        size_bytes=len(data),
        storage_path=_display_path(pdf_path),
    )
    policy = DataPolicy(
        data_origin=document.data_origin,
        external_processing_allowed=document.external_processing_allowed,
        external_processing_note=document.external_processing_note,
    )
    return ParseDocumentInput(
        project=project,
        document=document,
        local_path=pdf_path,
        data_policy=policy,
    )


def _find_block_span(page: ParsedPage, normalized_source: str) -> list[str] | None:
    blocks = page.blocks
    best: tuple[int, int] | None = None
    for start in range(len(blocks)):
        parts: list[str] = []
        for end in range(start, len(blocks)):
            parts.append(blocks[end].text)
            if normalized_source in normalize_whitespace("".join(parts)):
                if best is None or (end - start) < (best[1] - best[0]):
                    best = (start, end)
                break
    if best is None:
        return None
    return [blocks[index].block_id for index in range(best[0], best[1] + 1)]


def _trace_requirements(
    parsed: ParsedDocument,
    ground_truth: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    pages_by_number = {page.page_number: page for page in parsed.pages}
    results: list[dict[str, Any]] = []
    for requirement in ground_truth["requirements"]:
        requirement_id = requirement["requirement_id"]
        page_number = requirement["page_number"]
        source_text = requirement["source_text"]
        normalized_source = normalize_whitespace(source_text)
        page = pages_by_number.get(page_number)
        page_exists = page is not None
        page_text_match = bool(
            page is not None
            and normalized_source
            and normalized_source in normalize_whitespace(page.text)
        )
        block_ids = _find_block_span(page, normalized_source) if page is not None else None
        block_span_match = block_ids is not None
        contract_verified = False
        contract_error: str | None = None
        if page is not None and block_ids:
            evidence = EvidenceRef(
                document_id=parsed.document_id,
                page_number=page_number,
                block_ids=block_ids,
                source_text=source_text,
                bbox=None,
            )
            try:
                verify_evidence_ref(evidence, [parsed])
                contract_verified = True
            except EvidenceValidationError as exc:
                contract_error = str(exc)
        else:
            contract_error = "no contiguous block span matched" if page_exists else "page missing"
        results.append(
            {
                "requirement_id": requirement_id,
                "page_number": page_number,
                "page_exists": page_exists,
                "page_text_match": page_text_match,
                "block_span_match": block_span_match,
                "block_ids": block_ids or [],
                "contract_verified": contract_verified,
                "error": contract_error,
            }
        )
    summary = {
        "total": len(results),
        "page_text_matched": sum(1 for item in results if item["page_text_match"]),
        "block_span_matched": sum(1 for item in results if item["block_span_match"]),
        "contract_verified": sum(1 for item in results if item["contract_verified"]),
        "unverified_requirement_ids": [
            item["requirement_id"] for item in results if not item["contract_verified"]
        ],
    }
    return results, summary


def _warning_summary(parsed: ParsedDocument) -> dict[str, Any]:
    by_code: dict[str, int] = {}
    by_severity: dict[str, int] = {}
    pages_by_code: dict[str, list[int]] = {}
    for page in parsed.pages:
        for warning in page.warnings:
            by_code[warning.code] = by_code.get(warning.code, 0) + 1
            by_severity[warning.severity] = by_severity.get(warning.severity, 0) + 1
            pages_by_code.setdefault(warning.code, [])
            if page.page_number not in pages_by_code[warning.code]:
                pages_by_code[warning.code].append(page.page_number)
    table_warning_pages = sorted(
        {
            page.page_number
            for page in parsed.pages
            if any(warning.code in _TABLE_WARNING_CODES for warning in page.warnings)
        }
    )
    table_warning_count = sum(by_code.get(code, 0) for code in _TABLE_WARNING_CODES)
    table_warnings_per_page = {
        page.page_number: sum(
            1 for warning in page.warnings if warning.code in _TABLE_WARNING_CODES
        )
        for page in parsed.pages
        if any(warning.code in _TABLE_WARNING_CODES for warning in page.warnings)
    }
    return {
        "document_warning_codes": [warning.code for warning in parsed.warnings],
        "page_warning_counts_by_code": dict(sorted(by_code.items())),
        "page_warning_counts_by_severity": dict(sorted(by_severity.items())),
        "page_numbers_by_code": {
            code: sorted(pages) for code, pages in sorted(pages_by_code.items())
        },
        "table_warning_pages_count": len(table_warning_pages),
        "table_warning_total_count": table_warning_count,
        "table_warning_pages": table_warning_pages,
        "table_warnings_per_page": table_warnings_per_page,
        "table_warning_interpretation": (
            "表格 warning 表示结构不确定性/需复核，不是一页一个解析错误；"
            "全部保留在页面/块/文档元数据中，不隐藏也不自动解释为失败。"
        ),
    }


def _parser_summary(parsed: ParsedDocument) -> dict[str, Any]:
    blocks = [block for page in parsed.pages for block in page.blocks]
    block_types: dict[str, int] = {}
    for block in blocks:
        block_types[block.block_type] = block_types.get(block.block_type, 0) + 1
    pages_with_tables = [
        page.page_number
        for page in parsed.pages
        if any(block.block_type == "table" for block in page.blocks)
    ]
    valid_bboxes = sum(
        1
        for block in blocks
        if block.bbox is not None
        and block.bbox.origin == "top_left"
        and block.bbox.unit == "normalized_1000"
    )
    return {
        "provider": parsed.parser.provider,
        "version": parsed.parser.version,
        "mode": parsed.parser.mode,
        "external_processing_used": parsed.parser.external_processing_used,
        "raw_output_path": parsed.parser.raw_output_path,
        "duration_ms": parsed.parser.duration_ms,
        "page_count": parsed.page_count,
        "block_count": len(blocks),
        "block_types": dict(sorted(block_types.items())),
        "blocks_with_valid_bbox": valid_bboxes,
        "table_count": sum(
            1 for block in blocks if block.block_type == "table" and block.table is not None
        ),
        "pages_with_tables": pages_with_tables,
        "needs_ocr_pages": [page.page_number for page in parsed.pages if page.needs_ocr],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path, default=DEFAULT_PDF)
    parser.add_argument("--ground-truth", type=Path, default=DEFAULT_GT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--raw-output", type=Path, default=DEFAULT_RAW_OUTPUT)
    args = parser.parse_args()

    if not args.pdf.is_file():
        raise SystemExit(f"PDF not found: {args.pdf}")
    if not args.ground_truth.is_file():
        raise SystemExit(f"Ground truth not found: {args.ground_truth}")

    request = _build_request(args.pdf)
    service = DocumentParsingService()
    parsed = service.parse(request)

    second_parsed = service.parse(request)
    first_ids = [block.block_id for page in parsed.pages for block in page.blocks]
    second_ids = [block.block_id for page in second_parsed.pages for block in page.blocks]

    ground_truth = json.loads(args.ground_truth.read_text(encoding="utf-8"))
    trace_results, trace_summary = _trace_requirements(parsed, ground_truth)

    results = {
        "schema_version": "p1-01-evaluation-v1",
        "generated_at": datetime.now(UTC).replace(microsecond=0).isoformat(),
        "pdf": {
            "path": _display_path(args.pdf),
            "sha256": request.document.sha256,
            "size_bytes": request.document.size_bytes,
            "external_processing_allowed": request.document.external_processing_allowed,
        },
        "ground_truth": {
            "path": _display_path(args.ground_truth),
            "requirement_count": len(ground_truth["requirements"]),
        },
        "parser": _parser_summary(parsed),
        "warnings": _warning_summary(parsed),
        "ground_truth_trace": {
            "summary": trace_summary,
            "requirements": trace_results,
        },
        "stability": {
            "stable_block_ids": first_ids == second_ids,
            "block_id_count": len(first_ids),
        },
    }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(results, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    args.raw_output.parent.mkdir(parents=True, exist_ok=True)
    args.raw_output.write_text(
        parsed.model_dump_json(indent=2) + "\n",
        encoding="utf-8",
    )

    print(json.dumps(results["ground_truth_trace"]["summary"], ensure_ascii=False))
    print(
        json.dumps(
            {
                "warnings": results["warnings"]["page_warning_counts_by_code"],
                "table_warning_pages_count": results["warnings"]["table_warning_pages_count"],
                "stable_block_ids": results["stability"]["stable_block_ids"],
                "raw_output": str(args.raw_output),
                "result_output": str(args.output),
            },
            ensure_ascii=False,
        )
    )
    return 0 if trace_summary["unverified_requirement_ids"] == [] else 1


if __name__ == "__main__":
    raise SystemExit(main())
