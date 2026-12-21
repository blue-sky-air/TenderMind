"""Adapter converting MinerU middle JSON into the shared ParsedDocument contract.

MinerU uses 0-based ``page_idx`` and its own raw bbox metadata. This module is
the only place where those values are translated to 1-based physical page
numbers and shared ``top_left + normalized_1000`` bboxes.
"""

from __future__ import annotations

import math
from html.parser import HTMLParser
from typing import Any

from pydantic import ValidationError

from app.ports import ParseDocumentInput
from app.schemas.evidence import BBox
from app.schemas.parsing import (
    ParsedBlock,
    ParsedDocument,
    ParsedLine,
    ParsedPage,
    ParsedTable,
    ParseMetadata,
    WarningItem,
)
from app.services.parsing.bbox import bbox_from_mineru
from app.services.parsing.errors import MinerUResponseError


class _HTMLTableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[list[str]] = []
        self._current_row: list[str] | None = None
        self._current_cell: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        name = tag.lower()
        if name == "tr":
            self._current_row = []
        elif name in {"td", "th"} and self._current_row is not None:
            self._current_cell = []
        elif name == "br" and self._current_cell is not None:
            self._current_cell.append("\n")

    def handle_endtag(self, tag: str) -> None:
        name = tag.lower()
        if (
            name in {"td", "th"}
            and self._current_row is not None
            and self._current_cell is not None
        ):
            text = "".join(self._current_cell).replace("\xa0", " ").strip()
            self._current_row.append(text)
            self._current_cell = None
        elif name == "tr" and self._current_row is not None:
            if self._current_row:
                self.rows.append(self._current_row)
            self._current_row = None

    def handle_data(self, data: str) -> None:
        if self._current_cell is not None:
            self._current_cell.append(data)


def parse_html_table(html: str) -> list[list[str]]:
    parser = _HTMLTableParser()
    try:
        parser.feed(html)
        parser.close()
    except Exception:
        return []
    return parser.rows


def _finite_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and number > 0 else None


def _page_dimensions(
    raw_page: dict[str, Any],
    layout_pages: dict[int, dict[str, Any]],
    page_idx: int,
) -> tuple[float | None, float | None]:
    width = _finite_float(raw_page.get("width"))
    height = _finite_float(raw_page.get("height"))
    if width is None:
        width = _finite_float(raw_page.get("width_pt"))
    if height is None:
        height = _finite_float(raw_page.get("height_pt"))
    size = raw_page.get("page_size")
    if (width is None or height is None) and isinstance(size, list) and len(size) == 2:
        width = width or _finite_float(size[0])
        height = height or _finite_float(size[1])
    layout = layout_pages.get(page_idx)
    if isinstance(layout, dict):
        if width is None:
            width = _finite_float(layout.get("width_pt") or layout.get("width"))
        if height is None:
            height = _finite_float(layout.get("height_pt") or layout.get("height"))
    return width, height


def _collect_text(value: Any, parts: list[str]) -> None:
    if isinstance(value, str):
        parts.append(value)
    elif isinstance(value, list):
        for item in value:
            _collect_text(item, parts)
    elif isinstance(value, dict):
        if "content" in value:
            _collect_text(value["content"], parts)
        elif "text" in value:
            _collect_text(value["text"], parts)
        elif "spans" in value:
            _collect_text(value["spans"], parts)


def _block_text(raw_block: dict[str, Any]) -> str:
    parts: list[str] = []
    for key in ("text", "content"):
        if key in raw_block:
            _collect_text(raw_block[key], parts)
    if not parts and isinstance(raw_block.get("lines"), list):
        line_texts: list[str] = []
        for line in raw_block["lines"]:
            line_parts: list[str] = []
            _collect_text(line, line_parts)
            text = "".join(line_parts).strip()
            if text:
                line_texts.append(text)
        return "\n".join(line_texts).strip()
    return "".join(parts).strip()


