"""Local pdfplumber parser producing the shared ParsedDocument contract.

Ported from EXP-03 with the shared P1-00 schema:
- physical pages are 1-based and contiguous;
- one line-level text block per extracted line plus table blocks;
- bboxes are converted from pdfplumber page points (top-left) to the shared
  ``top_left + normalized_1000`` coordinate system;
- table and anomaly warnings stay on the page/block/document metadata.

Raw output of MinerU is persisted by the remote provider; local parsing does
not need a separate raw file because pdfplumber returns structured Python
objects only.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pdfplumber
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
from app.services.parsing.bbox import bbox_from_points
from app.services.parsing.errors import (
    ParsingError,
    PdfFileNotFoundError,
    PdfParseError,
)


def _dedupe_warnings(warnings: list[WarningItem]) -> list[WarningItem]:
    seen: set[tuple[Any, ...]] = set()
    result: list[WarningItem] = []
    for item in warnings:
        key = (item.code, item.message, item.severity, item.page_number, tuple(item.block_ids))
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def _normalize_cell(cell: Any) -> tuple[str, bool]:
    if cell is None:
        return "", True
    if not isinstance(cell, str):
        cell = str(cell)
    normalized = cell.replace("\r\n", "\n").replace("\r", "\n").strip()
    return normalized, False


@dataclass
class _TableDraft:
    rows: list[list[str]]
    bbox: BBox | None
    warning_specs: list[tuple[str, str, str]] = field(default_factory=list)


@dataclass
class _LineDraft:
    text: str
    bbox: BBox | None


class PdfplumberParser:
    """Local parser implementing ``DocumentParserPort`` for ordinary PDFs."""

    provider_name = "pdfplumber"

    def parse(self, request: ParseDocumentInput) -> ParsedDocument:
        path = Path(request.local_path)
        if not path.is_file():
            raise PdfFileNotFoundError(
                f"input PDF does not exist: {path.name}",
                code="pdf_not_found",
            )
        started = time.perf_counter()
        try:
            with pdfplumber.open(str(path)) as pdf:
                if not pdf.pages:
                    raise PdfParseError("PDF contains zero pages", code="pdf_zero_pages")
                pages = [
                    self._parse_page(page, page_index=index + 1)
                    for index, page in enumerate(pdf.pages)
                ]
        except ParsingError:
            raise
        except Exception as exc:  # pdfminer/pypdf exceptions vary by failure mode
            raise PdfParseError(
                f"cannot parse PDF with pdfplumber ({type(exc).__name__})",
                code="pdf_parse_failed",
            ) from exc

        warnings = self._document_warnings(pages)
        duration_ms = max(0, int(round((time.perf_counter() - started) * 1000)))
        metadata = ParseMetadata(
            provider=self.provider_name,
            version=getattr(pdfplumber, "__version__", "unknown") or "unknown",
            mode="local",
            external_processing_used=False,
            duration_ms=duration_ms,
            raw_output_path=None,
        )
        try:
            return ParsedDocument(
                document_id=request.document.id,
                file_name=request.document.file_name,
                document_role=request.document.document_role,
                material_type=request.document.material_type,
                page_count=len(pages),
                pages=pages,
                parser=metadata,
                warnings=warnings,
            )
        except ValidationError as exc:
            raise PdfParseError(
                "local parser output failed shared contract validation",
                code="pdf_contract_validation_failed",
            ) from exc

    def _parse_page(self, page: Any, *, page_index: int) -> ParsedPage:
        page_number = page_index
        page_warnings: list[WarningItem] = []

        width = self._safe_float(getattr(page, "width", None))
        height = self._safe_float(getattr(page, "height", None))
        if width is None or height is None or width <= 0 or height <= 0:
            width = None
            height = None
            page_warnings.append(
                WarningItem(
                    code="page_geometry_invalid",
                    message=f"Page {page_number} has invalid width/height; bboxes omitted.",
                    severity="error",
                    page_number=page_number,
                )
            )

        try:
            image_count = len(getattr(page, "images", []) or [])
        except Exception:
            image_count = 0

        raw_text = ""
        try:
            raw_text = page.extract_text() or ""
        except Exception as exc:
            page_warnings.append(
                WarningItem(
                    code="page_text_extraction_failed",
                    message=(
                        f"pdfplumber text extraction failed on page {page_number} "
                        f"({type(exc).__name__})"
                    ),
                    severity="error",
                    page_number=page_number,
                )
            )
        page_text = raw_text.strip()

        table_drafts, table_bboxes = self._extract_tables(
            page,
            page_number=page_number,
            page_width=width,
            page_height=height,
            page_warnings=page_warnings,
        )

        line_drafts = self._extract_lines(
            page,
            page_number=page_number,
            page_text=page_text,
            page_width=width,
            page_height=height,
            table_bboxes=table_bboxes,
            page_warnings=page_warnings,
        )

        blocks: list[ParsedBlock] = []
        for draft in line_drafts:
            block_index = len(blocks)
            block_id = self._block_id(page_number, block_index)
            lines = [ParsedLine(text=draft.text, bbox=draft.bbox)] if draft.text.strip() else []
            blocks.append(
                ParsedBlock(
                    block_id=block_id,
                    page_number=page_number,
                    block_type="text",
                    text=draft.text,
                    bbox=draft.bbox,
                    lines=lines,
                    table=None,
                    warnings=[],
                )
            )

        for draft in table_drafts:
            table_text_lines = [
                " | ".join(cell for cell in row)
                for row in draft.rows
                if any(cell.strip() for cell in row)
            ]
            if not table_text_lines:
                # Keep the table warnings on the page even if no block can be emitted.
                for code, message, severity in draft.warning_specs:
                    page_warnings.append(
                        WarningItem(
                            code=code,
                            message=message,
                            severity=severity,
                            page_number=page_number,
                            block_ids=[],
                        )
                    )
                continue
            block_index = len(blocks)
            block_id = self._block_id(page_number, block_index)
            block_warnings = [
                WarningItem(
                    code=code,
                    message=message,
                    severity=severity,
                    page_number=page_number,
                    block_ids=[block_id],
                )
                for code, message, severity in draft.warning_specs
            ]
            page_warnings.extend(block_warnings)
            table = ParsedTable(
                rows=draft.rows,
                bbox=draft.bbox,
                warnings=block_warnings,
            )
            blocks.append(
                ParsedBlock(
                    block_id=block_id,
                    page_number=page_number,
                    block_type="table",
                    text="\n".join(table_text_lines),
                    bbox=draft.bbox,
                    lines=[],
                    table=table,
                    warnings=block_warnings,
                )
            )

        has_text = bool(page_text) or any(block.text.strip() for block in blocks)
        needs_ocr = False
        if not has_text:
            needs_ocr = True
            if image_count > 0:
                page_warnings.append(
                    WarningItem(
                        code="page_no_text_layer",
                        message=(
                            f"Page {page_number} has no extractable text layer but contains "
                            f"{image_count} image(s); likely scanned and requires remote parsing."
                        ),
                        severity="warning",
                        page_number=page_number,
                    )
                )
            else:
                page_warnings.append(
                    WarningItem(
                        code="page_blank",
                        message=(
                            f"Page {page_number} has no extractable text and no images; "
                            "page may be blank and requires manual review."
                        ),
                        severity="warning",
                        page_number=page_number,
                    )
                )

        return ParsedPage(
            page_number=page_number,
            printed_page_number=None,
            text=page_text,
            needs_ocr=needs_ocr,
            blocks=blocks,
            warnings=_dedupe_warnings(page_warnings),
        )

    def _extract_lines(
        self,
        page: Any,
        *,
        page_number: int,
        page_text: str,
        page_width: float | None,
        page_height: float | None,
        table_bboxes: list[tuple[float, float, float, float]],
        page_warnings: list[WarningItem],
    ) -> list[_LineDraft]:
        raw_lines: list[Any] = []
        line_error: Exception | None = None
        try:
            raw_lines = page.extract_text_lines() or []
        except Exception as exc:  # pragma: no cover - defensive for malformed pages
            line_error = exc

        drafts: list[_LineDraft] = []
        for line in raw_lines:
            if not isinstance(line, dict):
                continue
            text = str(line.get("text") or "").strip()
            if not text:
                continue
            raw_bbox = [
                line.get("x0"),
                line.get("top"),
                line.get("x1"),
                line.get("bottom"),
            ]
            if all(
                isinstance(value, (int, float)) and not isinstance(value, bool)
                for value in raw_bbox
            ) and all(math.isfinite(float(value)) for value in raw_bbox):
                numeric_bbox = tuple(float(value) for value in raw_bbox)
                if self._bbox_center_inside_any(numeric_bbox, table_bboxes):
                    continue
                bbox = (
                    bbox_from_points(
                        numeric_bbox,
                        page_width=page_width,
                        page_height=page_height,
                    )
                    if page_width is not None and page_height is not None
                    else None
                )
            else:
                bbox = None
            drafts.append(_LineDraft(text=text, bbox=bbox))

        if line_error is not None:
            page_warnings.append(
                WarningItem(
                    code="text_line_extraction_failed",
                    message=(
                        f"pdfplumber line extraction failed on page {page_number} "
                        f"({type(line_error).__name__}); using page text fallback."
                    ),
                    severity="error",
                    page_number=page_number,
                )
            )
            drafts = []
        elif not drafts and not raw_lines and page_text:
            page_warnings.append(
                WarningItem(
                    code="line_bbox_unavailable",
                    message=(
                        f"Page {page_number} has text but no line bboxes were returned; "
                        "line bboxes were left null."
                    ),
                    severity="info",
                    page_number=page_number,
                )
            )

        if not drafts and page_text and (line_error is not None or not raw_lines):
            for line_text in page_text.splitlines():
                stripped = line_text.strip()
                if stripped:
                    drafts.append(_LineDraft(text=stripped, bbox=None))
        return drafts

    def _extract_tables(
        self,
        page: Any,
        *,
        page_number: int,
        page_width: float | None,
        page_height: float | None,
        page_warnings: list[WarningItem],
    ) -> tuple[list[_TableDraft], list[tuple[float, float, float, float]]]:
        drafts: list[_TableDraft] = []
        raw_bboxes: list[tuple[float, float, float, float]] = []
        try:
            found_tables = page.find_tables() or []
        except Exception as exc:
            page_warnings.append(
                WarningItem(
                    code="table_extraction_failed",
                    message=(
                        f"pdfplumber table extraction failed on page {page_number} "
                        f"({type(exc).__name__})"
                    ),
                    severity="error",
                    page_number=page_number,
                )
            )
            return drafts, raw_bboxes

        for table_index, table in enumerate(found_tables):
            try:
                raw_rows = table.extract() or []
                raw_bbox = getattr(table, "bbox", None)
            except Exception as exc:
                page_warnings.append(
                    WarningItem(
                        code="table_extraction_failed",
                        message=(
                            f"Table {table_index} on page {page_number} extraction failed "
                            f"({type(exc).__name__})"
                        ),
                        severity="error",
                        page_number=page_number,
                    )
                )
                continue

            draft = self._build_table_draft(
                raw_rows,
                table_index=table_index,
                page_number=page_number,
                raw_bbox=raw_bbox,
                page_width=page_width,
                page_height=page_height,
            )
            if raw_bbox is not None:
                try:
                    raw_values = [float(value) for value in raw_bbox]
                except (TypeError, ValueError):
                    raw_values = []
                if len(raw_values) == 4:
                    raw_bboxes.append((raw_values[0], raw_values[1], raw_values[2], raw_values[3]))
            drafts.append(draft)
        return drafts, raw_bboxes

    @staticmethod
    def _build_table_draft(
        raw_rows: list[list[Any]],
        *,
        table_index: int,
        page_number: int,
        raw_bbox: Any,
        page_width: float | None,
        page_height: float | None,
    ) -> _TableDraft:
        rows: list[list[str]] = []
        missing_cells = 0
        for raw_row in raw_rows:
            row: list[str] = []
            for raw_cell in raw_row:
                cell, was_none = _normalize_cell(raw_cell)
                if was_none:
                    missing_cells += 1
                row.append(cell)
            rows.append(row)

        warning_specs: list[tuple[str, str, str]] = []
        row_count = len(rows)
        column_count = max((len(row) for row in rows), default=0)
        if row_count == 0 or column_count == 0:
            warning_specs.append(
                (
                    "empty_table",
                    f"Table {table_index} on page {page_number} returned an empty row/column list.",
                    "warning",
                )
            )
        if any(len(row) != column_count for row in rows):
            warning_specs.append(
                (
                    "irregular_table_rows",
                    f"Table {table_index} on page {page_number} has rows with different cell "
                    "counts; merged or irregular cells may be present.",
                    "warning",
                )
            )
        if missing_cells:
            warning_specs.append(
                (
                    "missing_cells",
                    f"Table {table_index} on page {page_number} had {missing_cells} unresolved "
                    "cell(s) stored as empty strings; verify structure (not necessarily an error).",
                    "info",
                )
            )

        bbox: BBox | None = None
        if raw_bbox is not None:
            try:
                raw_values = list(raw_bbox)
            except TypeError:
                raw_values = []
            if len(raw_values) == 4 and page_width is not None and page_height is not None:
                bbox = bbox_from_points(
                    raw_values,
                    page_width=page_width,
                    page_height=page_height,
                )
            if bbox is None:
                warning_specs.append(
                    (
                        "table_bbox_unusable",
                        f"Table {table_index} on page {page_number} had unusable raw bbox; "
                        "table bbox was left null.",
                        "warning",
                    )
                )
        return _TableDraft(rows=rows, bbox=bbox, warning_specs=warning_specs)

    @staticmethod
    def _bbox_center_inside_any(
        raw_bbox: tuple[float, float, float, float],
        table_bboxes: list[tuple[float, float, float, float]],
    ) -> bool:
        x0, y0, x1, y1 = raw_bbox
        center_x = (x0 + x1) / 2.0
        center_y = (y0 + y1) / 2.0
        return any(
            tx0 <= center_x <= tx1 and ty0 <= center_y <= ty1 for tx0, ty0, tx1, ty1 in table_bboxes
        )

    @staticmethod
    def _block_id(page_number: int, block_index: int) -> str:
        return f"block_{page_number:04d}_{block_index:04d}"

    @staticmethod
    def _safe_float(value: Any) -> float | None:
        if isinstance(value, bool):
            return None
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        return number if math.isfinite(number) else None

    @staticmethod
    def _document_warnings(pages: list[ParsedPage]) -> list[WarningItem]:
        warnings: list[WarningItem] = []
        ocr_pages = [page.page_number for page in pages if page.needs_ocr]
        if ocr_pages:
            warnings.append(
                WarningItem(
                    code="pages_need_ocr",
                    message=(
                        "Pages with no extractable text layer (1-based physical page numbers): "
                        + ", ".join(str(number) for number in ocr_pages)
                    ),
                    severity="warning",
                )
            )
        table_warning_pages: list[int] = []
        table_warning_count = 0
        for page in pages:
            count = sum(
                1
                for warning in page.warnings
                if warning.code
                in {
                    "empty_table",
                    "irregular_table_rows",
                    "missing_cells",
                    "table_bbox_unusable",
                    "table_extraction_failed",
                }
            )
            if count:
                table_warning_pages.append(page.page_number)
                table_warning_count += count
        if table_warning_count:
            warnings.append(
                WarningItem(
                    code="table_warnings_present",
                    message=(
                        f"{table_warning_count} table warning(s) on page(s): "
                        + ", ".join(str(number) for number in table_warning_pages)
                        + "; structural warnings are not one-to-one parse errors and require "
                        "review before automated conclusions."
                    ),
                    severity="warning",
                )
            )
        return warnings
