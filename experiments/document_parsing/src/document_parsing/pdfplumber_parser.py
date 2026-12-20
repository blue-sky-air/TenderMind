from __future__ import annotations

from pathlib import Path
from typing import Any

import pdfplumber

from .common import (
    COORDINATE_SYSTEM,
    DocumentParsingError,
    build_document,
    normalize_table,
    page_ocr_warning,
    round_bbox,
    warning,
)


def _extract_blocks(page: pdfplumber.page.Page) -> list[dict[str, Any]]:
    """Use pdfplumber text lines as block-level units.

    pdfplumber does not expose paragraph layout blocks. `extract_text_lines`
    returns lines with bounding boxes; we keep one line per block and do not
    invent paragraph boundaries.
    """
    blocks: list[dict[str, Any]] = []
    try:
        lines = page.extract_text_lines() or []
    except Exception:
        return blocks
    for index, line in enumerate(lines):
        text = (line.get("text") or "").strip()
        if not text:
            continue
        bbox = [line["x0"], line["top"], line["x1"], line["bottom"]]
        blocks.append(
            {
                "block_index": index,
                "bbox": round_bbox(bbox),
                "text": text,
                "lines": [{"bbox": round_bbox(bbox), "text": text}],
            }
        )
    return blocks


def _extract_tables(page: pdfplumber.page.Page, page_number: int) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    tables: list[dict[str, Any]] = []
    page_warnings: list[dict[str, str]] = []
    try:
        finder_tables = page.find_tables() or []
    except Exception as exc:  # pragma: no cover - defensive for malformed pages
        page_warnings.append(
            warning(
                "table_extraction_failed",
                f"pdfplumber table extraction raised {type(exc).__name__}: {exc}",
            )
        )
        return tables, page_warnings
    for index, table in enumerate(finder_tables):
        try:
            raw_rows = table.extract() or []
            bbox = getattr(table, "bbox", None)
        except Exception as exc:
            page_warnings.append(
                warning(
                    "table_extraction_failed",
                    f"Table {index} on page {page_number} raised "
                    f"{type(exc).__name__}: {exc}",
                )
            )
            continue
        normalized, table_warnings = normalize_table(
            raw_rows,
            page_number=page_number,
            table_index=index,
            bbox=bbox,
        )
        tables.append(normalized)
        page_warnings.extend(table_warnings)
    return tables, page_warnings


def parse_pdf(
    input_path: Path,
    *,
    document_id: str,
    document_type: str = "tender_document",
) -> dict[str, Any]:
    if not input_path.is_file():
        raise DocumentParsingError(f"input PDF does not exist: {input_path}")

    pages: list[dict[str, Any]] = []
    try:
        with pdfplumber.open(str(input_path)) as pdf:
            if not pdf.pages:
                raise DocumentParsingError("PDF contains zero pages")
            for page_index, page in enumerate(pdf.pages):
                page_number = page_index + 1
                text = (page.extract_text() or "").strip()
                blocks = _extract_blocks(page)
                tables, page_warnings = _extract_tables(page, page_number)

                image_count = len(getattr(page, "images", []) or [])
                needs_ocr = not text
                warnings: list[dict[str, str]] = []
                if needs_ocr:
                    warnings.append(
                        page_ocr_warning(has_images=image_count > 0, image_count=image_count)
                    )
                warnings.extend(
                    item
                    for item in page_warnings
                    if item["code"] == "table_extraction_failed"
                )
                deduped: list[dict[str, str]] = []
                seen = set()
                for item in warnings:
                    key = (item["code"], item["message"])
                    if key not in seen:
                        seen.add(key)
                        deduped.append(item)

                pages.append(
                    {
                        "page_number": page_number,
                        "printed_page_number": None,
                        "width": round(float(page.width), 3),
                        "height": round(float(page.height), 3),
                        "text": text,
                        "needs_ocr": needs_ocr,
                        "blocks": blocks,
                        "tables": tables,
                        "warnings": deduped,
                    }
                )
    except DocumentParsingError:
        raise
    except Exception as exc:
        raise DocumentParsingError(
            f"cannot parse PDF with pdfplumber ({type(exc).__name__}: {exc})"
        ) from exc

    parser_info = {
        "name": "pdfplumber",
        "package": "pdfplumber",
        "version": pdfplumber.__version__,
        "options": {
            "text_extraction": "Page.extract_text()",
            "blocks": "Page.extract_text_lines() as line-level blocks",
            "table_extraction": "Page.find_tables().extract()",
        },
        "coordinate_system": COORDINATE_SYSTEM,
    }
    return build_document(
        input_path=input_path,
        document_id=document_id,
        document_type=document_type,
        pages=pages,
        parser_info=parser_info,
    )
