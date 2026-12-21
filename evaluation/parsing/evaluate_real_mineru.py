#!/usr/bin/env python3
"""Run the P1-01 real remote MinerU channel on tender_001 and trace 25 GT snippets.

This script performs a real external MinerU request. It refuses to run unless
``--allow-external`` is passed explicitly. The full parsed output is written to
an ignored local path; the committed summary only contains aggregate metrics,
warning locations and boolean Ground Truth checks (no original full text).

Usage (from repository root, with MINERU_API_URL/MINERU_API_KEY configured):
    PYTHONPATH=backend /path/to/python \
      evaluation/parsing/evaluate_real_mineru.py --allow-external
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.core.config import Settings  # noqa: E402
from app.ports import ParseDocumentInput  # noqa: E402
from app.schemas.document import DataPolicy, Document  # noqa: E402
from app.schemas.project import Project  # noqa: E402
from app.services.parsing import build_document_parsing_service  # noqa: E402
from evaluate_local_tender_001 import (  # noqa: E402
    _display_path,
    _parser_summary,
    _trace_requirements,
    _warning_summary,
)

DEFAULT_PDF = (
    REPO_ROOT / "data" / "seed" / "tenders" / "raw" / "henan_ai_support_platform_tender_2025.pdf"
)
DEFAULT_GT = (
    REPO_ROOT / "data" / "seed" / "annotations" / "tender_001" / "requirements.json"
)
DEFAULT_OUTPUT = REPO_ROOT / "evaluation" / "parsing" / "real_tender_001_results.json"
DEFAULT_RAW_OUTPUT = REPO_ROOT / "data" / "tmp" / "evaluation" / "tender_001.mineru.parsed.json"


def _build_request(pdf_path: Path) -> ParseDocumentInput:
    data = pdf_path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    project = Project(
        id="proj_eval_tender_001",
        name="P1-01 真实 MinerU 远程解析评估（tender_001）",
    )
    document = Document(
        id="tender_001",
        project_id=project.id,
        file_name=pdf_path.name,
        document_role="tender",
        data_origin="public_real",
        external_processing_allowed=True,
        external_processing_note=(
            "协调者于 2026-12-21 在 Phase 1 验收会话中显式授权对公开招标文件 "
            "tender_001 进行真实 MinerU 远程对照评测；仅用于解析评测。"
        ),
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path, default=DEFAULT_PDF)
    parser.add_argument("--ground-truth", type=Path, default=DEFAULT_GT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--raw-output", type=Path, default=DEFAULT_RAW_OUTPUT)
    parser.add_argument(
        "--allow-external",
        action="store_true",
        help="explicitly authorize uploading tender_001 to the configured MinerU API",
    )
    args = parser.parse_args()

    if not args.allow_external:
        print(
            json.dumps(
                {
                    "error": "external_processing_not_allowed",
                    "message": "真实 MinerU 外发需显式传入 --allow-external；未发起任何网络调用。",
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 2
    if not args.pdf.is_file():
        raise SystemExit(f"PDF not found: {args.pdf}")
    if not args.ground_truth.is_file():
        raise SystemExit(f"Ground truth not found: {args.ground_truth}")

    settings = Settings()
    if not settings.mineru_configured:
        print(
            json.dumps(
                {
                    "error": "mineru_not_configured",
                    "message": "未配置 MINERU_API_URL / MINERU_API_KEY；未发起网络调用。",
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 2

    request = _build_request(args.pdf)
    service = build_document_parsing_service(
        settings,
        force_remote_document_ids=[request.document.id],
    )
    started = time.perf_counter()
    parsed = service.parse(request)
    elapsed_ms = max(0, int(round((time.perf_counter() - started) * 1000)))

    ground_truth = json.loads(args.ground_truth.read_text(encoding="utf-8"))
    trace, trace_summary = _trace_requirements(parsed, ground_truth)
    warnings = _warning_summary(parsed)
    parser_summary = _parser_summary(parsed)
    blocks = [block for page in parsed.pages for block in page.blocks]
    remote_tables = [
        block
        for block in blocks
        if block.block_type == "table" and block.table is not None
    ]
    table_row_shape_issues = sum(
        1
        for block in remote_tables
        if block.table is not None
        and (
            any(
                len(row) != max(len(item) for item in block.table.rows)
                for row in block.table.rows
            )
            if block.table.rows
            else True
        )
    )

    results: dict[str, Any] = {
        "schema_version": "p1-01-real-mineru-eval-v1",
        "generated_at": datetime.now(UTC).isoformat(),
        "pdf": {
            "path": _display_path(args.pdf),
            "sha256": request.document.sha256,
            "size_bytes": request.document.size_bytes,
            "external_processing_allowed": True,
            "external_processing_note": request.document.external_processing_note,
        },
        "ground_truth": {
            "path": _display_path(args.ground_truth),
            "requirement_count": len(ground_truth["requirements"]),
        },
        "parser": parser_summary,
        "remote_summary": {
            "elapsed_ms_including_remote_calls": elapsed_ms,
            "raw_output_path": parsed.parser.raw_output_path,
            "table_count": len(remote_tables),
            "tables_with_row_shape_issues": table_row_shape_issues,
            "warning_codes": sorted(
                {
                    warning.code
                    for page in parsed.pages
                    for warning in page.warnings
                }
            ),
            "warning_policy": (
                "保留 MinerU 输出与适配器检测到的表格结构 warning；"
                "warning 表示需要复核，不等同于解析失败。"
            ),
        },
        "warnings": warnings,
        "ground_truth_trace": {
            "summary": trace_summary,
            "requirements": trace,
        },
        "limits": [
            "真实 MinerU v4 服务实际返回 layout.json/content_list.json（MinerU 3.4.4 pipeline），"
            "适配器同时兼容旧 middle_json fixture 与真实 layout 输出。",
            "远程解析结果仅保存于 data/tmp/（忽略目录），不入库。",
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(results, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    args.raw_output.parent.mkdir(parents=True, exist_ok=True)
    args.raw_output.write_text(parsed.model_dump_json(indent=2), encoding="utf-8")
    print(json.dumps({**results["parser"], "remote_summary": results["remote_summary"], "gt": trace_summary}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
