"""P1-01 local pdfplumber regression tests on synthetic fixtures."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.ports import DocumentParserPort
from app.schemas.parsing import WarningItem
from app.services.parsing import (
    DocumentParsingService,
    PdfFileNotFoundError,
    PdfParseError,
    PdfplumberParser,
    bbox_from_mineru,
    bbox_from_points,
)
from app.services.parsing.local_pdfplumber import _TableDraft
from tests.parsing.support import make_request


def test_service_implements_parser_port(clean_pdf: Path) -> None:
    service = DocumentParsingService()
    assert isinstance(service, DocumentParserPort)


def test_clean_pdf_contract_pages_blocks_table_and_bboxes(clean_pdf: Path) -> None:
    request = make_request(clean_pdf, document_id="doc_clean")
    parsed = PdfplumberParser().parse(request)

    assert parsed.document_id == "doc_clean"
    assert parsed.file_name == clean_pdf.name
    assert parsed.page_count == 3
    assert [page.page_number for page in parsed.pages] == [1, 2, 3]
    assert parsed.parser.provider == "pdfplumber"
    assert parsed.parser.mode == "local"
    assert parsed.parser.external_processing_used is False
    assert parsed.parser.raw_output_path is None
    assert parsed.parser.duration_ms is not None and parsed.parser.duration_ms >= 0
    assert parsed.warnings == []

    for page in parsed.pages:
        assert page.needs_ocr is False
        assert page.warnings == []
        assert page.text.strip()
        assert page.blocks
        for block in page.blocks:
            assert block.page_number == page.page_number
            assert block.bbox is not None
            assert block.bbox.origin == "top_left"
            assert block.bbox.unit == "normalized_1000"
            assert 0 <= block.bbox.x0 < block.bbox.x1 <= 1000
            assert 0 <= block.bbox.y0 < block.bbox.y1 <= 1000

    page1 = parsed.pages[0]
    assert any("项目编号：SYN-TENDER-2026-001" in block.text for block in page1.blocks)

    page2 = parsed.pages[1]
    table_blocks = [block for block in page2.blocks if block.block_type == "table"]
    assert len(table_blocks) == 1
    table_block = table_blocks[0]
    assert table_block.table is not None
    assert table_block.table.rows == [
        ["评审因素", "要求", "证明材料", "分值"],
        ["营业执照", "具有独立法人资格", "营业执照副本复印件", "资格性"],
        ["财务状况", "提供近一年财务报告", "财务审计报告复印件", "5分"],
        ["同类业绩", "近三年类似项目业绩", "合同关键页复印件", "10分"],
    ]
    assert table_block.table.warnings == []
    assert table_block.bbox == table_block.table.bbox
    assert table_block.bbox is not None
    assert table_block.bbox.x0 == pytest.approx(42.5 / 595 * 1000, abs=0.002)
    assert table_block.bbox.y0 == pytest.approx(130.0 / 842 * 1000, abs=0.002)
    assert table_block.bbox.x1 == pytest.approx(532.5 / 595 * 1000, abs=0.002)
    assert table_block.bbox.y1 == pytest.approx(290.0 / 842 * 1000, abs=0.002)
    assert "具有独立法人资格" in table_block.text

    page3 = parsed.pages[2]
    assert any(
        "本段位于物理第3页，用于验证原文摘录可以回溯到对应PDF页面" in block.text
        for block in page3.blocks
    )


def test_scanned_and_blank_pages_warn_instead_of_silent_drop(anomaly_pdf: Path) -> None:
    parsed = PdfplumberParser().parse(make_request(anomaly_pdf, document_id="doc_anomaly"))
    scanned, blank, normal = parsed.pages

    assert scanned.needs_ocr is True
    assert scanned.blocks == []
    assert scanned.text == ""
    assert any(w.code == "page_no_text_layer" for w in scanned.warnings)

    assert blank.needs_ocr is True
    assert blank.blocks == []
    assert blank.text == ""
    assert any(w.code == "page_blank" for w in blank.warnings)

    assert normal.needs_ocr is False
    assert normal.text.strip()
    assert normal.blocks
    assert normal.warnings == []

    doc_warning = next(w for w in parsed.warnings if w.code == "pages_need_ocr")
    assert "1, 2" in doc_warning.message


def test_repeated_parse_produces_stable_block_ids(clean_pdf: Path) -> None:
    request = make_request(clean_pdf, document_id="doc_stable")
    first = PdfplumberParser().parse(request)
    second = PdfplumberParser().parse(request)
    first_ids = [block.block_id for page in first.pages for block in page.blocks]
    second_ids = [block.block_id for page in second.pages for block in page.blocks]
    assert first_ids == second_ids
    assert len(first_ids) == len(set(first_ids))
    assert all(block_id.startswith("block_") for block_id in first_ids)
    assert first_ids[0] == "block_0001_0000"


class _FakeTable:
    def __init__(self, rows: list[list[object]], bbox: object = (10.0, 20.0, 180.0, 160.0)):
        self._rows = rows
        self.bbox = bbox

    def extract(self) -> list[list[object]]:
        return self._rows


class _FakePage:
    width = 200.0
    height = 400.0
    images: list[object] = []

    def extract_text(self) -> str:
        return "A B\nC D"

    def extract_text_lines(self) -> list[dict[str, object]]:
        return [
            {
                "text": "A B",
                "x0": 10.0,
                "top": 20.0,
                "x1": 180.0,
                "bottom": 40.0,
            }
        ]

    def find_tables(self) -> list[_FakeTable]:
        return [_FakeTable([["A", None], ["B", "C", "D"]])]


def test_table_warnings_are_preserved_on_block_and_page_metadata() -> None:
    page = PdfplumberParser()._parse_page(_FakePage(), page_index=1)
    table_block = next(block for block in page.blocks if block.block_type == "table")
    assert table_block.table is not None
    assert table_block.table.rows == [["A", ""], ["B", "C", "D"]]
    warning_codes = {warning.code for warning in table_block.warnings}
    assert {"irregular_table_rows", "missing_cells"} <= warning_codes
    assert all(table_block.block_id in warning.block_ids for warning in table_block.warnings)
    page_codes = {warning.code for warning in page.warnings}
    assert {"irregular_table_rows", "missing_cells"} <= page_codes
    assert any(warning.block_ids == [table_block.block_id] for warning in page.warnings)
    missing_warning = next(w for w in table_block.warnings if w.code == "missing_cells")
    assert missing_warning.severity == "info"

    doc_warnings = PdfplumberParser._document_warnings([page])
    assert any(w.code == "table_warnings_present" for w in doc_warnings)


def test_empty_table_warning_is_kept_even_without_block() -> None:
    draft = PdfplumberParser._build_table_draft(
        [],
        table_index=0,
        page_number=1,
        raw_bbox=None,
        page_width=200.0,
        page_height=400.0,
    )
    assert isinstance(draft, _TableDraft)
    assert draft.rows == []
    assert any(spec[0] == "empty_table" for spec in draft.warning_specs)


def test_missing_corrupt_pdf_and_service_denies_unauthorized_scan(
    tmp_path: Path, anomaly_pdf: Path
) -> None:
    missing = tmp_path / "missing.pdf"
    with pytest.raises(PdfFileNotFoundError) as exc_info:
        PdfplumberParser().parse(make_request(missing))
    assert exc_info.value.code == "pdf_not_found"

    bad_pdf = tmp_path / "corrupt.pdf"
    bad_pdf.write_bytes(b"%PDF-1.4\nthis is not a valid pdf body")
    with pytest.raises(PdfParseError) as exc_info:
        PdfplumberParser().parse(make_request(bad_pdf))
    assert exc_info.value.code == "pdf_parse_failed"

    # Unauthorized scanned document must not silently succeed via remote path.
    service = DocumentParsingService()
    with pytest.raises(PermissionError):
        service.parse(make_request(anomaly_pdf, document_id="doc_unauth_scan"))


def test_bbox_normalization_helpers() -> None:
    point_bbox = bbox_from_points([42.5, 130.0, 532.5, 290.0], page_width=595, page_height=842)
    assert point_bbox is not None
    assert point_bbox.model_dump(exclude={"origin", "unit"}) == {
        "x0": 71.429,
        "y0": 154.394,
        "x1": 894.958,
        "y1": 344.418,
    }
    assert bbox_from_points([100, 100, 50, 200], page_width=595, page_height=842) is None
    assert bbox_from_points([10, 20, 30, 40], page_width=0, page_height=842) is None

    normalized = bbox_from_mineru([100, 100, 500, 200])
    assert normalized is not None and normalized.x1 == 500
    converted = bbox_from_mineru(
        [60, 80, 300, 120],
        page_width=600,
        page_height=800,
        unit="point",
    )
    assert converted is not None
    assert converted.model_dump(exclude={"origin", "unit"}) == {
        "x0": 100.0,
        "y0": 100.0,
        "x1": 500.0,
        "y1": 150.0,
    }
    assert bbox_from_mineru([0, 0, 1001, 10], page_width=None, page_height=None) is None
    assert WarningItem(code="x", message="y").severity == "warning"
