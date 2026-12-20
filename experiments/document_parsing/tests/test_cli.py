from __future__ import annotations

import json
import random
import re
from pathlib import Path

import pymupdf
import pytest

from conftest import run_cli


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def strip_ws(value: str) -> str:
    return re.sub(r"\s+", "", value)


@pytest.mark.parametrize("parser_name", ["pymupdf", "pdfplumber"])
def test_cli_parses_clean_pdf_and_writes_valid_contract(
    clean_pdf: Path, tmp_path: Path, parser_name: str
) -> None:
    output_dir = tmp_path / parser_name
    result = run_cli(
        str(clean_pdf),
        str(output_dir),
        "--parser",
        parser_name,
        "--document-id",
        "doc_demo_001",
    )
    assert result.returncode == 0, result.stderr
    output_path = output_dir / "synthetic_tender_clean.json"
    assert output_path.is_file()

    payload = load_json(output_path)
    source_doc = pymupdf.open(clean_pdf)
    try:
        source_page_count = source_doc.page_count
        assert payload["page_count"] == source_page_count == 3
        assert len(payload["pages"]) == source_page_count
    finally:
        source_doc.close()

    assert payload["schema_version"] == "0.1"
    assert payload["document_id"] == "doc_demo_001"
    assert payload["file_name"] == clean_pdf.name
    assert payload["document_type"] == "tender_document"
    assert payload["parser"]["name"] == parser_name
    assert payload["parser"]["version"]
    assert payload["parser"]["coordinate_system"]["origin"] == "top-left"
    assert payload["parser"]["coordinate_system"]["unit"].startswith("point")
    assert payload["warnings"] == []
    assert isinstance(payload["source"]["sha256"], str)
    assert len(payload["source"]["sha256"]) == 64

    assert [page["page_number"] for page in payload["pages"]] == [1, 2, 3]
    for page in payload["pages"]:
        assert page["needs_ocr"] is False
        assert page["text"].strip()
        assert isinstance(page["blocks"], list) and page["blocks"]
        assert isinstance(page["tables"], list)
        assert page["warnings"] == []
        assert page["width"] == 595.0
        assert page["height"] == 842.0
        for block in page["blocks"]:
            assert len(block["bbox"]) == 4
            assert block["text"]
            assert block["lines"]


@pytest.mark.parametrize("parser_name", ["pymupdf", "pdfplumber"])
def test_original_text_snippets_are_traceable_to_pdf_pages(
    clean_pdf: Path, tmp_path: Path, parser_name: str
) -> None:
    output_dir = tmp_path / parser_name
    result = run_cli(str(clean_pdf), str(output_dir), "--parser", parser_name)
    assert result.returncode == 0, result.stderr
    payload = load_json(output_dir / "synthetic_tender_clean.json")

    expected_snippets = {
        1: [
            "某市公共资源交易中心办公设备采购项目招标文件",
            "项目编号：SYN-TENDER-2026-001",
            "预算金额为人民币壹佰万元整",
        ],
        2: [
            "第二章 评标办法（资格性与评分因素节选）",
            "具有独立法人资格",
            "近三年类似项目业绩",
        ],
        3: [
            "供应商应在合同签订后30日内完成设备交付和安装调试",
            "本段位于物理第3页，用于验证原文摘录可以回溯到对应PDF页面",
        ],
    }

    source_doc = pymupdf.open(clean_pdf)
    try:
        for page in payload["pages"]:
            page_number = page["page_number"]
            raw_page_text = strip_ws(source_doc[page_number - 1].get_text("text"))
            page_text = page["text"]
            for snippet in expected_snippets[page_number]:
                assert snippet in page_text
                assert strip_ws(snippet) in raw_page_text

            # Deterministic pseudo-random spot check of longer extracted lines.
            candidates = [
                line.strip()
                for line in page_text.splitlines()
                if len(strip_ws(line)) >= 10
            ]
            rng = random.Random(20261220 + page_number)
            sampled = rng.sample(candidates, min(2, len(candidates)))
            for excerpt in sampled:
                assert strip_ws(excerpt) in raw_page_text, excerpt
    finally:
        source_doc.close()


