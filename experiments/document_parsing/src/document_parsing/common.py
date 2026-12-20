from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "0.1"

COORDINATE_SYSTEM = {
    "origin": "top-left",
    "y_axis": "down",
    "unit": "point (1/72 inch)",
    "bbox_order": ["x0", "y0", "x1", "y1"],
}


class DocumentParsingError(RuntimeError):
    """Raised when an input cannot be opened or parsed as a PDF."""


def warning(code: str, message: str) -> dict[str, str]:
    """Return a stable warning object used at page, table and document level."""
    return {"code": code, "message": message}


def round_bbox(values: Any, digits: int = 3) -> list[float]:
    return [round(float(v), digits) for v in values]


def normalize_cell(cell: Any) -> str | None:
    if cell is None:
        return None
    if not isinstance(cell, str):
        cell = str(cell)
    cell = cell.replace("\r\n", "\n").replace("\r", "\n").strip()
    return cell


def normalize_table(
    raw_rows: list[list[Any]],
    *,
    page_number: int,
    table_index: int,
    bbox: Any | None,
) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """Convert extractor rows into the stable table contract plus warnings."""
    table_warnings: list[dict[str, str]] = []
    rows: list[list[str | None]] = []
    for raw_row in raw_rows:
        row = [normalize_cell(cell) for cell in raw_row]
        rows.append(row)

    row_count = len(rows)
    column_count = max((len(row) for row in rows), default=0)
    if row_count == 0 or column_count == 0:
        table_warnings.append(
            warning("empty_table", "Table extractor returned an empty row or column list.")
        )
    if any(len(row) != column_count for row in rows):
        table_warnings.append(
            warning(
                "irregular_table_rows",
                "Extracted rows have different cell counts; structure may include merged cells.",
            )
        )
    if any(cell is None for row in rows for cell in row):
        table_warnings.append(
            warning(
                "missing_cells",
                "One or more cells could not be extracted and are stored as null.",
            )
        )

    table: dict[str, Any] = {
        "page_number": page_number,
        "table_index": table_index,
        "row_count": row_count,
        "column_count": column_count,
        "rows": rows,
        "warnings": table_warnings,
    }
    if bbox is not None:
        table["bbox"] = round_bbox(bbox)
    return table, table_warnings


def page_ocr_warning(*, has_images: bool, image_count: int) -> dict[str, str]:
    if has_images:
        return warning(
            "needs_ocr",
            f"No extractable text found, but the page contains {image_count} image(s); "
            "likely a scanned page that needs OCR.",
        )
    return warning(
        "needs_ocr",
        "No extractable text found and no images detected; the page may be blank. "
        "Verify the source before running OCR.",
    )


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_document(
    *,
    input_path: Path,
    document_id: str,
    document_type: str,
    pages: list[dict[str, Any]],
    parser_info: dict[str, Any],
) -> dict[str, Any]:
    top_warnings: list[dict[str, str]] = []
    ocr_pages = [page["page_number"] for page in pages if page.get("needs_ocr")]
    if ocr_pages:
        top_warnings.append(
            warning(
                "pages_need_ocr",
                "Pages with no extractable text (1-based physical page numbers): "
                + ", ".join(str(number) for number in ocr_pages),
            )
        )
    for page in pages:
        table_warnings = sum(len(table.get("warnings", [])) for table in page["tables"])
        if table_warnings:
            top_warnings.append(
                warning(
                    "table_warnings_present",
                    f"Page {page['page_number']} has {table_warnings} table extraction warning(s).",
                )
            )

    return {
        "schema_version": SCHEMA_VERSION,
        "document_id": document_id,
        "file_name": input_path.name,
        "document_type": document_type,
        "page_count": len(pages),
        "source": {
            "sha256": sha256_file(input_path),
            "size_bytes": input_path.stat().st_size,
        },
        "pages": pages,
        "parser": parser_info,
        "warnings": top_warnings,
    }


def write_json_atomic(output_path: Path, payload: dict[str, Any]) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{output_path.name}.", suffix=".tmp", dir=str(output_path.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(serialized)
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, output_path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except FileNotFoundError:
            pass
        raise