def _normalize_rows(rows: Any) -> list[list[str]]:
    if not isinstance(rows, list):
        return []
    normalized: list[list[str]] = []
    for row in rows:
        if not isinstance(row, list):
            return []
        normalized.append(
            [
                (cell if isinstance(cell, str) else "" if cell is None else str(cell)).strip()
                for cell in row
            ]
        )
    return normalized


def _table_rows(raw_block: dict[str, Any]) -> list[list[str]]:
    raw_table = raw_block.get("table")
    if isinstance(raw_table, dict) and "rows" in raw_table:
        rows = _normalize_rows(raw_table["rows"])
        if rows:
            return rows
    if "rows" in raw_block:
        rows = _normalize_rows(raw_block["rows"])
        if rows:
            return rows
    content = raw_block.get("content")
    if isinstance(content, str) and "<table" in content.lower():
        rows = parse_html_table(content)
        if rows:
            return rows
    text = _block_text(raw_block)
    if "<table" in text.lower():
        return parse_html_table(text)
    return []


def _block_type(raw_type: str) -> str:
    lowered = raw_type.strip().lower()
    if lowered in {"title", "heading", "section_header"}:
        return "heading"
    if lowered in {"list", "list_item"}:
        return "list"
    if lowered in {"table", "table_body"}:
        return "table"
    if lowered in {"text", "paragraph"}:
        return "text"
    return "other"


def _lines_from_block(
    raw_block: dict[str, Any],
    *,
    page_width: float | None,
    page_height: float | None,
    unit: str | None,
) -> list[ParsedLine]:
    raw_lines = raw_block.get("lines")
    if not isinstance(raw_lines, list):
        return []
    result: list[ParsedLine] = []
    for raw_line in raw_lines:
        if not isinstance(raw_line, dict):
            continue
        parts: list[str] = []
        _collect_text(raw_line, parts)
        text = "".join(parts).strip()
        if not text:
            continue
        bbox = bbox_from_mineru(
            raw_line.get("bbox"),
            page_width=page_width,
            page_height=page_height,
            unit=raw_line.get("bbox_unit") or unit,
        )
        result.append(ParsedLine(text=text, bbox=bbox))
    return result


def _parser_version(payload: dict[str, Any]) -> str:
    metadata = payload.get("metadata")
    if isinstance(metadata, dict):
        producer = metadata.get("producer")
        if isinstance(producer, dict):
            version = producer.get("version")
            if isinstance(version, str) and version.strip():
                return version.strip()
    version = payload.get("version")
    if isinstance(version, str) and version.strip():
        return version.strip()
    return "remote"


