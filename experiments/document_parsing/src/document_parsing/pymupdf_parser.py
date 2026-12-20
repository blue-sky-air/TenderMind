from __future__ import annotations

from pathlib import Path
from typing import Any

import pymupdf

from .common import (
    COORDINATE_SYSTEM,
    DocumentParsingError,
    build_document,
    normalize_table,
    page_ocr_warning,
    round_bbox,
    warning,
)

# PyMuPDF 2.1's optional layout analyzer is enabled by default. On the synthetic
# ruled-table fixture it mis-detected the table and, together with
# TEXT_ACCURATE_BBOXES, dropped characters during table extraction. Disabling
# the layout analyzer through pymupdf4llm's public switch restores the classic
# line-based table extractor and correct cell text. See COMPARISON.md.
_LAYOUT_DISABLED = False


def _disable_layout_analyzer() -> None:
    global _LAYOUT_DISABLED
    if _LAYOUT_DISABLED:
        return
    try:
        import pymupdf4llm

        pymupdf4llm.use_layout(False)
        _LAYOUT_DISABLED = True
    except Exception:
        # Older PyMuPDF releases do not bundle pymupdf4llm; their table
        # extractor does not need this switch.
        pass


def _extract_blocks(page: pymupdf.Page) -> list[dict[str, Any]]:
    data = page.get_text("dict", sort=True)
    blocks: list[dict[str, Any]] = []
    block_index = 0
    for raw_block in data.get("blocks", []):
        if raw_block.get("type") != 0:
            continue
        lines: list[dict[str, Any]] = []
        line_texts: list[str] = []
        for raw_line in raw_block.get("lines", []):
            text = "".join(span.get("text", "") for span in raw_line.get("spans", []))
            if not text:
                continue
            lines.append({"bbox": round_bbox(raw_line["bbox"]), "text": text})
            line_texts.append(text)
        text = "\n".join(line_texts).strip()
        if not text:
            continue
        blocks.append(
            {
                "block_index": block_index,
                "bbox": round_bbox(raw_block["bbox"]),
                "text": text,
                "lines": lines,
            }
        )
        block_index += 1
    return blocks


def _extract_tables(page: pymupdf.Page, page_number: int) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    tables: list[dict[str, Any]] = []
    page_warnings: list[dict[str, str]] = []
    try:
        finder = page.find_tables(use_layout=False)
    except Exception as exc:  # pragma: no cover - defensive for malformed pages
        page_warnings.append(
            warning(
                "table_extraction_failed",
                f"PyMuPDF table extraction raised {type(exc).__name__}: {exc}",
            )
        )
        return tables, page_warnings
    if finder is None:
        page_warnings.append(
            warning("table_extraction_failed", "PyMuPDF did not return a table finder result.")
        )
        return tables, page_warnings
    raw_tables = getattr(finder, "tables", []) or []
    for index, table in enumerate(raw_tables):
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
        if getattr(table, "row_count", None) not in (None, len(raw_rows)) or getattr(
            table, "col_count", None
        ) not in (None, normalized["column_count"]):
            normalized["warnings"].append(
                warning(
                    "extractor_shape_mismatch",
                    "Extractor-reported row/column count differed from returned rows.",
                )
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
    _disable_layout_analyzer()

    try:
        doc = pymupdf.open(input_path)
    except Exception as exc:
        raise DocumentParsingError(
            f"cannot open PDF with PyMuPDF ({type(exc).__name__}: {exc})"
        ) from exc

    try:
        if not doc.is_pdf:
            raise DocumentParsingError("input is not a PDF document")
        if doc.needs_pass:
            raise DocumentParsingError("PDF is encrypted and requires a password")
        if doc.page_count == 0:
            raise DocumentParsingError("PDF contains zero pages")

        pages: list[dict[str, Any]] = []
        for page_index in range(doc.page_count):
            page_number = page_index + 1
            page = doc.load_page(page_index)
            text = page.get_text("text", sort=True).strip()
            blocks = _extract_blocks(page)
            tables, page_warnings = _extract_tables(page, page_number)

            images = page.get_images(full=True)
            image_count = len(images)
            needs_ocr = not text
            warnings: list[dict[str, str]] = []
            if needs_ocr:
                warnings.append(
                    page_ocr_warning(has_images=image_count > 0, image_count=image_count)
                )
            warnings.extend(
                item for item in page_warnings if item["code"] == "table_extraction_failed"
            )
            page_warnings_map: list[dict[str, str]] = []
            seen = set()
            for item in warnings:
                key = (item["code"], item["message"])
                if key not in seen:
                    seen.add(key)
                    page_warnings_map.append(item)

            pages.append(
                {
                    "page_number": page_number,
                    "printed_page_number": None,
                    "width": round(float(page.rect.width), 3),
                    "height": round(float(page.rect.height), 3),
                    "text": text,
                    "needs_ocr": needs_ocr,
                    "blocks": blocks,
                    "tables": tables,
                    "warnings": page_warnings_map,
                }
            )
    finally:
        doc.close()

    parser_info = {
        "name": "pymupdf",
        "package": "pymupdf",
        "version": pymupdf.__version__,
        "options": {
            "text_sort": True,
            "layout_analyzer": "disabled" if _LAYOUT_DISABLED else "default",
            "table_extraction": "Page.find_tables(use_layout=False)",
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
