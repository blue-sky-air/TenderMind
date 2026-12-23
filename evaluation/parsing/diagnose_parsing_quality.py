#!/usr/bin/env python3
"""Offline parsing-quality diagnosis (P1 task B).

This script does not change the production parser or shared schemas. It reads
existing parsing evaluation summaries / raw parsed snapshots, parses the two
committed synthetic PDF fixtures with the local pdfplumber channel, and emits:

- evaluation/parsing/parsing_quality_diagnostics.json (machine-readable)
- evaluation/parsing/DIAGNOSTICS_REPORT.md (sliced human-readable report)

Run from the repository root:
    PYTHONPATH=backend backend/.venv/bin/python \
        evaluation/parsing/diagnose_parsing_quality.py

Raw parsed outputs under data/tmp/ are ignored by git. If they are missing, the
script degrades to the committed summary results where possible and records the
missing inputs in the output; the local fixture slices still run.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
import sys
import unicodedata
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = REPO_ROOT / "backend"
SCRIPT_DIR = Path(__file__).resolve().parent
for _path in (BACKEND_ROOT, SCRIPT_DIR):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import pdfplumber
from app.ports import ParseDocumentInput
from app.schemas.document import DataPolicy, Document
from app.schemas.parsing import ParsedDocument
from app.schemas.project import Project
from app.services.parsing.local_pdfplumber import PdfplumberParser
from evaluate_local_tender_001 import (
    _build_request as _build_tender_request,
)
from evaluate_local_tender_001 import (
    _trace_requirements,
)

EVAL_DIR = SCRIPT_DIR
DEFAULT_LOCAL_RESULTS = EVAL_DIR / "local_tender_001_results.json"
DEFAULT_MINERU_RESULTS = EVAL_DIR / "real_tender_001_results.json"
DEFAULT_LOCAL_PARSED = REPO_ROOT / "data" / "tmp" / "evaluation" / "tender_001.parsed.json"
DEFAULT_MINERU_PARSED = (
    REPO_ROOT / "data" / "tmp" / "evaluation" / "tender_001.mineru.parsed.json"
)
DEFAULT_GT = REPO_ROOT / "data" / "seed" / "annotations" / "tender_001" / "requirements.json"
DEFAULT_TENDER_PDF = (
    REPO_ROOT / "data" / "seed" / "tenders" / "raw" / "henan_ai_support_platform_tender_2025.pdf"
)
DEFAULT_CLEAN_PDF = (
    REPO_ROOT / "experiments" / "document_parsing" / "fixtures" / "synthetic_tender_clean.pdf"
)
DEFAULT_ANOMALY_PDF = (
    REPO_ROOT
    / "experiments"
    / "document_parsing"
    / "fixtures"
    / "synthetic_scanned_and_empty.pdf"
)
DEFAULT_OUTPUT_JSON = EVAL_DIR / "parsing_quality_diagnostics.json"
DEFAULT_OUTPUT_MD = EVAL_DIR / "DIAGNOSTICS_REPORT.md"

SCHEMA_VERSION = "p1-parsing-quality-diagnostics-v1"
LOW_TEXT_CHAR_THRESHOLD = 80
HIGH_EMPTY_TABLE_CELL_RATIO = 0.5
MIN_EMPTY_TABLE_CELLS_FOR_HEURISTIC = 10
HIGH_IMAGE_COVERAGE_RATIO = 0.5
CHANNEL_TEXT_DELTA_RELATIVE_THRESHOLD = 0.25
MIN_TEXT_CHARS_FOR_CHANNEL_DELTA = 80

TABLE_WARNING_CODES = {
    "empty_table",
    "irregular_table_rows",
    "missing_cells",
    "table_bbox_unusable",
    "table_extraction_failed",
}
TABLE_WARNING_CODES_SORTED = sorted(TABLE_WARNING_CODES)

_WHITESPACE_RE = re.compile(r"\s+")
_PUNCT_TRANSLATION = str.maketrans(
    {
        "（": "(",
        "）": ")",
        "，": ",",
        "。": ".",
        "；": ";",
        "：": ":",
        "！": "!",
        "？": "?",
        "【": "[",
        "】": "]",
        "“": '"',
        "”": '"',
        "‘": "'",
        "’": "'",
        "、": ",",
    }
)
_CONFUSABLE_TRANSLATION = str.maketrans(
    {"o": "0", "i": "1", "l": "1", "s": "5", "b": "8", "z": "2", "g": "6"}
)

EVIDENCE_LEGEND = {
    "gt_verified": (
        "已由现有 Ground Truth 原文引文回查验证：使用 requirements.json 的 source_text，"
        "检查物理页文本、连续 block 区间和 verify_evidence_ref 契约。只覆盖被标注的引文，"
        "不代表整页解析正确率或 OCR 准确率。"
    ),
    "parser_reported": (
        "解析器按共享契约直接输出或判定的特征/warning，例如 needs_ocr、page_no_text_layer、"
        "page_blank、表格 warning。可重复但不等同于人工确认的内容错误。"
    ),
    "heuristic": (
        "仅供排查的阈值或跨通道差异信号，未经 GT 验证；阈值变化会改变结果，不能单独作为缺陷结论。"
    ),
    "synthetic_fixture_expectation": (
        "由合成夹具生成脚本和文件名声明的构造预期（不是真实业务 GT，未执行 OCR）。"
    ),
}

THRESHOLDS = {
    "low_text_char_threshold": LOW_TEXT_CHAR_THRESHOLD,
    "high_empty_table_cell_ratio": HIGH_EMPTY_TABLE_CELL_RATIO,
    "min_empty_table_cells_for_heuristic": MIN_EMPTY_TABLE_CELLS_FOR_HEURISTIC,
    "high_image_coverage_ratio": HIGH_IMAGE_COVERAGE_RATIO,
    "channel_text_delta_relative_threshold": CHANNEL_TEXT_DELTA_RELATIVE_THRESHOLD,
    "min_text_chars_for_channel_delta": MIN_TEXT_CHARS_FOR_CHANNEL_DELTA,
    "threshold_note": (
        "字符数按 page.text.strip() 计算；低文本量、图像覆盖率和跨通道差异都是启发式阈值，"
        "不是已验证的缺陷判定线。"
    ),
}


def _display_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(REPO_ROOT))
    except ValueError:
        return str(path)


def _file_info(path: Path, *, include_sha256: bool = True) -> dict[str, Any]:
    exists = path.is_file()
    info: dict[str, Any] = {"path": _display_path(path), "exists": exists}
    if exists:
        if include_sha256:
            info["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        info["size_bytes"] = path.stat().st_size
    return info


def _load_json(path: Path) -> Any | None:
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _normalized_whitespace(text: str) -> str:
    return _WHITESPACE_RE.sub("", text)


def _normalized_width_and_punctuation(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text).translate(_PUNCT_TRANSLATION)
    return _normalized_whitespace(normalized)


def _normalized_confusables(text: str) -> str:
    normalized = _normalized_width_and_punctuation(text).lower()
    return normalized.translate(_CONFUSABLE_TRANSLATION)


def _text_features(text: str) -> dict[str, Any]:
    stripped = text.strip()
    replacement_count = stripped.count("\ufffd")
    control_count = sum(
        1
        for char in stripped
        if (ord(char) < 32 and char not in "\n\r\t") or 0x7F <= ord(char) <= 0x9F
    )
    return {
        "text_chars": len(stripped),
        "non_whitespace_chars": len(_normalized_whitespace(stripped)),
        "line_count": sum(1 for line in stripped.splitlines() if line.strip()),
        "replacement_char_count": replacement_count,
        "control_char_count": control_count,
    }


def _pdf_page_features(pdf_path: Path) -> dict[str, Any]:
    if not pdf_path.is_file():
        return {"available": False, "paths_checked": [_display_path(pdf_path)]}
    try:
        pages: dict[str, Any] = {}
        with pdfplumber.open(str(pdf_path)) as pdf:
            for index, page in enumerate(pdf.pages, start=1):
                width = float(page.width or 0)
                height = float(page.height or 0)
                area = width * height
                images = list(getattr(page, "images", []) or [])
                covered = 0.0
                for image in images:
                    try:
                        x0 = min(max(float(image.get("x0", 0)), 0.0), width)
                        x1 = min(max(float(image.get("x1", 0)), 0.0), width)
                        top = min(max(float(image.get("top", 0)), 0.0), height)
                        bottom = min(max(float(image.get("bottom", 0)), 0.0), height)
                    except (TypeError, ValueError):
                        continue
                    covered += max(0.0, x1 - x0) * max(0.0, bottom - top)
                pages[str(index)] = {
                    "image_count": len(images),
                    "image_coverage_ratio": (
                        round(min(1.0, covered / area), 4) if area > 0 else None
                    ),
                    "page_width": round(width, 2),
                    "page_height": round(height, 2),
                }
        return {"available": True, "pages": pages}
    except Exception as exc:  # pragma: no cover - diagnostic fallback for unreadable PDF
        return {
            "available": False,
            "error": f"{type(exc).__name__}: {exc}",
            "paths_checked": [_display_path(pdf_path)],
        }


def _parse_synthetic_fixture(pdf_path: Path, document_id: str) -> dict[str, Any]:
    data = pdf_path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    project = Project(id=f"proj_eval_{document_id}", name=f"解析诊断合成夹具（{document_id}）")
    document = Document(
        id=document_id,
        project_id=project.id,
        file_name=pdf_path.name,
        document_role="tender",
        data_origin="synthetic",
        external_processing_allowed=False,
        external_processing_note=(
            "合成夹具仅用于本地解析诊断；未授权、未调用任何远程服务或 OCR。"
        ),
        sha256=digest,
        size_bytes=len(data),
        storage_path=_display_path(pdf_path),
    )
    request = ParseDocumentInput(
        project=project,
        document=document,
        local_path=pdf_path,
        data_policy=DataPolicy(
            data_origin="synthetic",
            external_processing_allowed=False,
            external_processing_note=document.external_processing_note,
        ),
    )
    parsed = PdfplumberParser().parse(request)
    return parsed.model_dump()


def _block_types(blocks: list[dict[str, Any]]) -> dict[str, int]:
    counts = Counter(str(block.get("block_type", "unknown")) for block in blocks)
    return dict(sorted(counts.items()))


def _extract_warning_list(page: dict[str, Any]) -> list[dict[str, Any]]:
    warnings: list[dict[str, Any]] = []
    for warning in page.get("warnings", []) or []:
        warnings.append(
            {
                "code": str(warning.get("code", "unknown")),
                "severity": str(warning.get("severity", "warning")),
                "block_ids": list(warning.get("block_ids", []) or []),
            }
        )
    return warnings


def _table_stats(blocks: list[dict[str, Any]]) -> dict[str, Any]:
    table_blocks = [block for block in blocks if block.get("block_type") == "table"]
    rows_total = 0
    cells_total = 0
    empty_cells = 0
    row_shape_mismatch_blocks = 0
    for block in table_blocks:
        table = block.get("table") or {}
        rows = table.get("rows", []) or []
        rows_total += len(rows)
        if rows:
            row_lengths = [len(row) for row in rows]
            if any(length != max(row_lengths) for length in row_lengths):
                row_shape_mismatch_blocks += 1
        for row in rows:
            cells_total += len(row)
            empty_cells += sum(1 for cell in row if str(cell) == "")
    return {
        "table_block_count": len(table_blocks),
        "table_row_count": rows_total,
        "table_cell_count": cells_total,
        "table_empty_cell_count": empty_cells,
        "table_row_shape_mismatch_blocks": row_shape_mismatch_blocks,
    }


def _page_features(
    page: dict[str, Any],
    *,
    pdf_page: dict[str, Any] | None,
    pdf_available: bool,
) -> dict[str, Any]:
    page_number = int(page["page_number"])
    text = str(page.get("text", "") or "")
    text_features = _text_features(text)
    blocks = list(page.get("blocks", []) or [])
    warnings = _extract_warning_list(page)
    warning_codes = [warning["code"] for warning in warnings]
    table_warning_codes = [code for code in warning_codes if code in TABLE_WARNING_CODES]
    table_stats = _table_stats(blocks)
    needs_ocr = bool(page.get("needs_ocr", False))

    pdf_info = {
        "available": bool(pdf_available and pdf_page is not None),
        "image_count": None,
        "image_coverage_ratio": None,
        "page_width": None,
        "page_height": None,
    }
    if pdf_page is not None:
        pdf_info.update(pdf_page)

    signals: list[dict[str, Any]] = []
    image_count = pdf_info.get("image_count")
    image_coverage = pdf_info.get("image_coverage_ratio")

    if "page_no_text_layer" in warning_codes or (needs_ocr and image_count and image_count > 0):
        signals.append(
            {
                "code": "suspected_scanned_page",
                "evidence_tier": (
                    "parser_reported"
                    if "page_no_text_layer" in warning_codes
                    else "heuristic"
                ),
                "detail": {
                    "needs_ocr": needs_ocr,
                    "page_no_text_layer_warning": "page_no_text_layer" in warning_codes,
                    "image_count": image_count,
                    "image_coverage_ratio": image_coverage,
                },
            }
        )

    if "page_blank" in warning_codes:
        signals.append(
            {
                "code": "blank_page",
                "evidence_tier": "parser_reported",
                "detail": {
                    "needs_ocr": needs_ocr,
                    "image_count": image_count,
                    "text_chars": text_features["text_chars"],
                },
            }
        )
    elif text_features["text_chars"] == 0 and not blocks:
        if pdf_available and image_count == 0:
            signals.append(
                {
                    "code": "blank_page",
                    "evidence_tier": "heuristic",
                    "detail": {"text_chars": 0, "block_count": 0, "image_count": 0},
                }
            )
        elif not pdf_available:
            signals.append(
                {
                    "code": "empty_text_page_image_status_unknown",
                    "evidence_tier": "heuristic",
                    "detail": {"text_chars": 0, "block_count": 0, "pdf_features_available": False},
                }
            )

    if table_warning_codes:
        signals.append(
            {
                "code": "table_structure_warning",
                "evidence_tier": "parser_reported",
                "detail": {
                    "codes": sorted(Counter(table_warning_codes).items()),
                    "warning_count": len(table_warning_codes),
                },
            }
        )

    if 0 < text_features["text_chars"] < LOW_TEXT_CHAR_THRESHOLD:
        signals.append(
            {
                "code": "low_text_page",
                "evidence_tier": "heuristic",
                "detail": {
                    "text_chars": text_features["text_chars"],
                    "threshold": LOW_TEXT_CHAR_THRESHOLD,
                },
            }
        )

    if pdf_available and image_count and image_count > 0 and text_features["text_chars"] > 0:
        signals.append(
            {
                "code": "mixed_text_and_image",
                "evidence_tier": "heuristic",
                "detail": {
                    "image_count": image_count,
                    "image_coverage_ratio": image_coverage,
                    "text_chars": text_features["text_chars"],
                },
            }
        )

    if (
        pdf_available
        and image_coverage is not None
        and image_coverage >= HIGH_IMAGE_COVERAGE_RATIO
    ):
        signals.append(
            {
                "code": "high_image_coverage",
                "evidence_tier": "heuristic",
                "detail": {
                    "image_coverage_ratio": image_coverage,
                    "threshold": HIGH_IMAGE_COVERAGE_RATIO,
                },
            }
        )

    if (
        table_stats["table_cell_count"] >= MIN_EMPTY_TABLE_CELLS_FOR_HEURISTIC
        and table_stats["table_empty_cell_count"] / table_stats["table_cell_count"]
        >= HIGH_EMPTY_TABLE_CELL_RATIO
        and "missing_cells" not in warning_codes
    ):
        signals.append(
            {
                "code": "high_empty_table_cell_ratio",
                "evidence_tier": "heuristic",
                "detail": {
                    "empty_cells": table_stats["table_empty_cell_count"],
                    "table_cells": table_stats["table_cell_count"],
                    "ratio": round(
                        table_stats["table_empty_cell_count"]
                        / table_stats["table_cell_count"],
                        4,
                    ),
                    "missing_cells_warning_present": False,
                },
            }
        )

    if text_features["replacement_char_count"] or text_features["control_char_count"]:
        signals.append(
            {
                "code": "replacement_or_control_chars",
                "evidence_tier": "heuristic",
                "detail": {
                    "replacement_char_count": text_features["replacement_char_count"],
                    "control_char_count": text_features["control_char_count"],
                },
            }
        )

    if any(code not in TABLE_WARNING_CODES for code in warning_codes) and not (
        "page_no_text_layer" in warning_codes or "page_blank" in warning_codes
    ):
        other_codes = [
            code
            for code in warning_codes
            if code not in TABLE_WARNING_CODES
            and code not in {"page_no_text_layer", "page_blank"}
        ]
        if other_codes:
            signals.append(
                {
                    "code": "other_parser_warning",
                    "evidence_tier": "parser_reported",
                    "detail": {"codes": sorted(set(other_codes))},
                }
            )

    return {
        "page_number": page_number,
        "needs_ocr": needs_ocr,
        "printed_page_number": page.get("printed_page_number"),
        **text_features,
        "block_count": len(blocks),
        "block_types": _block_types(blocks),
        **table_stats,
        "warnings": warnings,
        "warning_codes": warning_codes,
        "table_warning_codes": sorted(Counter(table_warning_codes).items()),
        "pdf": pdf_info,
        "signals": signals,
        "gt_requirement_ids": [],
        "gt_contract_verified_count": 0,
        "gt_failed_requirement_ids": [],
    }


def _classify_gt_mismatch(source_text: str, page: dict[str, Any] | None) -> dict[str, Any]:
    if page is None:
        return {
            "evidence_tier": "heuristic",
            "likely_cause": "page_missing",
            "width_and_punctuation_normalized_match": None,
            "confusable_normalized_match": None,
        }
    candidates = {
        "page_text": str(page.get("text", "") or ""),
        "joined_blocks": "".join(
            str(block.get("text", "") or "") for block in page.get("blocks", []) or []
        ),
    }
    exact_source = _normalized_whitespace(source_text)
    width_source = _normalized_width_and_punctuation(source_text)
    confusable_source = _normalized_confusables(source_text)
    width_match = any(
        width_source and width_source in _normalized_width_and_punctuation(candidate)
        for candidate in candidates.values()
    )
    confusable_match = any(
        confusable_source and confusable_source in _normalized_confusables(candidate)
        for candidate in candidates.values()
    )
    if width_match:
        likely_cause = "punctuation_width_or_whitespace_change"
    elif confusable_match:
        likely_cause = "confusable_character"
    else:
        likely_cause = "other_or_unknown_character_difference"
    return {
        "evidence_tier": "heuristic",
        "likely_cause": likely_cause,
        "exact_whitespace_normalized_match": any(
            exact_source and exact_source in _normalized_whitespace(candidate)
            for candidate in candidates.values()
        ),
        "width_and_punctuation_normalized_match": width_match,
        "confusable_normalized_match": confusable_match,
        "note": "原因分类来自只读字符串归一对比，仅用于排查，不修改或替换原文证据。",
    }


def _build_gt_verification(
    *,
    gt_data: dict[str, Any] | None,
    results: dict[str, Any] | None,
    raw_doc: dict[str, Any] | None,
    table_warning_pages: list[int],
    document_page_count: int | None,
) -> dict[str, Any] | None:
    if gt_data is None or results is None or "ground_truth_trace" not in results:
        return None
    requirements_meta = {
        item["requirement_id"]: item for item in gt_data.get("requirements", [])
    }
    reported_trace = results["ground_truth_trace"]
    reported_by_id = {
        item["requirement_id"]: item for item in reported_trace.get("requirements", [])
    }

    recomputed_summary: dict[str, Any] | None = None
    recomputed_matches_committed: bool | None = None
    recomputed_differences: list[dict[str, Any]] = []
    raw_pages: dict[int, dict[str, Any]] = {}
    if raw_doc is not None:
        raw_pages = {int(page["page_number"]): page for page in raw_doc.get("pages", [])}
        try:
            parsed_model = ParsedDocument.model_validate(raw_doc)
            recomputed_results, recomputed_summary = _trace_requirements(parsed_model, gt_data)
            recomputed_by_id = {
                item["requirement_id"]: item for item in recomputed_results
            }
            recomputed_matches_committed = set(recomputed_by_id) == set(reported_by_id)
            for requirement_id, reported in reported_by_id.items():
                recomputed = recomputed_by_id.get(requirement_id)
                if recomputed is None:
                    recomputed_matches_committed = False
                    recomputed_differences.append(
                        {"requirement_id": requirement_id, "difference": "missing_in_recomputed"}
                    )
                    continue
                for field in (
                    "page_number",
                    "page_exists",
                    "page_text_match",
                    "block_span_match",
                    "block_ids",
                    "contract_verified",
                    "error",
                ):
                    if reported.get(field) != recomputed.get(field):
                        recomputed_matches_committed = False
                        recomputed_differences.append(
                            {
                                "requirement_id": requirement_id,
                                "field": field,
                                "committed": reported.get(field),
                                "recomputed": recomputed.get(field),
                            }
                        )
        except Exception as exc:  # pragma: no cover - defensive
            recomputed_matches_committed = None
            recomputed_differences.append(
                {"requirement_id": "*", "difference": f"{type(exc).__name__}: {exc}"}
            )

    enriched_requirements: list[dict[str, Any]] = []
    for item in reported_trace.get("requirements", []):
        requirement_id = item["requirement_id"]
        meta = requirements_meta.get(requirement_id, {})
        mismatch = None
        if not item.get("contract_verified", False) and raw_doc is not None:
            page_number = int(item["page_number"])
            mismatch = _classify_gt_mismatch(
                str(meta.get("source_text", "")),
                raw_pages.get(page_number),
            )
        enriched_requirements.append(
            {
                "requirement_id": requirement_id,
                "page_number": item["page_number"],
                "category": meta.get("category"),
                "mandatory": meta.get("mandatory"),
                "page_exists": item.get("page_exists"),
                "page_text_match": item.get("page_text_match"),
                "block_span_match": item.get("block_span_match"),
                "contract_verified": item.get("contract_verified"),
                "block_ids": item.get("block_ids", []),
                "error": item.get("error"),
                "evidence_tier": "gt_verified",
                "mismatch_classification": mismatch,
            }
        )

    unique_gt_pages = sorted(
        {int(item["page_number"]) for item in enriched_requirements}
    )
    by_category: dict[str, dict[str, int]] = {}
    for item in enriched_requirements:
        category = str(item.get("category") or "unknown")
        bucket = by_category.setdefault(
            category, {"total": 0, "contract_verified": 0, "failed": 0}
        )
        bucket["total"] += 1
        if item["contract_verified"]:
            bucket["contract_verified"] += 1
        else:
            bucket["failed"] += 1
    page_breakdown: list[dict[str, Any]] = []
    for page_number in unique_gt_pages:
        items = [
            item
            for item in enriched_requirements
            if int(item["page_number"]) == page_number
        ]
        failed_ids = [
            item["requirement_id"] for item in items if not item["contract_verified"]
        ]
        page_breakdown.append(
            {
                "page_number": page_number,
                "requirement_ids": [item["requirement_id"] for item in items],
                "requirement_count": len(items),
                "contract_verified_count": sum(
                    1 for item in items if item["contract_verified"]
                ),
                "failed_requirement_ids": failed_ids,
                "table_warning_on_page": page_number in table_warning_pages,
            }
        )
    warning_overlap_pages = sorted(set(unique_gt_pages) & set(table_warning_pages))
    overlap_requirements = [
        item
        for item in enriched_requirements
        if int(item["page_number"]) in warning_overlap_pages
    ]
    summary = reported_trace.get("summary", {})
    return {
        "dataset": gt_data.get("document_id", "tender_001"),
        "annotation_file_note": (
            "单标注者整理的 25 条 source_text 引文；未经过双人独立复核。"
            "验证的是引文在页面文本和连续 block 中的可回查性，不是整页文本/表格/OCR 准确率。"
        ),
        "summary": {
            "total_requirements": summary.get("total", len(enriched_requirements)),
            "unique_gt_pages": len(unique_gt_pages),
            "gt_pages": unique_gt_pages,
            "document_page_count": document_page_count,
            "page_text_matched": summary.get("page_text_matched"),
            "block_span_matched": summary.get("block_span_matched"),
            "contract_verified": summary.get("contract_verified"),
            "failed_requirement_ids": [
                item["requirement_id"]
                for item in enriched_requirements
                if not item["contract_verified"]
            ],
            "table_warning_overlap_pages": warning_overlap_pages,
            "table_warning_overlap_requirement_count": len(overlap_requirements),
            "table_warning_overlap_contract_verified_count": sum(
                1 for item in overlap_requirements if item["contract_verified"]
            ),
        },
        "by_category": dict(sorted(by_category.items())),
        "page_breakdown": page_breakdown,
        "recomputed_from_raw_matches_committed": recomputed_matches_committed,
        "recomputed_summary": recomputed_summary,
        "recomputed_differences": recomputed_differences,
        "requirements": enriched_requirements,
    }


def _summary_consistency(
    *,
    results: dict[str, Any] | None,
    raw_doc: dict[str, Any] | None,
    pages: list[dict[str, Any]],
) -> dict[str, Any] | None:
    if results is None or raw_doc is None or not pages:
        return None
    parser_summary = results.get("parser", {})
    warnings_summary = results.get("warnings", {})
    block_type_counter: Counter[str] = Counter()
    for page in pages:
        for block_type, count in page["block_types"].items():
            block_type_counter[block_type] += count
    recomputed_block_types = dict(sorted(block_type_counter.items()))
    recomputed_table_count = sum(page["table_block_count"] for page in pages)
    recomputed_pages_with_tables = [
        page["page_number"] for page in pages if page["table_block_count"] > 0
    ]
    recomputed_needs_ocr_pages = [
        page["page_number"] for page in pages if page["needs_ocr"]
    ]
    warning_counts_by_code: Counter[str] = Counter()
    warning_pages_by_code: dict[str, set[int]] = {}
    for page in pages:
        for warning in page["warnings"]:
            warning_counts_by_code[warning["code"]] += 1
            warning_pages_by_code.setdefault(warning["code"], set()).add(
                page["page_number"]
            )
    table_warning_pages = sorted(
        {
            page["page_number"]
            for page in pages
            if page["table_warning_codes"]
        }
    )
    table_warning_total = sum(
        count for _, count in (
            (code, warning_counts_by_code.get(code, 0))
            for code in TABLE_WARNING_CODES
        )
    )
    checks = {
        "page_count": (
            parser_summary.get("page_count"),
            len(pages),
        ),
        "block_count": (
            parser_summary.get("block_count"),
            sum(page["block_count"] for page in pages),
        ),
        "block_types": (
            parser_summary.get("block_types"),
            recomputed_block_types,
        ),
        "table_count": (
            parser_summary.get("table_count"),
            recomputed_table_count,
        ),
        "pages_with_tables": (
            parser_summary.get("pages_with_tables"),
            recomputed_pages_with_tables,
        ),
        "needs_ocr_pages": (
            parser_summary.get("needs_ocr_pages"),
            recomputed_needs_ocr_pages,
        ),
        "page_warning_counts_by_code": (
            warnings_summary.get("page_warning_counts_by_code"),
            dict(sorted(warning_counts_by_code.items())),
        ),
        "table_warning_pages": (
            warnings_summary.get("table_warning_pages"),
            table_warning_pages,
        ),
        "table_warning_total_count": (
            warnings_summary.get("table_warning_total_count"),
            table_warning_total,
        ),
    }
    mismatches = {
        name: {"committed": committed, "recomputed": recomputed}
        for name, (committed, recomputed) in checks.items()
        if committed != recomputed
    }
    return {
        "matches_committed_summary": not mismatches,
        "checked_fields": sorted(checks),
        "mismatches": mismatches,
        "note": "从 raw parsed JSON 重算并与 committed 汇总结果逐项比对。",
    }


def _synthetic_fixture_checks(
    doc_key: str,
    *,
    pages: list[dict[str, Any]],
    raw_doc: dict[str, Any],
) -> list[dict[str, Any]]:
    pages_by_number = {page["page_number"]: page for page in pages}
    checks: list[dict[str, Any]] = []

    def _add(name: str, expected: Any, actual: Any) -> None:
        checks.append(
            {
                "check": name,
                "expected": expected,
                "actual": actual,
                "passed": expected == actual,
                "evidence_tier": "synthetic_fixture_expectation",
            }
        )

    if doc_key == "synthetic_clean_local":
        _add("page_count", 3, raw_doc.get("page_count"))
        _add(
            "needs_ocr_pages",
            [],
            [page["page_number"] for page in pages if page["needs_ocr"]],
        )
        _add(
            "document_warning_codes",
            [],
            [warning.get("code") for warning in raw_doc.get("warnings", [])],
        )
        page2 = pages_by_number.get(2)
        first_table_shape = None
        if page2 is not None:
            table_block = next(
                (
                    block
                    for block in raw_doc["pages"][1].get("blocks", [])
                    if block.get("block_type") == "table"
                ),
                None,
            )
            if table_block is not None:
                rows = (table_block.get("table") or {}).get("rows", [])
                first_table_shape = {
                    "rows": len(rows),
                    "columns": max((len(row) for row in rows), default=0),
                }
        _add("page2_single_table_blocks", 1, page2["table_block_count"] if page2 else None)
        _add(
            "page2_table_shape",
            {"rows": 4, "columns": 4},
            first_table_shape,
        )
        _add(
            "page2_table_warning_codes",
            [],
            page2["table_warning_codes"] if page2 else None,
        )
    elif doc_key == "synthetic_scanned_empty_local":
        _add("page_count", 3, raw_doc.get("page_count"))
        _add(
            "document_warning_codes",
            ["pages_need_ocr"],
            [warning.get("code") for warning in raw_doc.get("warnings", [])],
        )
        page1 = pages_by_number.get(1)
        page2 = pages_by_number.get(2)
        page3 = pages_by_number.get(3)
        _add("page1_needs_ocr", True, page1["needs_ocr"] if page1 else None)
        _add(
            "page1_warning_codes",
            ["page_no_text_layer"],
            page1["warning_codes"] if page1 else None,
        )
        _add(
            "page1_has_image",
            True,
            bool(page1 and page1["pdf"]["image_count"] and page1["pdf"]["image_count"] > 0),
        )
        _add("page1_text_chars", 0, page1["text_chars"] if page1 else None)
        _add("page2_needs_ocr", True, page2["needs_ocr"] if page2 else None)
        _add(
            "page2_warning_codes",
            ["page_blank"],
            page2["warning_codes"] if page2 else None,
        )
        _add(
            "page2_has_no_image",
            True,
            bool(page2 and page2["pdf"]["available"] and page2["pdf"]["image_count"] == 0),
        )
        _add("page2_text_chars", 0, page2["text_chars"] if page2 else None)
        _add("page3_needs_ocr", False, page3["needs_ocr"] if page3 else None)
        _add(
            "page3_has_text",
            True,
            bool(page3 and page3["text_chars"] > 0),
        )
    return checks


def _build_document(
    *,
    doc_key: str,
    document_id: str,
    label: str,
    slice_name: str,
    channel: str,
    raw_doc: dict[str, Any] | None,
    pdf_page_features: dict[str, Any],
    results: dict[str, Any] | None,
    gt_data: dict[str, Any] | None,
    source_note: str,
) -> dict[str, Any]:
    pages: list[dict[str, Any]] = []
    pdf_available = bool(pdf_page_features.get("available"))
    pdf_pages = pdf_page_features.get("pages", {}) if pdf_available else {}
    if raw_doc is not None and raw_doc.get("pages"):
        for page in raw_doc["pages"]:
            pages.append(
                _page_features(
                    page,
                    pdf_page=pdf_pages.get(str(page["page_number"])),
                    pdf_available=pdf_available,
                )
            )

    parser_summary: dict[str, Any] = {}
    if results is not None and results.get("parser"):
        parser_summary = dict(results["parser"])
    elif raw_doc is not None:
        blocks = [
            block
            for page in raw_doc.get("pages", [])
            for block in page.get("blocks", [])
        ]
        parser_summary = {
            **raw_doc.get("parser", {}),
            "page_count": raw_doc.get("page_count"),
            "block_count": len(blocks),
            "block_types": _block_types(blocks),
            "table_count": sum(
                1
                for block in blocks
                if block.get("block_type") == "table" and block.get("table") is not None
            ),
        }

    if pages:
        page_count = len(pages)
        block_count = sum(page["block_count"] for page in pages)
        block_types_counter: Counter[str] = Counter()
        for page in pages:
            for block_type, count in page["block_types"].items():
                block_types_counter[block_type] += count
        block_types = dict(sorted(block_types_counter.items()))
        table_count = sum(page["table_block_count"] for page in pages)
        pages_with_tables = [
            page["page_number"] for page in pages if page["table_block_count"] > 0
        ]
        needs_ocr_pages = [page["page_number"] for page in pages if page["needs_ocr"]]
        warning_counts: Counter[str] = Counter()
        severity_counts: Counter[str] = Counter()
        warning_pages_by_code: dict[str, set[int]] = {}
        for page in pages:
            for warning in page["warnings"]:
                warning_counts[warning["code"]] += 1
                severity_counts[warning["severity"]] += 1
                warning_pages_by_code.setdefault(warning["code"], set()).add(
                    page["page_number"]
                )
        table_warning_pages = sorted(
            {
                page["page_number"]
                for page in pages
                if page["table_warning_codes"]
            }
        )
        table_warning_total = sum(
            warning_counts.get(code, 0) for code in TABLE_WARNING_CODES
        )
        text_lengths = [page["text_chars"] for page in pages]
        text_stats = {
            "text_chars_total": sum(text_lengths),
            "text_chars_median": statistics.median(text_lengths),
            "text_chars_min": min(text_lengths),
            "text_chars_max": max(text_lengths),
        }
    else:
        page_count = parser_summary.get("page_count")
        block_count = parser_summary.get("block_count")
        block_types = parser_summary.get("block_types", {})
        table_count = parser_summary.get("table_count")
        pages_with_tables = parser_summary.get("pages_with_tables", [])
        needs_ocr_pages = parser_summary.get("needs_ocr_pages", [])
        committed_warnings = (results or {}).get("warnings", {})
        warning_counts = Counter(committed_warnings.get("page_warning_counts_by_code", {}))
        severity_counts = Counter(
            committed_warnings.get("page_warning_counts_by_severity", {})
        )
        warning_pages_by_code = {
            code: set(pages)
            for code, pages in committed_warnings.get("page_numbers_by_code", {}).items()
        }
        table_warning_pages = committed_warnings.get("table_warning_pages", [])
        table_warning_total = committed_warnings.get("table_warning_total_count", 0)
        text_stats = {
            "text_chars_total": None,
            "text_chars_median": None,
            "text_chars_min": None,
            "text_chars_max": None,
        }

    gt_verification = _build_gt_verification(
        gt_data=gt_data,
        results=results,
        raw_doc=raw_doc,
        table_warning_pages=sorted(int(page) for page in table_warning_pages),
        document_page_count=page_count,
    )
    if gt_verification is not None and pages:
        by_page: dict[int, list[dict[str, Any]]] = {}
        for item in gt_verification["requirements"]:
            by_page.setdefault(int(item["page_number"]), []).append(item)
        for page in pages:
            items = by_page.get(page["page_number"], [])
            page["gt_requirement_ids"] = [item["requirement_id"] for item in items]
            page["gt_contract_verified_count"] = sum(
                1 for item in items if item["contract_verified"]
            )
            failed_ids = [
                item["requirement_id"] for item in items if not item["contract_verified"]
            ]
            page["gt_failed_requirement_ids"] = failed_ids
            if failed_ids:
                page["signals"].append(
                    {
                        "code": "gt_quote_verification_failed",
                        "evidence_tier": "gt_verified",
                        "detail": {"requirement_ids": failed_ids},
                    }
                )

    signals_by_code: dict[str, list[int]] = {}
    for page in pages:
        for signal in page["signals"]:
            signals_by_code.setdefault(signal["code"], [])
            if page["page_number"] not in signals_by_code[signal["code"]]:
                signals_by_code[signal["code"]].append(page["page_number"])

    consistency = _summary_consistency(
        results=results,
        raw_doc=raw_doc,
        pages=pages,
    )

    synthetic_checks = (
        _synthetic_fixture_checks(doc_key, pages=pages, raw_doc=raw_doc)
        if raw_doc is not None
        and doc_key in {"synthetic_clean_local", "synthetic_scanned_empty_local"}
        else None
    )

    return {
        "document_key": doc_key,
        "document_id": document_id,
        "label": label,
        "slice": slice_name,
        "channel": channel,
        "source_note": source_note,
        "raw_page_level_available": bool(pages),
        "parser": parser_summary,
        "page_count": page_count,
        "block_count": block_count,
        "block_types": block_types,
        "table_count": table_count,
        "pages_with_tables": pages_with_tables,
        "needs_ocr_pages": needs_ocr_pages,
        "warning_counts_by_code": dict(sorted(warning_counts.items())),
        "warning_counts_by_severity": dict(sorted(severity_counts.items())),
        "warning_pages_by_code": {
            code: sorted(pages) for code, pages in sorted(warning_pages_by_code.items())
        },
        "table_warning_pages": table_warning_pages,
        "table_warning_total_count": table_warning_total,
        "text_char_stats": text_stats,
        "signal_pages": {
            code: sorted(pages) for code, pages in sorted(signals_by_code.items())
        },
        "signal_page_counts": {
            code: len(pages) for code, pages in sorted(signals_by_code.items())
        },
        "summary_consistency": consistency,
        "synthetic_fixture_checks": synthetic_checks,
        "gt_verification": gt_verification,
        "pages": pages,
    }


def _build_cross_parser_comparison(
    local_doc: dict[str, Any],
    mineru_doc: dict[str, Any],
) -> dict[str, Any]:
    local_pages = {page["page_number"]: page for page in local_doc["pages"]}
    mineru_pages = {page["page_number"]: page for page in mineru_doc["pages"]}
    comparable = bool(local_pages and mineru_pages)
    page_comparisons: list[dict[str, Any]] = []
    major_difference_pages: list[int] = []
    text_delta_pages: list[int] = []
    warning_difference_pages: list[int] = []
    table_count_difference_pages: list[int] = []
    if comparable:
        for page_number in sorted(set(local_pages) | set(mineru_pages)):
            local_page = local_pages.get(page_number)
            mineru_page = mineru_pages.get(page_number)
            if local_page is None or mineru_page is None:
                page_comparisons.append(
                    {
                        "page_number": page_number,
                        "flags": ["page_missing_in_one_channel"],
                        "evidence_tier": "heuristic",
                    }
                )
                major_difference_pages.append(page_number)
                continue
            local_chars = local_page["text_chars"]
            mineru_chars = mineru_page["text_chars"]
            max_chars = max(local_chars, mineru_chars)
            text_delta = local_chars - mineru_chars
            relative_delta = (
                round(abs(text_delta) / max_chars, 4) if max_chars > 0 else 0.0
            )
            local_table_count = local_page["table_block_count"]
            mineru_table_count = mineru_page["table_block_count"]
            local_warning_codes = sorted(set(local_page["warning_codes"]))
            mineru_warning_codes = sorted(set(mineru_page["warning_codes"]))
            flags: list[str] = []
            if local_table_count != mineru_table_count:
                flags.append("table_block_count_diff")
                table_count_difference_pages.append(page_number)
            if local_warning_codes != mineru_warning_codes:
                flags.append("warning_codes_diff")
                warning_difference_pages.append(page_number)
            if (
                max_chars >= MIN_TEXT_CHARS_FOR_CHANNEL_DELTA
                and relative_delta >= CHANNEL_TEXT_DELTA_RELATIVE_THRESHOLD
            ):
                flags.append("text_chars_relative_delta_over_threshold")
                text_delta_pages.append(page_number)
            if bool(local_page["needs_ocr"]) != bool(mineru_page["needs_ocr"]):
                flags.append("needs_ocr_diff")
            if (local_page["text_chars"] == 0) != (mineru_page["text_chars"] == 0):
                flags.append("empty_vs_nonempty_text_diff")
            if flags:
                if any(
                    flag != "warning_codes_diff"
                    for flag in flags
                ):
                    major_difference_pages.append(page_number)
                page_comparisons.append(
                    {
                        "page_number": page_number,
                        "local_text_chars": local_chars,
                        "mineru_text_chars": mineru_chars,
                        "text_chars_delta_local_minus_mineru": text_delta,
                        "text_chars_relative_delta": relative_delta,
                        "local_table_block_count": local_table_count,
                        "mineru_table_block_count": mineru_table_count,
                        "local_warning_codes": local_warning_codes,
                        "mineru_warning_codes": mineru_warning_codes,
                        "flags": flags,
                        "evidence_tier": "heuristic",
                    }
                )

    gt_difference = None
    local_gt = local_doc.get("gt_verification")
    mineru_gt = mineru_doc.get("gt_verification")
    if local_gt and mineru_gt:
        local_verified = {
            item["requirement_id"]
            for item in local_gt["requirements"]
            if item["contract_verified"]
        }
        mineru_verified = {
            item["requirement_id"]
            for item in mineru_gt["requirements"]
            if item["contract_verified"]
        }
        gt_difference = {
            "evidence_tier": "gt_verified",
            "local_contract_verified": len(local_verified),
            "mineru_contract_verified": len(mineru_verified),
            "only_local_contract_verified_requirement_ids": sorted(
                local_verified - mineru_verified
            ),
            "only_mineru_contract_verified_requirement_ids": sorted(
                mineru_verified - local_verified
            ),
            "note": "差异来自同一批 GT 引文的回查契约结果，不是总体 OCR 准确率对比。",
        }

    return {
        "document_id": "tender_001",
        "evidence_tier": "heuristic",
        "comparable": comparable,
        "summary": {
            "local_page_count": local_doc["page_count"],
            "mineru_page_count": mineru_doc["page_count"],
            "same_table_pages": local_doc["pages_with_tables"]
            == mineru_doc["pages_with_tables"],
            "pages_with_major_or_structural_difference": sorted(major_difference_pages),
            "pages_with_text_delta_over_threshold": sorted(text_delta_pages),
            "pages_with_table_block_count_diff": sorted(table_count_difference_pages),
            "pages_with_warning_code_diff": sorted(warning_difference_pages),
            "pages_with_any_difference": sorted(
                {item["page_number"] for item in page_comparisons}
            ),
            "total_text_chars_local": local_doc["text_char_stats"]["text_chars_total"],
            "total_text_chars_mineru": mineru_doc["text_char_stats"]["text_chars_total"],
            "median_text_chars_local": local_doc["text_char_stats"]["text_chars_median"],
            "median_text_chars_mineru": mineru_doc["text_char_stats"]["text_chars_median"],
            "note": (
                "逐页文本量差异、表格块数量差异和 warning 集合差异均为启发式排查信号；"
                "没有表格单元格/行级 GT，不能据此判定哪一通道正确。"
            ),
        },
        "gt_quote_trace_difference": gt_difference,
        "pages": page_comparisons,
    }


def _build_slices(documents: list[dict[str, Any]], cross_parser: dict[str, Any]) -> dict[str, Any]:
    def _collect(signal_code: str) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        for doc in documents:
            for page in doc["pages"]:
                signals = [
                    signal
                    for signal in page["signals"]
                    if signal["code"] == signal_code
                ]
                if not signals:
                    continue
                entries.append(
                    {
                        "document_key": doc["document_key"],
                        "document_id": doc["document_id"],
                        "channel": doc["channel"],
                        "slice": doc["slice"],
                        "page_number": page["page_number"],
                        "text_chars": page["text_chars"],
                        "needs_ocr": page["needs_ocr"],
                        "pdf": page["pdf"],
                        "warning_codes": page["warning_codes"],
                        "signals": signals,
                    }
                )
        return entries

    table_warning_entries: list[dict[str, Any]] = []
    for doc in documents:
        for page in doc["pages"]:
            if page["table_warning_codes"]:
                table_warning_entries.append(
                    {
                        "document_key": doc["document_key"],
                        "channel": doc["channel"],
                        "page_number": page["page_number"],
                        "table_block_count": page["table_block_count"],
                        "table_warning_codes": page["table_warning_codes"],
                        "table_empty_cell_count": page["table_empty_cell_count"],
                        "table_cell_count": page["table_cell_count"],
                        "text_chars": page["text_chars"],
                        "evidence_tier": "parser_reported",
                    }
                )
    high_empty_entries: list[dict[str, Any]] = []
    for doc in documents:
        for page in doc["pages"]:
            for signal in page["signals"]:
                if signal["code"] == "high_empty_table_cell_ratio":
                    high_empty_entries.append(
                        {
                            "document_key": doc["document_key"],
                            "channel": doc["channel"],
                            "page_number": page["page_number"],
                            "detail": signal["detail"],
                            "evidence_tier": "heuristic",
                        }
                    )

    gt_trace_by_document: list[dict[str, Any]] = []
    for doc in documents:
        if doc["gt_verification"] is None:
            continue
        gt_trace_by_document.append(
            {
                "document_key": doc["document_key"],
                "channel": doc["channel"],
                "summary": doc["gt_verification"]["summary"],
                "failed_requirement_ids": doc["gt_verification"]["summary"][
                    "failed_requirement_ids"
                ],
                "recomputed_from_raw_matches_committed": doc["gt_verification"][
                    "recomputed_from_raw_matches_committed"
                ],
                "evidence_tier": "gt_verified",
            }
        )
    return {
        "blank_pages": _collect("blank_page"),
        "suspected_scanned_pages": _collect("suspected_scanned_page"),
        "mixed_text_and_image_pages": _collect("mixed_text_and_image"),
        "low_text_pages": _collect("low_text_page"),
        "replacement_or_control_char_pages": _collect("replacement_or_control_chars"),
        "table_warnings_by_page": table_warning_entries,
        "high_empty_table_cell_ratio_pages": high_empty_entries,
        "gt_quote_trace_by_document": gt_trace_by_document,
        "cross_parser_tender_001": cross_parser,
    }


def _build_limitations() -> list[str]:
    return [
        "真实公开招标文件只有 tender_001 一份进入解析诊断；不能据此推导总体 OCR 准确率、总体解析准确率或跨类型稳定性。",
        "GT 仅包含 25 条 source_text 引文，覆盖 tender_001 的 11/73 页，且为单标注者整理、未双人复核；验证的是引文连续子串/block 契约，不是整页全量文本、表格单元格或版面 GT。",
        "真实 MinerU 结果是一次远程运行（mineru-pipeline-3.4.4）；23/25 是通过该批 GT 引文回查的条数，不是 OCR 准确率。",
        "两个合成 PDF 仅用于验证解析器对干净文本/简单 4×4 表格/扫描模拟页/空白页的契约行为；合成扫描页没有执行 OCR，也没有 OCR 结果 GT。",
        "表格 warning（missing_cells / irregular_table_rows）是结构不确定性提示，不是已确认的内容错误；当前没有表格行/列/合并单元格 GT，无法量化表格内容准确率。",
        "低文本量、图像覆盖率、高空单元格比例、跨通道文本差异和 GT 失败原因分类均为启发式信号；阈值未经过业务样本校准。",
        "data/tmp/ 下 raw parsed JSON 与真实 MinerU raw 输出被 .gitignore 忽略；提交的诊断快照只包含逐页统计特征、warning 和布尔回查结果，不包含原始全文。",
    ]


def _build_next_samples() -> list[dict[str, Any]]:
    return [
        {
            "priority": "high",
            "category": "低质量真实扫描页",
            "gap": (
                "当前 seed 没有真实纯扫描招标文件；合成扫描页仅含 1 页全页图像、无 OCR 结果，"
                "无法评估倾斜/模糊/低 DPI/噪点/印章遮挡/手写批注下的识别质量。"
            ),
            "samples_to_add": [
                "至少 3-5 份独立真实扫描 PDF（不同扫描仪/APP 导出、200/300 DPI、倾斜与模糊变体）",
                "含关键资格条款、证书编号/日期、金额、评标表格的页面级 OCR GT",
                "同一页的原图/OCR 文本/关键字段 GT 三元组，用于分别统计字符错误、关键字段错误和引用可回查性",
            ],
            "diagnostic_signals": [
                "needs_ocr 路由召回/误报",
                "page_no_text_layer 是否覆盖真实扫描页",
                "关键字段/数字/证书号 OCR 错误分类（O/0、I/1、全半角、空白、标点）",
                "原文引文回查通过率（按文档/页/字段切片）",
            ],
        },
        {
            "priority": "high",
            "category": "混合文本/OCR 页面与混合文档",
            "gap": (
                "当前路由主要依赖“无文本层且有图像”触发扫描页；tender_001 第 27/28 页含图像但仍有文本层"
                "（启发式信号，未 GT 验证），无法判断整份远程处理或页级 OCR 的边界。"
            ),
            "samples_to_add": [
                "同一 PDF 内同时有纯数字文本页、纯扫描页、盖章/图片覆盖仍带文本层的页面（至少 3 份）",
                "页级扫描/文本/混合标签与页码映射 GT",
                "MinerU 或本地 OCR 的页级输出一致性样本（如单页提交 vs 整份提交对照）",
            ],
            "diagnostic_signals": [
                "逐页路由原因与整份远程升级比例",
                "混合页是否误判为纯文本或整份误走 OCR",
                "页数、页码、bbox 映射是否一致",
                "OCR 文本与文本层在关键字段上的差异",
            ],
        },
        {
            "priority": "high",
            "category": "复杂表格与跨页表格",
            "gap": (
                "当前只有合成 4×4 带框线表格和 tender_001 的 parser warning；"
                "缺少合并单元格、无框线表、跨页表、密集评分表、旋转页的行列/单元格 GT。"
            ),
            "samples_to_add": [
                "合并单元格表头、跨页续表、无框线/少框线、密集评分表、旋转 90° 或横向页各若干真实样本",
                "表格 GT：页号、行/列数、每个单元格原文、合并关系、跨页续表边界",
                "对 warning 页与非 warning 页都做抽样人工复核，区分空单元格与结构提取不确定",
            ],
            "diagnostic_signals": [
                "missing_cells / irregular_table_rows 的 precision/recall（相对人工复核）",
                "表格行完整率、空单元格误判率、跨页表边界正确率",
                "表格内关键要求/金额/分值引文回查通过率",
            ],
        },
        {
            "priority": "medium",
            "category": "空白页/章节分隔页/格式模板页",
            "gap": (
                "tender_001 的低文本页包含投标函格式、签章页、章节过渡页等正常版式；"
                "当前阈值会把正常章节页/模板页标为 low_text，需要区分正常低文本与异常空白/抽取失败。"
            ),
            "samples_to_add": [
                "明确标注为正常空白、章节分隔、封面/签章模板、异常空白/文本层损坏的页面样本",
                "含页眉页脚、水印、重复文本、竖排/旋转文本的页面",
            ],
            "diagnostic_signals": [
                "blank_page / low_text_page 误报率",
                "页眉页脚/水印噪声比例",
                "空白页是否需要人工复核的判定一致性",
            ],
        },
        {
            "priority": "medium",
            "category": "乱码/文本层异常 PDF",
            "gap": (
                "当前样本未出现替换字符/控制字符；没有字体编码错误、文字重叠、矢量转曲、"
                "复制乱码或双层文本等低质量文本层样本。"
            ),
            "samples_to_add": [
                "字体缺失/编码错误导致乱码的 PDF、文字重叠或双图层 PDF、只含图片但有不可见 OCR 文本层的 PDF",
                "页面级可读性标签与关键字段 GT",
            ],
            "diagnostic_signals": [
                "replacement/control 字符比例与乱码启发式检出",
                "文本层看似存在但实际不可用的页面识别",
                "关键字段回查失败类型分布",
            ],
        },
        {
            "priority": "medium",
            "category": "GT 覆盖与复核机制",
            "gap": (
                "现有 25 条 GT 只覆盖 11/73 页且只验证引文子串；"
                "没有覆盖空白/扫描/低文本/表格单元格，也未经双人复核。"
            ),
            "samples_to_add": [
                "对更多招标文件/企业材料建立整页文本或区域/block 级 GT，而不是只标引文",
                "表格页、扫描页、混合页和低文本页纳入专门切片 GT",
                "双人独立标注抽样与分歧记录，固定标注版本和样本哈希",
            ],
            "diagnostic_signals": [
                "按文档/页面类型/通道切片的回查率、字段召回率、表格完整率",
                "标注者一致性；只有多样本切片结果才用于评估总体质量",
            ],
        },
    ]


def _markdown_table(headers: list[str], rows: list[list[Any]]) -> str:
    def _cell(value: Any) -> str:
        text = "" if value is None else str(value)
        return text.replace("|", "\\|").replace("\n", " ")

    lines = [
        "| " + " | ".join(_cell(header) for header in headers) + " |",
        "|" + "|".join("---" for _ in headers) + "|",
    ]
    for row in rows:
        lines.append("| " + " | ".join(_cell(value) for value in row) + " |")
    return "\n".join(lines)


def _compact_page_signal_codes(page: dict[str, Any]) -> str:
    signals = [signal["code"] for signal in page["signals"]]
    return ", ".join(signals) if signals else "—"


def _warning_codes_display(page: dict[str, Any]) -> str:
    if not page["warning_codes"]:
        return "—"
    counts = Counter(page["warning_codes"])
    return ", ".join(f"{code}×{counts[code]}" for code in sorted(counts))


def _document_summary_row(doc: dict[str, Any]) -> list[Any]:
    gt = doc.get("gt_verification")
    if gt:
        summary = gt["summary"]
        gt_display = (
            f"{summary['contract_verified']}/{summary['total_requirements']} "
            f"({summary['unique_gt_pages']} 页)"
        )
    else:
        gt_display = "—"
    return [
        doc["label"],
        doc["channel"],
        doc["page_count"],
        doc["block_count"],
        f"{doc['table_count']} / {len(doc['pages_with_tables'])}",
        len(doc["needs_ocr_pages"]),
        doc["signal_page_counts"].get("blank_page", 0),
        doc["signal_page_counts"].get("suspected_scanned_page", 0),
        doc["signal_page_counts"].get("mixed_text_and_image", 0),
        doc["signal_page_counts"].get("low_text_page", 0),
        f"{len(doc['table_warning_pages'])} 页 / {doc['table_warning_total_count']} 条",
        gt_display,
    ]


def _generate_markdown(result: dict[str, Any]) -> str:
    documents = result["documents"]
    docs_by_key = {doc["document_key"]: doc for doc in documents}
    synthetic_docs = [
        doc for doc in documents if doc["slice"] == "synthetic_fixture"
    ]
    local_doc = docs_by_key.get("tender_001_local")
    mineru_doc = docs_by_key.get("tender_001_mineru")
    cross = result["slices"]["cross_parser_tender_001"]
    lines: list[str] = []
    lines.append("# 解析质量离线诊断报告（P1 任务 B）")
    lines.append("")
    lines.append(f"- 生成时间：{result['generated_at']}")
    lines.append(
        "- 范围：现有 `tender_001` 本地 pdfplumber / 真实 MinerU 结果、25 条 GT 引文回查、"
        "以及 2 个本地合成 PDF 夹具；**不修改生产解析逻辑与共享 schema**。"
    )
    lines.append(
        "- 机器可读结果：`evaluation/parsing/parsing_quality_diagnostics.json`"
    )
    lines.append(
        "- 现有 P1-01 基线报告：`evaluation/parsing/REPORT.md`、"
        "`local_tender_001_results.json`、`real_tender_001_results.json`"
    )
    lines.append("")
    lines.append("> **边界声明**：本报告只量化当前已有样本上的解析契约特征、warning 与 GT 引文回查情况。"
                 "真实公开招标文件只有 1 份 `tender_001`，GT 仅 25 条引文、覆盖 11/73 页，"
                 "不能从单份招标文件推导总体 OCR 准确率或总体解析准确率。")
    lines.append("")

    lines.append("## 1. 证据分级与判定口径")
    lines.append("")
    lines.append(_markdown_table(
        ["证据级别", "含义"],
        [[tier, meaning] for tier, meaning in EVIDENCE_LEGEND.items()],
    ))
    lines.append("")
    lines.append(
        f"- 低文本量启发式阈值：`0 < text_chars < {LOW_TEXT_CHAR_THRESHOLD}`（`page.text.strip()` 字符数）。"
    )
    lines.append(
        f"- 表格空单元格启发式：表格总单元格数 ≥ {MIN_EMPTY_TABLE_CELLS_FOR_HEURISTIC}，"
        f"空字符串单元格比例 ≥ {HIGH_EMPTY_TABLE_CELL_RATIO}，且该页无 `missing_cells` warning。"
        "注意：输出行中的空字符串不等于解析器原始 `None` 单元格，不等同于 parser warning。"
    )
    lines.append(
        f"- 图像覆盖率启发式阈值：`image_coverage_ratio ≥ {HIGH_IMAGE_COVERAGE_RATIO}`；"
        "混合图文页信号：页面含图像且文本字符数 > 0。"
    )
    lines.append(
        f"- 跨通道文本差异启发式：两通道字符数最大值 ≥ {MIN_TEXT_CHARS_FOR_CHANNEL_DELTA} 且相对差 ≥ "
        f"{CHANNEL_TEXT_DELTA_RELATIVE_THRESHOLD:.0%}。"
    )
    lines.append("")

    lines.append("## 2. 文档级切片总览")
    lines.append("")
    lines.append(_markdown_table(
        [
            "文档",
            "通道",
            "页数",
            "block",
            "表格块/有表页",
            "needs_ocr页",
            "空白候选",
            "疑似扫描候选",
            "混合图文",
            "低文本页",
            "表格warning",
            "GT契约通过",
        ],
        [_document_summary_row(doc) for doc in documents],
    ))
    lines.append("")
    lines.append("逐页特征与异常清单（仅列有 signal、warning、GT 失败或合成夹具页面）：")
    lines.append("")
    for doc in synthetic_docs:
        lines.append(f"### {doc['label']}（{doc['channel']}）")
        lines.append("")
        rows = []
        for page in doc["pages"]:
            rows.append(
                [
                    page["page_number"],
                    page["text_chars"],
                    (
                        f"{page['pdf']['image_count']}/{page['pdf']['image_coverage_ratio']}"
                        if page["pdf"]["available"]
                        else "unavailable"
                    ),
                    page["block_count"],
                    page["table_block_count"],
                    _warning_codes_display(page),
                    _compact_page_signal_codes(page),
                    doc["gt_verification"] is not None and page["gt_failed_requirement_ids"] or "—",
                    "\n".join(
                        f"{check['check']}={'PASS' if check['passed'] else 'FAIL'}"
                        for check in (doc.get("synthetic_fixture_checks") or [])
                    )
                    if page["page_number"] == 1
                    else "",
                ]
            )
        lines.append(_markdown_table(
            [
                "页",
                "字符数",
                "图像数/覆盖率",
                "block",
                "表块",
                "warning",
                "signals",
                "GT失败",
                "合成夹具检查",
            ],
            rows,
        ))
        lines.append("")

    if local_doc and mineru_doc and local_doc["pages"] and mineru_doc["pages"]:
        local_pages = {page["page_number"]: page for page in local_doc["pages"]}
        mineru_pages = {page["page_number"]: page for page in mineru_doc["pages"]}
        abnormal_page_numbers: set[int] = set()
        for page in local_doc["pages"] + mineru_doc["pages"]:
            if page["signals"] or page["gt_failed_requirement_ids"]:
                abnormal_page_numbers.add(page["page_number"])
        lines.append("### tender_001（本地 pdfplumber vs 真实 MinerU）异常/提示页")
        lines.append("")
        rows = []
        for page_number in sorted(abnormal_page_numbers):
            local_page = local_pages.get(page_number)
            mineru_page = mineru_pages.get(page_number)
            if local_page is None or mineru_page is None:
                continue
            gt_failures: list[str] = []
            if local_page["gt_failed_requirement_ids"]:
                gt_failures.append(
                    "local:" + ",".join(local_page["gt_failed_requirement_ids"])
                )
            if mineru_page["gt_failed_requirement_ids"]:
                gt_failures.append(
                    "MinerU:" + ",".join(mineru_page["gt_failed_requirement_ids"])
                )
            rows.append(
                [
                    page_number,
                    local_page["text_chars"],
                    local_page["table_block_count"],
                    _warning_codes_display(local_page),
                    ", ".join(
                        signal["code"]
                        for signal in local_page["signals"]
                        if signal["evidence_tier"] != "gt_verified"
                    )
                    or "—",
                    mineru_page["text_chars"],
                    mineru_page["table_block_count"],
                    _warning_codes_display(mineru_page),
                    ", ".join(
                        signal["code"]
                        for signal in mineru_page["signals"]
                        if signal["evidence_tier"] != "gt_verified"
                    )
                    or "—",
                    ", ".join(gt_failures) if gt_failures else "—",
                ]
            )
        lines.append(_markdown_table(
            [
                "页",
                "本地字符",
                "本地表块",
                "本地warning",
                "本地signals",
                "MinerU字符",
                "MinerU表块",
                "MinerU warning",
                "MinerU signals",
                "GT失败",
            ],
            rows,
        ))
        lines.append("")

    lines.append("## 3. 空白页、疑似扫描页与混合文本/图像页")
    lines.append("")
    blank_entries = result["slices"]["blank_pages"]
    scan_entries = result["slices"]["suspected_scanned_pages"]
    mixed_entries = result["slices"]["mixed_text_and_image_pages"]
    lines.append("### 3.1 空白页候选")
    lines.append("")
    if blank_entries:
        lines.append(_markdown_table(
            ["文档", "通道", "页", "字符数", "image数/覆盖率", "signals/依据"],
            [
                [
                    entry["document_key"],
                    entry["channel"],
                    entry["page_number"],
                    entry["text_chars"],
                    (
                        f"{entry['pdf']['image_count']}/{entry['pdf']['image_coverage_ratio']}"
                        if entry["pdf"]["available"]
                        else "unavailable"
                    ),
                    ", ".join(
                        f"{signal['code']}[{signal['evidence_tier']}]"
                        for signal in entry["signals"]
                    ),
                ]
                for entry in blank_entries
            ],
        ))
    else:
        lines.append("无。")
    lines.append("")
    lines.append(
        "说明：合成夹具 `synthetic_scanned_and_empty.pdf` 第 2 页为构造性空白页，"
        "由 parser_reported `page_blank` warning 捕获；`tender_001` 两通道均未出现空白页。"
    )
    lines.append("")
    lines.append("### 3.2 疑似扫描页")
    lines.append("")
    if scan_entries:
        lines.append(_markdown_table(
            ["文档", "通道", "页", "字符数", "needs_ocr", "image数/覆盖率", "signals/依据"],
            [
                [
                    entry["document_key"],
                    entry["channel"],
                    entry["page_number"],
                    entry["text_chars"],
                    entry["needs_ocr"],
                    (
                        f"{entry['pdf']['image_count']}/{entry['pdf']['image_coverage_ratio']}"
                        if entry["pdf"]["available"]
                        else "unavailable"
                    ),
                    ", ".join(
                        f"{signal['code']}[{signal['evidence_tier']}]"
                        for signal in entry["signals"]
                    ),
                ]
                for entry in scan_entries
            ],
        ))
    else:
        lines.append("无。")
    lines.append("")
    lines.append(
        "说明：只有合成夹具第 1 页触发 `page_no_text_layer`（图像覆盖约 100%，未执行 OCR）；"
        "`tender_001` 两通道 `needs_ocr_pages=[]`，当前 seed 没有真实扫描页，不能据此评估真实扫描路由或 OCR 质量。"
    )
    lines.append("")
    lines.append("### 3.3 混合文本/图像页（启发式，仅供排查）")
    lines.append("")
    if mixed_entries:
        lines.append(_markdown_table(
            ["文档", "通道", "页", "字符数", "image数/覆盖率", "证据级别"],
            [
                [
                    entry["document_key"],
                    entry["channel"],
                    entry["page_number"],
                    entry["text_chars"],
                    f"{entry['pdf']['image_count']}/{entry['pdf']['image_coverage_ratio']}",
                    "heuristic",
                ]
                for entry in mixed_entries
            ],
        ))
    else:
        lines.append("无。")
    lines.append("")
    lines.append(
        "说明：这些页面在 `tender_001` 中仍有可提取文本，因此不会触发当前 `page_no_text_layer` 路由；"
        "图像可能是二维码、截图或签章，需真实混合扫描样本与人工 GT 才能判断是否应 OCR。"
    )
    lines.append("")

    lines.append("## 4. 表格 warning 切片")
    lines.append("")
    table_rows = []
    for doc in documents:
        table_rows.append(
            [
                doc["label"],
                doc["channel"],
                doc["table_count"],
                len(doc["pages_with_tables"]),
                doc["table_warning_total_count"],
                ", ".join(
                    f"{code}×{count}"
                    for code, count in sorted(doc["warning_counts_by_code"].items())
                    if code in TABLE_WARNING_CODES
                )
                or "—",
                len(doc["table_warning_pages"]),
                doc["table_warning_pages"],
            ]
        )
    lines.append(_markdown_table(
        [
            "文档",
            "通道",
            "表格块",
            "有表页",
            "表格warning总数",
            "按code计数",
            "warning页数",
            "warning页码",
        ],
        table_rows,
    ))
    lines.append("")
    lines.append(
        "说明：`missing_cells` 为 info 级，来自底层单元格 `None`/未解析，不等同于表格内容有误；"
        "MinerU 的 `irregular_table_rows` 为适配器基于 HTML 行列检测的 warning 级结构提示。"
        "warning 是需复核信号，不是“每页一个解析错误”。"
    )
    lines.append("")
    high_empty_entries = result["slices"]["high_empty_table_cell_ratio_pages"]
    lines.append("### 4.1 高空单元格比例但无 missing_cells warning 的页面（启发式）")
    lines.append("")
    if high_empty_entries:
        lines.append(_markdown_table(
            ["文档", "通道", "页", "空单元格/总单元格", "比例"],
            [
                [
                    entry["document_key"],
                    entry["channel"],
                    entry["page_number"],
                    f"{entry['detail']['empty_cells']}/{entry['detail']['table_cells']}",
                    entry["detail"]["ratio"],
                ]
                for entry in high_empty_entries
            ],
        ))
    else:
        lines.append("无。")
    lines.append("")
    if local_doc and mineru_doc and local_doc["pages"] and mineru_doc["pages"]:
        lines.append("### 4.2 tender_001 两通道表格 warning 页码对照")
        lines.append("")
        local_warning_pages = set(local_doc["table_warning_pages"])
        mineru_warning_pages = set(mineru_doc["table_warning_pages"])
        all_warning_pages = sorted(local_warning_pages | mineru_warning_pages)
        local_pages = {page["page_number"]: page for page in local_doc["pages"]}
        mineru_pages = {page["page_number"]: page for page in mineru_doc["pages"]}
        lines.append(_markdown_table(
            ["页", "本地warning", "MinerU warning", "本地空单元格比例", "MinerU空单元格比例"],
            [
                [
                    page_number,
                    _warning_codes_display(local_pages[page_number]),
                    _warning_codes_display(mineru_pages[page_number]),
                    (
                        f"{local_pages[page_number]['table_empty_cell_count']}/"
                        f"{local_pages[page_number]['table_cell_count']}"
                    ),
                    (
                        f"{mineru_pages[page_number]['table_empty_cell_count']}/"
                        f"{mineru_pages[page_number]['table_cell_count']}"
                    ),
                ]
                for page_number in all_warning_pages
            ],
        ))
        lines.append("")
        lines.append(
            f"本地 warning 页 {len(local_warning_pages)} 页 / {local_doc['table_warning_total_count']} 条；"
            f"真实 MinerU warning 页 {len(mineru_warning_pages)} 页 / {mineru_doc['table_warning_total_count']} 条。"
            "两通道一致 warning 页与差异页详见 JSON；差异本身没有单元格 GT，不能据此判定哪边正确。"
        )
        lines.append("")

    lines.append("## 5. 文本量异常切片（启发式）")
    lines.append("")
    stats_rows = []
    for doc in documents:
        stats = doc["text_char_stats"]
        stats_rows.append(
            [
                doc["label"],
                doc["channel"],
                stats["text_chars_total"],
                stats["text_chars_median"],
                stats["text_chars_min"],
                stats["text_chars_max"],
                doc["signal_pages"].get("low_text_page", []),
            ]
        )
    lines.append(_markdown_table(
        [
            "文档",
            "通道",
            "总字符",
            "中位数",
            "最小",
            "最大",
            f"低文本页(<{LOW_TEXT_CHAR_THRESHOLD})",
        ],
        stats_rows,
    ))
    lines.append("")
    lines.append(
        "说明：低文本页可能只是封面、章节过渡、签章/格式模板或试运行页，不是已确认缺陷；"
        "合成异常夹具第 3 页正常文本仅 64 字，也会触发同一阈值，说明该阈值只适合作为排查入口。"
    )
    lines.append("")
    if local_doc and mineru_doc:
        lines.append("### 5.1 tender_001 跨通道文本量/表块显著差异页（启发式）")
        lines.append("")
        key_pages = [
            page
            for page in cross["pages"]
            if any(
                flag in page["flags"]
                for flag in (
                    "text_chars_relative_delta_over_threshold",
                    "table_block_count_diff",
                    "needs_ocr_diff",
                    "empty_vs_nonempty_text_diff",
                    "page_missing_in_one_channel",
                )
            )
        ]
        if key_pages:
            lines.append(_markdown_table(
                [
                    "页",
                    "本地字符",
                    "MinerU字符",
                    "相对差",
                    "本地表块",
                    "MinerU表块",
                    "flags",
                ],
                [
                    [
                        page["page_number"],
                        page.get("local_text_chars"),
                        page.get("mineru_text_chars"),
                        page.get("text_chars_relative_delta"),
                        page.get("local_table_block_count"),
                        page.get("mineru_table_block_count"),
                        ", ".join(page["flags"]),
                    ]
                    for page in key_pages
                ],
            ))
        else:
            lines.append("无。")
        lines.append("")
        warning_diff_pages = cross["summary"]["pages_with_warning_code_diff"]
        lines.append(
            f"warning code 集合差异共 {len(warning_diff_pages)} 页"
            f"（{warning_diff_pages}，其中部分页也出现在上表或 JSON `pages`）；"
            "均无单元格/整页 GT 验证。"
        )
        lines.append("")

    lines.append("## 6. GT 引文回查切片（已由 GT 验证）")
    lines.append("")
    lines.append(
        "GT 样本：`data/seed/annotations/tender_001/requirements.json` 中 25 条 requirements，"
        "分布在 11 个物理页；单标注者、未双人复核。回查检查的是原文连续子串、连续 block 区间和 "
        "`verify_evidence_ref` 契约，不等于整页文本、表格单元格或 OCR 准确率。"
    )
    lines.append("")
    gt_rows = []
    for doc in documents:
        gt = doc.get("gt_verification")
        if not gt:
            continue
        summary = gt["summary"]
        gt_rows.append(
            [
                doc["label"],
                doc["channel"],
                summary["page_text_matched"],
                summary["block_span_matched"],
                summary["contract_verified"],
                summary["total_requirements"],
                summary["failed_requirement_ids"] or "—",
                gt["recomputed_from_raw_matches_committed"],
            ]
        )
    lines.append(_markdown_table(
        [
            "文档",
            "通道",
            "页文本匹配",
            "连续block匹配",
            "契约通过",
            "GT总数",
            "失败requirement",
            "从raw重算一致",
        ],
        gt_rows,
    ))
    lines.append("")
    lines.append("### 6.1 GT 失败条目（失败本身已由 GT/契约验证；原因分类为启发式）")
    lines.append("")
    failed_rows = []
    for doc in documents:
        gt = doc.get("gt_verification")
        if not gt:
            continue
        for item in gt["requirements"]:
            if item["contract_verified"]:
                continue
            mismatch = item.get("mismatch_classification") or {}
            failed_rows.append(
                [
                    doc["label"],
                    item["requirement_id"],
                    item["page_number"],
                    item.get("category"),
                    item.get("error"),
                    mismatch.get("likely_cause", "unavailable"),
                    mismatch.get("width_and_punctuation_normalized_match"),
                    mismatch.get("confusable_normalized_match"),
                ]
            )
    if failed_rows:
        lines.append(_markdown_table(
            [
                "文档",
                "requirement",
                "页",
                "类别",
                "契约错误",
                "启发式原因分类",
                "宽度/标点归一后匹配",
                "混淆字符归一后匹配",
            ],
            failed_rows,
        ))
    else:
        lines.append("无失败条目。")
    lines.append("")
    lines.append("### 6.2 GT 页与表格 warning 页交集")
    lines.append("")
    overlap_rows = []
    for doc in documents:
        gt = doc.get("gt_verification")
        if not gt:
            continue
        summary = gt["summary"]
        overlap_rows.append(
            [
                doc["label"],
                summary["table_warning_overlap_pages"],
                summary["table_warning_overlap_requirement_count"],
                summary["table_warning_overlap_contract_verified_count"],
            ]
        )
    lines.append(_markdown_table(
        [
            "文档",
            "与warning页交集",
            "交集内GT条数",
            "其中契约通过",
        ],
        overlap_rows,
    ))
    lines.append("")
    lines.append(
        "说明：引文回查通过只证明该段引文在渲染文本中可定位；表格 warning 页上的引文通过并不证明表格单元格/行列完整。"
        "GT 页集合与低文本页、空白页、扫描样例均没有交集；这些切片只能依靠 parser 输出或启发式信号，"
        "合成扫描与空白页由夹具构造预期检查，而非真实 GT。"
    )
    lines.append("")

    lines.append("## 7. 通道差异（本地 pdfplumber vs 真实 MinerU，启发式）")
    lines.append("")
    if (
        local_doc
        and mineru_doc
        and local_doc.get("gt_verification")
        and mineru_doc.get("gt_verification")
    ):
        lines.append(_markdown_table(
            ["指标", "本地 pdfplumber", "真实 MinerU"],
            [
                ["页数", local_doc["page_count"], mineru_doc["page_count"]],
                ["block 数", local_doc["block_count"], mineru_doc["block_count"]],
                ["block 类型", json.dumps(local_doc["block_types"], ensure_ascii=False), json.dumps(mineru_doc["block_types"], ensure_ascii=False)],
                ["表格块 / 有表页", f"{local_doc['table_count']} / {len(local_doc['pages_with_tables'])}", f"{mineru_doc['table_count']} / {len(mineru_doc['pages_with_tables'])}"],
                ["表格 warning 页 / 条", f"{len(local_doc['table_warning_pages'])} / {local_doc['table_warning_total_count']}", f"{len(mineru_doc['table_warning_pages'])} / {mineru_doc['table_warning_total_count']}"],
                ["总字符（去首尾空白）", local_doc["text_char_stats"]["text_chars_total"], mineru_doc["text_char_stats"]["text_chars_total"]],
                ["页面字符中位数", local_doc["text_char_stats"]["text_chars_median"], mineru_doc["text_char_stats"]["text_chars_median"]],
                ["GT 契约通过", local_doc["gt_verification"]["summary"]["contract_verified"], mineru_doc["gt_verification"]["summary"]["contract_verified"]],
            ],
        ))
        lines.append("")
        lines.append(
            f"- 文本量相对差超过阈值的页：{cross['summary'].get('pages_with_text_delta_over_threshold')}；"
            f"表块数量差异页：{cross['summary'].get('pages_with_table_block_count_diff')}；"
            f"文本量或表块结构显著差异页合集：{cross['summary'].get('pages_with_major_or_structural_difference')}；"
            f"warning code 差异页数量：{len(cross['summary']['pages_with_warning_code_diff'])}。"
        )
        gt_diff = cross.get("gt_quote_trace_difference")
        if gt_diff:
            lines.append(
                "- GT 引文回查仅本地通过的 requirement："
                f"{gt_diff['only_local_contract_verified_requirement_ids']}（已由 GT/契约验证的通道差异）。"
            )
        lines.append(
            "- 两通道表格覆盖页完全相同" if cross["summary"]["same_table_pages"] else
            "- 两通道表格覆盖页不同。"
        )
    else:
        lines.append("缺少任一路的逐页 raw 数据，无法进行逐页跨通道比较。")
    lines.append("")

    lines.append("## 8. 结论：已由 GT 验证 vs 仅供排查的启发式信号")
    lines.append("")
    lines.append("### 8.1 已由 GT / 契约验证")
    lines.append("")
    for item in result["gt_verified_findings"]:
        lines.append(f"- {item}")
    lines.append("")
    lines.append("### 8.2 解析器契约输出（可复现，但不等于内容正确）")
    lines.append("")
    for item in result["parser_reported_findings"]:
        lines.append(f"- {item}")
    lines.append("")
    lines.append("### 8.3 仅供排查的启发式信号（未由 GT 验证）")
    lines.append("")
    for item in result["heuristic_only_findings"]:
        lines.append(f"- {item}")
    lines.append("")

    lines.append("## 9. 局限与不能外推的结论")
    lines.append("")
    for item in result["limitations"]:
        lines.append(f"- {item}")
    lines.append("")
    lines.append("**不得据本报告给出总体 OCR 准确率数字。** 23/25 与 25/25 是同批 GT 引文回查通过条数，"
                 "样本仅来自单份招标文件且只有引文级 GT。")
    lines.append("")

    lines.append("## 10. 下一步需要补充的样本")
    lines.append("")
    lines.append(_markdown_table(
        ["优先级", "样本类别", "当前缺口", "建议补充样本", "主要诊断指标"],
        [
            [
                item["priority"],
                item["category"],
                item["gap"],
                "；".join(item["samples_to_add"]),
                "；".join(item["diagnostic_signals"]),
            ]
            for item in result["next_sample_requirements"]
        ],
    ))
    lines.append("")

    lines.append("## 11. 复现方式与输入来源")
    lines.append("")
    lines.append("```bash")
    lines.append(
        "PYTHONPATH=backend backend/.venv/bin/python "
        "evaluation/parsing/diagnose_parsing_quality.py"
    )
    lines.append("```")
    lines.append("")
    lines.append("输出文件：")
    lines.append("- `evaluation/parsing/parsing_quality_diagnostics.json`")
    lines.append("- `evaluation/parsing/DIAGNOSTICS_REPORT.md`")
    lines.append("")
    lines.append("输入来源：")
    input_rows = []
    for name, info in result["inputs"].items():
        input_rows.append(
            [
                name,
                info["path"],
                info["exists"],
                info.get("sha256", "")[:16] if info.get("sha256") else "—",
            ]
        )
    lines.append(_markdown_table(["输入", "路径", "存在", "SHA-256前16位"], input_rows))
    lines.append("")
    lines.append(
        "说明：`data/tmp/` 下 raw parsed JSON 与真实 MinerU 输出不入 Git；若在新工作区缺失，"
        "本地 `tender_001` 可由 PDF 重新运行 `evaluate_local_tender_001.py` 生成 raw，"
        "真实 MinerU 需显式授权后重跑 `evaluate_real_mineru.py --allow-external` 或使用已有 raw。"
        "提交的 JSON 仅包含逐页聚合特征、warning 和布尔回查结果，不含原始全文。"
    )
    lines.append("")
    return "\n".join(lines)


def _build_report_findings(result: dict[str, Any]) -> None:
    documents = result["documents"]
    docs_by_key = {doc["document_key"]: doc for doc in documents}
    local_doc = docs_by_key.get("tender_001_local")
    mineru_doc = docs_by_key.get("tender_001_mineru")
    gt_verified: list[str] = []
    for doc in documents:
        gt = doc.get("gt_verification")
        if not gt:
            continue
        summary = gt["summary"]
        gt_verified.append(
            f"{doc['label']}（{doc['channel']}）：{summary['contract_verified']}/"
            f"{summary['total_requirements']} 条 GT 引文通过 page_text + 连续 block + "
            f"verify_evidence_ref 契约校验；GT 覆盖 {summary['unique_gt_pages']}/"
            f"{summary['document_page_count']} 页；失败条目 {summary['failed_requirement_ids'] or '无'}。"
        )
        for item in gt["requirements"]:
            if item["contract_verified"]:
                continue
            mismatch = item.get("mismatch_classification") or {}
            gt_verified.append(
                f"{doc['label']} GT 失败：{item['requirement_id']}（p{item['page_number']}，"
                f"{item.get('category')}），契约错误 `{item.get('error')}`；"
                f"启发式原因分类 `{mismatch.get('likely_cause', 'unavailable')}`。"
            )
        if summary["table_warning_overlap_requirement_count"]:
            gt_verified.append(
                f"{doc['label']}：GT 与表格 warning 页交集 {summary['table_warning_overlap_pages']}，"
                f"涉及 {summary['table_warning_overlap_requirement_count']} 条 GT，"
                f"其中 {summary['table_warning_overlap_contract_verified_count']} 条引文仍通过契约；"
                "仅证明引文可回查，不验证表格结构。"
            )
    if (
        local_doc
        and mineru_doc
        and local_doc.get("gt_verification")
        and mineru_doc.get("gt_verification")
    ):
        gt_diff = result["slices"]["cross_parser_tender_001"].get(
            "gt_quote_trace_difference"
        )
        if gt_diff:
            gt_verified.append(
                "tender_001 本地与 MinerU 的 GT 契约通过差异条目："
                f"{gt_diff['only_local_contract_verified_requirement_ids']}；"
                "这是同批 GT 引文的通道差异，不是总体 OCR 准确率。"
            )

    parser_reported: list[str] = []
    for doc in documents:
        checks = doc.get("synthetic_fixture_checks")
        if checks:
            failed = [check["check"] for check in checks if not check["passed"]]
            parser_reported.append(
                f"{doc['label']}（{doc['channel']}）：合成夹具构造预期检查 "
                f"{sum(1 for check in checks if check['passed'])}/{len(checks)} 通过"
                + (f"，失败项 {failed}。" if failed else "。")
            )
        if doc["table_warning_total_count"]:
            parser_reported.append(
                f"{doc['label']}（{doc['channel']}）：{doc['table_count']} 个表格块/"
                f"{len(doc['pages_with_tables'])} 个有表页；表格 warning "
                f"{doc['table_warning_total_count']} 条，分布在 {len(doc['table_warning_pages'])} 页 "
                f"{doc['table_warning_pages']}；按 code："
                f"{ {code: count for code, count in doc['warning_counts_by_code'].items() if code in TABLE_WARNING_CODES} }。"
            )
        if doc["signal_page_counts"].get("suspected_scanned_page"):
            parser_reported.append(
                f"{doc['label']}（{doc['channel']}）：疑似扫描页 "
                f"{doc['signal_pages']['suspected_scanned_page']}（parser warning/契约输出）；"
                "未执行 OCR。"
            )
        if doc["signal_page_counts"].get("blank_page"):
            parser_reported.append(
                f"{doc['label']}（{doc['channel']}）：空白页候选 "
                f"{doc['signal_pages']['blank_page']}（`page_blank`）。"
            )
    if local_doc and mineru_doc and local_doc["pages"] and mineru_doc["pages"]:
        parser_reported.append(
            f"tender_001 两通道 `needs_ocr_pages`：本地 {local_doc['needs_ocr_pages']}，"
            f"MinerU {mineru_doc['needs_ocr_pages']}；没有真实扫描页触发路由。"
        )

    heuristic_only: list[str] = []
    for doc in documents:
        if doc["signal_pages"].get("low_text_page"):
            heuristic_only.append(
                f"{doc['label']}（{doc['channel']}）：低文本量页 "
                f"{doc['signal_pages']['low_text_page']}（阈值 {LOW_TEXT_CHAR_THRESHOLD} 字，未 GT 验证）。"
            )
        if doc["signal_pages"].get("mixed_text_and_image"):
            heuristic_only.append(
                f"{doc['label']}（{doc['channel']}）：混合文本/图像页 "
                f"{doc['signal_pages']['mixed_text_and_image']}（未触发当前 needs_ocr 路由）。"
            )
    high_empty = result["slices"]["high_empty_table_cell_ratio_pages"]
    if high_empty:
        heuristic_only.append(
            "高空单元格比例且无 missing_cells warning 的页面："
            + "、".join(
                f"{entry['document_key']} p{entry['page_number']}"
                f"({entry['detail']['empty_cells']}/{entry['detail']['table_cells']})"
                for entry in high_empty
            )
            + "；空字符串单元格可能包含正常空单元格，需表格 GT 复核。"
        )
    cross = result["slices"]["cross_parser_tender_001"]
    if cross["comparable"]:
        heuristic_only.append(
            "tender_001 跨通道文本量/表块差异页：文本相对差超阈值或结构差异页 "
            f"{cross['summary']['pages_with_major_or_structural_difference']}，"
            f"表块数量差异页 {cross['summary']['pages_with_table_block_count_diff']}，"
            f"warning code 差异页 {len(cross['summary']['pages_with_warning_code_diff'])} 页；"
            "无单元格/整页 GT，不判定哪通道正确。"
        )
    if not heuristic_only:
        heuristic_only.append("当前样本未产生启发式异常信号。")
    result["gt_verified_findings"] = gt_verified
    result["parser_reported_findings"] = parser_reported
    result["heuristic_only_findings"] = heuristic_only


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local-results", type=Path, default=DEFAULT_LOCAL_RESULTS)
    parser.add_argument("--mineru-results", type=Path, default=DEFAULT_MINERU_RESULTS)
    parser.add_argument("--local-parsed", type=Path, default=DEFAULT_LOCAL_PARSED)
    parser.add_argument("--mineru-parsed", type=Path, default=DEFAULT_MINERU_PARSED)
    parser.add_argument("--ground-truth", type=Path, default=DEFAULT_GT)
    parser.add_argument("--tender-pdf", type=Path, default=DEFAULT_TENDER_PDF)
    parser.add_argument("--synthetic-clean-pdf", type=Path, default=DEFAULT_CLEAN_PDF)
    parser.add_argument("--synthetic-anomaly-pdf", type=Path, default=DEFAULT_ANOMALY_PDF)
    parser.add_argument("--json-output", type=Path, default=DEFAULT_OUTPUT_JSON)
    parser.add_argument("--markdown-output", type=Path, default=DEFAULT_OUTPUT_MD)
    args = parser.parse_args()

    input_warnings: list[str] = []
    gt_data = _load_json(args.ground_truth)
    if gt_data is None:
        input_warnings.append(f"GT 文件不存在：{_display_path(args.ground_truth)}")
    local_results = _load_json(args.local_results)
    mineru_results = _load_json(args.mineru_results)
    if local_results is None:
        input_warnings.append(f"本地结果不存在：{_display_path(args.local_results)}")
    if mineru_results is None:
        input_warnings.append(f"MinerU 结果不存在：{_display_path(args.mineru_results)}")

    local_raw = _load_json(args.local_parsed)
    local_source_note = "data/tmp raw parsed snapshot；汇总与 committed local_tender_001_results.json 交叉核对"
    if local_raw is None and args.tender_pdf.is_file():
        input_warnings.append(
            "本地 raw parsed JSON 不存在，已从 tender_001 PDF 用 PdfplumberParser 重新本地解析。"
        )
        local_raw = PdfplumberParser().parse(_build_tender_request(args.tender_pdf)).model_dump()
        local_source_note = "raw parsed JSON 缺失，由 tender_001 PDF 本地重解析"
    elif local_raw is None:
        input_warnings.append(
            "本地 raw parsed JSON 与 tender_001 PDF 均不存在，本地切片退化为 committed 汇总级别。"
        )
    mineru_raw = _load_json(args.mineru_parsed)
    mineru_source_note = "data/tmp raw parsed snapshot；汇总与 committed real_tender_001_results.json 交叉核对"
    if mineru_raw is None:
        input_warnings.append(
            "MinerU raw parsed JSON 不存在，MinerU 切片退化为 committed 汇总级别（无逐页文本量特征）。"
        )

    synthetic_clean_raw = (
        _parse_synthetic_fixture(args.synthetic_clean_pdf, "synthetic_tender_clean")
        if args.synthetic_clean_pdf.is_file()
        else None
    )
    synthetic_anomaly_raw = (
        _parse_synthetic_fixture(args.synthetic_anomaly_pdf, "synthetic_scanned_empty")
        if args.synthetic_anomaly_pdf.is_file()
        else None
    )
    if synthetic_clean_raw is None:
        input_warnings.append(f"合成干净夹具不存在：{_display_path(args.synthetic_clean_pdf)}")
    if synthetic_anomaly_raw is None:
        input_warnings.append(f"合成异常夹具不存在：{_display_path(args.synthetic_anomaly_pdf)}")

    tender_pdf_features = _pdf_page_features(args.tender_pdf)
    clean_pdf_features = _pdf_page_features(args.synthetic_clean_pdf)
    anomaly_pdf_features = _pdf_page_features(args.synthetic_anomaly_pdf)

    documents: list[dict[str, Any]] = []
    if synthetic_clean_raw is not None:
        documents.append(
            _build_document(
                doc_key="synthetic_clean_local",
                document_id="synthetic_tender_clean",
                label="合成夹具 synthetic_tender_clean.pdf",
                slice_name="synthetic_fixture",
                channel="local_pdfplumber",
                raw_doc=synthetic_clean_raw,
                pdf_page_features=clean_pdf_features,
                results=None,
                gt_data=None,
                source_note="本地合成夹具：3 页（文本/4×4表格/文本），由 PdfplumberParser 现场解析",
            )
        )
    if synthetic_anomaly_raw is not None:
        documents.append(
            _build_document(
                doc_key="synthetic_scanned_empty_local",
                document_id="synthetic_scanned_empty",
                label="合成夹具 synthetic_scanned_and_empty.pdf",
                slice_name="synthetic_fixture",
                channel="local_pdfplumber",
                raw_doc=synthetic_anomaly_raw,
                pdf_page_features=anomaly_pdf_features,
                results=None,
                gt_data=None,
                source_note="本地合成夹具：3 页（扫描模拟页/空白页/正常文本），由 PdfplumberParser 现场解析",
            )
        )
    if local_raw is not None or local_results is not None:
        documents.append(
            _build_document(
                doc_key="tender_001_local",
                document_id="tender_001",
                label="真实招标文件 tender_001",
                slice_name="real_tender_gt_sample",
                channel="local_pdfplumber",
                raw_doc=local_raw,
                pdf_page_features=tender_pdf_features,
                results=local_results,
                gt_data=gt_data,
                source_note=local_source_note,
            )
        )
    if mineru_raw is not None or mineru_results is not None:
        documents.append(
            _build_document(
                doc_key="tender_001_mineru",
                document_id="tender_001",
                label="真实招标文件 tender_001",
                slice_name="real_tender_gt_sample",
                channel="remote_mineru",
                raw_doc=mineru_raw,
                pdf_page_features=tender_pdf_features,
                results=mineru_results,
                gt_data=gt_data,
                source_note=mineru_source_note,
            )
        )

    docs_by_key = {doc["document_key"]: doc for doc in documents}
    local_doc = docs_by_key.get("tender_001_local")
    mineru_doc = docs_by_key.get("tender_001_mineru")
    if local_doc is not None and mineru_doc is not None:
        cross_parser = _build_cross_parser_comparison(local_doc, mineru_doc)
    else:
        cross_parser = {
            "document_id": "tender_001",
            "evidence_tier": "heuristic",
            "comparable": False,
            "summary": {"note": "缺少本地或 MinerU 文档切片，无法比较。"},
            "gt_quote_trace_difference": None,
            "pages": [],
        }

    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now(UTC).replace(microsecond=0).isoformat(),
        "scope_note": (
            "P1 任务 B 解析质量离线诊断；不改生产 parser/schema。"
            "所有逐页特征仅来自已有样本与合成夹具，不代表总体 OCR/解析准确率。"
        ),
        "evidence_legend": EVIDENCE_LEGEND,
        "thresholds": THRESHOLDS,
        "inputs": {
            "local_results": _file_info(args.local_results),
            "local_parsed": _file_info(args.local_parsed),
            "mineru_results": _file_info(args.mineru_results),
            "mineru_parsed": _file_info(args.mineru_parsed),
            "ground_truth": _file_info(args.ground_truth),
            "tender_pdf": _file_info(args.tender_pdf),
            "synthetic_clean_pdf": _file_info(args.synthetic_clean_pdf),
            "synthetic_anomaly_pdf": _file_info(args.synthetic_anomaly_pdf),
        },
        "input_warnings": input_warnings,
        "documents": documents,
        "slices": _build_slices(
            documents,
            cross_parser,
        ),
        "limitations": _build_limitations(),
        "next_sample_requirements": _build_next_samples(),
    }
    _build_report_findings(result)

    args.json_output.parent.mkdir(parents=True, exist_ok=True)
    args.json_output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    markdown = _generate_markdown(result)
    args.markdown_output.parent.mkdir(parents=True, exist_ok=True)
    args.markdown_output.write_text(markdown, encoding="utf-8")

    print(
        json.dumps(
            {
                "json_output": _display_path(args.json_output),
                "markdown_output": _display_path(args.markdown_output),
                "document_keys": [doc["document_key"] for doc in documents],
                "input_warnings": input_warnings,
                "gt_verified_findings": result["gt_verified_findings"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