def convert_mineru_payload(
    payload: dict[str, Any],
    *,
    request: ParseDocumentInput,
    raw_output_path: str | None = None,
    duration_ms: int | None = None,
    expected_page_count: int | None = None,
) -> ParsedDocument:
    """Validate and convert a MinerU middle JSON payload.

    Raises ``MinerUResponseError`` on missing/duplicate/non-contiguous pages,
    incomplete page JSON, or contract validation failures. Failures never
    silently produce a partial success object.
    """

    if not isinstance(payload, dict):
        raise MinerUResponseError(
            "MinerU payload must be a JSON object",
            code="mineru_invalid_json",
        )
    raw_pages = payload.get("pages")
    if not isinstance(raw_pages, list) or not raw_pages:
        raise MinerUResponseError(
            "MinerU payload is missing a non-empty pages list",
            code="mineru_missing_pages",
        )

    page_items: list[tuple[int, dict[str, Any]]] = []
    seen_indices: set[int] = set()
    for item in raw_pages:
        if not isinstance(item, dict):
            raise MinerUResponseError(
                "MinerU page entry must be an object",
                code="mineru_invalid_page",
            )
        page_idx = item.get("page_idx")
        if isinstance(page_idx, bool) or not isinstance(page_idx, int) or page_idx < 0:
            raise MinerUResponseError(
                "MinerU page entry has an invalid page_idx",
                code="mineru_invalid_page_index",
            )
        if page_idx in seen_indices:
            raise MinerUResponseError(
                f"MinerU payload contains duplicate page_idx {page_idx}",
                code="mineru_duplicate_page",
            )
        seen_indices.add(page_idx)
        page_items.append((page_idx, item))

    page_items.sort(key=lambda pair: pair[0])
    actual_indices = [page_idx for page_idx, _ in page_items]
    expected_indices = list(range(len(page_items)))
    if actual_indices != expected_indices:
        missing = sorted(set(expected_indices) - set(actual_indices))
        raise MinerUResponseError(
            "MinerU pages are not contiguous from 0-based page_idx: "
            f"expected 0..{len(page_items) - 1}, got {actual_indices}; missing={missing}",
            code="mineru_page_gap",
            details={"missing_page_indices": missing},
        )
    if expected_page_count is not None and len(page_items) != expected_page_count:
        raise MinerUResponseError(
            f"MinerU returned {len(page_items)} page(s), expected {expected_page_count}",
            code="mineru_page_count_mismatch",
            details={"expected": expected_page_count, "actual": len(page_items)},
        )

    layout_pages: dict[int, dict[str, Any]] = {}
    extensions = payload.get("extensions")
    if isinstance(extensions, dict):
        layout = extensions.get("docvortex_layout")
        if isinstance(layout, dict) and isinstance(layout.get("pages"), list):
            for layout_page in layout["pages"]:
                if isinstance(layout_page, dict) and isinstance(layout_page.get("page_idx"), int):
                    layout_pages[int(layout_page["page_idx"])] = layout_page

    parsed_pages: list[ParsedPage] = []
    for page_idx, raw_page in page_items:
        page_number = page_idx + 1
        width, height = _page_dimensions(raw_page, layout_pages, page_idx)
        page_unit = raw_page.get("bbox_unit") or raw_page.get("coordinate_unit")
        if not isinstance(page_unit, str):
            page_unit = None
        raw_blocks = raw_page.get("blocks")
        if not isinstance(raw_blocks, list):
            raise MinerUResponseError(
                f"MinerU page_idx {page_idx} is missing a blocks list",
                code="mineru_incomplete_page",
                details={"page_idx": page_idx},
            )

        blocks: list[ParsedBlock] = []
        page_warnings: list[WarningItem] = []
        for raw_block in raw_blocks:
            if not isinstance(raw_block, dict):
                raise MinerUResponseError(
                    f"MinerU page_idx {page_idx} contains a non-object block",
                    code="mineru_invalid_block",
                )
            raw_type = str(raw_block.get("type") or "text")
            mapped_type = _block_type(raw_type)
            warning_specs: list[tuple[str, str, str]] = []
            raw_bbox = raw_block.get("bbox")
            unit_value = raw_block.get("bbox_unit") or raw_block.get("coordinate_unit")
            bbox_unit = unit_value if isinstance(unit_value, str) else page_unit
            bbox: BBox | None = None
            if raw_bbox is not None:
                bbox = bbox_from_mineru(
                    raw_bbox,
                    page_width=width,
                    page_height=height,
                    unit=bbox_unit,
                )
                if bbox is None:
                    warning_specs.append(
                        (
                            "bbox_unusable",
                            f"MinerU block on page {page_number} had unusable bbox; "
                            "bbox was left null.",
                            "warning",
                        )
                    )

            if mapped_type == "table":
                rows = _table_rows(raw_block)
                table_text = _block_text(raw_block)
                if rows:
                    block_text = "\n".join(" | ".join(row) for row in rows)
                    column_count = max(len(row) for row in rows)
                    if any(len(row) != column_count for row in rows):
                        warning_specs.append(
                            (
                                "irregular_table_rows",
                                f"MinerU table block on page {page_number} has rows with "
                                "different cell counts; merged or irregular cells may be present.",
                                "warning",
                            )
                        )
                    missing_cells = sum(1 for row in rows for cell in row if not cell.strip())
                    if missing_cells:
                        warning_specs.append(
                            (
                                "missing_cells",
                                f"MinerU table block on page {page_number} had {missing_cells} "
                                "empty cell(s); verify table structure (not necessarily an error).",
                                "info",
                            )
                        )
                else:
                    block_text = table_text
                    warning_specs.append(
                        (
                            "remote_table_unstructured",
                            f"MinerU table block on page {page_number} had no parseable rows; "
                            "retained available text with a review warning.",
                            "warning",
                        )
                    )
            else:
                rows = []
                block_text = _block_text(raw_block)

            if not block_text.strip():
                if warning_specs:
                    for code, message, severity in warning_specs:
                        page_warnings.append(
                            WarningItem(
                                code=code,
                                message=message,
                                severity=severity,
                                page_number=page_number,
                            )
                        )
                continue

            block_id = f"block_{page_number:04d}_{len(blocks):04d}"
            block_warnings = [
                WarningItem(
                    code=code,
                    message=message,
                    severity=severity,
                    page_number=page_number,
                    block_ids=[block_id],
                )
                for code, message, severity in warning_specs
            ]
            page_warnings.extend(block_warnings)
            lines = _lines_from_block(
                raw_block,
                page_width=width,
                page_height=height,
                unit=bbox_unit,
            )
            table = (
                ParsedTable(rows=rows, bbox=bbox, warnings=block_warnings)
                if mapped_type == "table"
                else None
            )
            blocks.append(
                ParsedBlock(
                    block_id=block_id,
                    page_number=page_number,
                    block_type=mapped_type,  # type: ignore[arg-type]
                    text=block_text,
                    bbox=bbox,
                    lines=lines,
                    table=table,
                    warnings=block_warnings,
                )
            )

        page_text = "\n".join(block.text for block in blocks)
        needs_ocr = bool(raw_page.get("needs_ocr", False))
        if not page_text:
            needs_ocr = True
            page_warnings.append(
                WarningItem(
                    code="remote_page_empty",
                    message=(
                        f"MinerU returned no text blocks for page {page_number}; "
                        "page kept as empty and requires manual review/OCR check."
                    ),
                    severity="warning",
                    page_number=page_number,
                )
            )
        parsed_pages.append(
            ParsedPage(
                page_number=page_number,
                printed_page_number=None,
                text=page_text,
                needs_ocr=needs_ocr,
                blocks=blocks,
                warnings=page_warnings,
            )
        )

    document_warnings: list[WarningItem] = []
    ocr_pages = [page.page_number for page in parsed_pages if page.needs_ocr]
    if ocr_pages:
        document_warnings.append(
            WarningItem(
                code="pages_need_ocr",
                message=(
                    "Pages with no text/flagged by MinerU (1-based physical page numbers): "
                    + ", ".join(str(number) for number in ocr_pages)
                ),
                severity="warning",
            )
        )
    table_warning_count = sum(
        1
        for page in parsed_pages
        for warning in page.warnings
        if warning.code in {"remote_table_unstructured", "irregular_table_rows", "missing_cells"}
    )
    if table_warning_count:
        document_warnings.append(
            WarningItem(
                code="table_warnings_present",
                message=(
                    f"MinerU output contains {table_warning_count} table warning(s); "
                    "affected conclusions require human review."
                ),
                severity="warning",
            )
        )

    metadata = ParseMetadata(
        provider="mineru",
        version=_parser_version(payload),
        mode="remote",
        external_processing_used=True,
        duration_ms=duration_ms,
        raw_output_path=raw_output_path,
    )
    try:
        return ParsedDocument(
            document_id=request.document.id,
            file_name=request.document.file_name,
            document_role=request.document.document_role,
            material_type=request.document.material_type,
            page_count=len(parsed_pages),
            pages=parsed_pages,
            parser=metadata,
            warnings=document_warnings,
        )
    except ValidationError as exc:
        raise MinerUResponseError(
            "MinerU output failed shared ParsedDocument contract validation",
            code="mineru_contract_validation_failed",
        ) from exc