@pytest.mark.parametrize("parser_name", ["pymupdf", "pdfplumber"])
def test_table_structure_and_bbox_are_preserved(
    clean_pdf: Path, tmp_path: Path, parser_name: str
) -> None:
    output_dir = tmp_path / parser_name
    result = run_cli(str(clean_pdf), str(output_dir), "--parser", parser_name)
    assert result.returncode == 0, result.stderr
    payload = load_json(output_dir / "synthetic_tender_clean.json")

    page1, page2, page3 = payload["pages"]
    assert page1["tables"] == []
    assert page3["tables"] == []
    assert len(page2["tables"]) == 1

    table = page2["tables"][0]
    assert table["page_number"] == 2
    assert table["table_index"] == 0
    assert table["row_count"] == 4
    assert table["column_count"] == 4
    assert table["warnings"] == []
    assert len(table["bbox"]) == 4
    assert table["bbox"][0] < table["bbox"][2]
    assert table["bbox"][1] < table["bbox"][3]
    assert table["rows"] == [
        ["评审因素", "要求", "证明材料", "分值"],
        ["营业执照", "具有独立法人资格", "营业执照副本复印件", "资格性"],
        ["财务状况", "提供近一年财务报告", "财务审计报告复印件", "5分"],
        ["同类业绩", "近三年类似项目业绩", "合同关键页复印件", "10分"],
    ]


@pytest.mark.parametrize("parser_name", ["pymupdf", "pdfplumber"])
def test_scanned_and_blank_pages_are_flagged_not_silently_dropped(
    anomaly_pdf: Path, tmp_path: Path, parser_name: str
) -> None:
    output_dir = tmp_path / parser_name
    result = run_cli(
        str(anomaly_pdf),
        str(output_dir),
        "--parser",
        parser_name,
        "--output-name",
        f"anomaly.{parser_name}",
    )
    assert result.returncode == 0, result.stderr
    output_path = output_dir / f"anomaly.{parser_name}.json"
    assert output_path.is_file()
    payload = load_json(output_path)

    assert payload["page_count"] == 3
    assert [page["page_number"] for page in payload["pages"]] == [1, 2, 3]

    scanned_page, blank_page, normal_page = payload["pages"]
    assert scanned_page["text"] == ""
    assert scanned_page["needs_ocr"] is True
    assert scanned_page["blocks"] == []
    assert any(item["code"] == "needs_ocr" for item in scanned_page["warnings"])
    assert any("image" in item["message"] for item in scanned_page["warnings"])

    assert blank_page["text"] == ""
    assert blank_page["needs_ocr"] is True
    assert any(item["code"] == "needs_ocr" for item in blank_page["warnings"])
    assert any("blank" in item["message"] for item in blank_page["warnings"])

    assert normal_page["text"].strip()
    assert normal_page["needs_ocr"] is False
    assert normal_page["warnings"] == []

    assert len(payload["warnings"]) == 1
    assert payload["warnings"][0]["code"] == "pages_need_ocr"
    assert "1, 2" in payload["warnings"][0]["message"]


def test_invalid_pdf_fails_cleanly_without_json(tmp_path: Path) -> None:
    bad_pdf = tmp_path / "not_a_pdf.pdf"
    bad_pdf.write_text("这不是PDF文件，仅用于错误路径测试。", encoding="utf-8")
    output_dir = tmp_path / "out"

    result = run_cli(str(bad_pdf), str(output_dir))
    assert result.returncode != 0
    assert "error:" in result.stderr
    assert not (output_dir / "not_a_pdf.json").exists()


def test_missing_input_fails_cleanly(tmp_path: Path) -> None:
    missing = tmp_path / "missing.pdf"
    result = run_cli(str(missing), str(tmp_path / "out"))
    assert result.returncode != 0
    assert "does not exist" in result.stderr


def test_pdfplumber_invalid_pdf_also_fails_cleanly(tmp_path: Path) -> None:
    bad_pdf = tmp_path / "corrupt.pdf"
    bad_pdf.write_bytes(b"%PDF-1.4\nnot actually a valid pdf body")
    output_dir = tmp_path / "out"
    result = run_cli(str(bad_pdf), str(output_dir), "--parser", "pdfplumber")
    assert result.returncode != 0
    assert "error:" in result.stderr
    assert not (output_dir / "corrupt.json").exists()
