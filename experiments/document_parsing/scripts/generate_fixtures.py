#!/usr/bin/env python3
"""Generate the small synthetic PDF fixtures used by EXP-03.

These files are entirely synthetic. All organisation names, project numbers,
amounts and certificate details are fictional placeholders. The generator only
writes to the local fixtures directory and never downloads anything.

Usage:
    python scripts/generate_fixtures.py [--font /path/to/CJK-font.otf]

A CJK font is required for generation. Only the glyphs used in the fixtures are
embedded as a subset, so the committed PDFs are small and self-contained; the
committed PDFs do not require the font to be installed when parsed.
"""

from __future__ import annotations

import argparse
import tempfile
from pathlib import Path

import pymupdf
from fontTools import subset
from fontTools.ttLib import TTFont

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"
DEFAULT_FONTS = [
    "/usr/share/fonts/adobe-source-han-sans/SourceHanSansCN-Regular.otf",
    "/usr/share/fonts/adobe-source-han-sans/SourceHanSansCN-Light.otf",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
]

PAGE1_LINES = [
    "某市公共资源交易中心办公设备采购项目招标文件",
    "（合成样例，仅用于解析实验，所有信息均为虚构）",
    "",
    "第一章 招标公告",
    "项目编号：SYN-TENDER-2026-001",
    "一、项目概况",
    "本项目采购办公计算机及配套设备，预算金额为人民币壹佰万元整。",
    "供应商应按招标文件要求提交响应文件，逾期送达的不予受理。",
    "二、投标人资格要求",
    "投标人应具有独立承担民事责任的能力，并具备履行合同所必需的设备和专业技术能力。",
    "三、投标截止时间",
    "响应文件递交截止时间为2026年1月20日9时30分（合成时间）。",
]

TABLE_HEADING = [
    "第二章 评标办法（资格性与评分因素节选）",
    "下表为合成评审因素表，用于验证表格行列和坐标提取。",
]
TABLE_ROWS = [
    ["评审因素", "要求", "证明材料", "分值"],
    ["营业执照", "具有独立法人资格", "营业执照副本复印件", "资格性"],
    ["财务状况", "提供近一年财务报告", "财务审计报告复印件", "5分"],
    ["同类业绩", "近三年类似项目业绩", "合同关键页复印件", "10分"],
]
TABLE_FOOTNOTE = [
    "说明：以上评审因素均为合成示例，不代表任何真实采购项目。",
    "表格下方正文用于检查文本与表格是否重复或丢失。",
]
PAGE3_LINES = [
    "第三章 技术要求（合成节选）",
    "一、交货与验收",
    "供应商应在合同签订后30日内完成设备交付和安装调试。",
    "二、售后服务",
    "供应商应提供不少于三年的免费质保服务，并在接到报修后24小时内响应。",
    "三、页码回溯检查",
    "本段位于物理第3页，用于验证原文摘录可以回溯到对应PDF页面。",
]
SCAN_LINES = [
    "扫描页模拟（合成样例）",
    "本页没有可提取的文本层，只包含图像数据。",
    "用于验证解析器能够标记需要OCR的页面。",
]
ANOMALY_TEXT_LINES = [
    "异常样本中的正常文本页（合成样例）",
    "第1页为仅有图像的扫描模拟页，第2页为空白页。",
    "本页用于验证正常页面不会被误报为需要OCR。",
]

METADATA_CLEAN = {
    "title": "合成招标文件解析样例（虚构）",
    "author": "EXP-03 synthetic fixture generator",
    "subject": "Synthetic PDF fixture for document parsing validation",
    "creator": "PyMuPDF",
    "producer": "PyMuPDF",
}
METADATA_ANOMALY = {
    "title": "合成PDF异常页样例（虚构）",
    "author": "EXP-03 synthetic fixture generator",
    "subject": "Synthetic scanned/blank page fixture",
    "creator": "PyMuPDF",
    "producer": "PyMuPDF",
}


def find_font(explicit: str | None) -> str:
    if explicit:
        if not Path(explicit).is_file():
            raise SystemExit(f"font not found: {explicit}")
        return explicit
    for candidate in DEFAULT_FONTS:
        if Path(candidate).is_file():
            return candidate
    raise SystemExit(
        "No CJK font found. Pass --font with an OTF/TTF font that covers Simplified Chinese."
    )


def all_fixture_text() -> str:
    parts: list[str] = []
    for item in (
        PAGE1_LINES,
        TABLE_HEADING,
        TABLE_ROWS,
        TABLE_FOOTNOTE,
        PAGE3_LINES,
        SCAN_LINES,
        ANOMALY_TEXT_LINES,
    ):
        if item and isinstance(item[0], list):
            for row in item:
                parts.extend(row)
        else:
            parts.extend(item)
    parts.extend([" ", "0123456789", "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"])
    return "".join(parts)


def subset_font(source_font: str, characters: str, target: Path) -> None:
    font = TTFont(source_font, fontNumber=0)
    options = subset.Options()
    options.name_IDs = ["*"]
    options.notdef_outline = True
    options.recalc_bounds = True
    subsetter = subset.Subsetter(options=options)
    subsetter.populate(text=characters)
    subsetter.subset(font)
    font.save(target)
    font.close()


def write_lines(
    page: pymupdf.Page,
    x: float,
    y: float,
    lines: list[str],
    *,
    size: float = 12,
    leading: float = 20,
) -> float:
    for line in lines:
        if line:
            page.insert_text((x, y), line, fontname="SHS", fontsize=size)
        y += leading
    return y


def add_text_page(doc: pymupdf.Document, fontfile: str) -> pymupdf.Page:
    page = doc.new_page(width=595, height=842)
    page.insert_font(fontname="SHS", fontfile=fontfile)
    write_lines(page, 56, 72, PAGE1_LINES, size=12, leading=26)
    return page


def add_table_page(doc: pymupdf.Document, fontfile: str) -> pymupdf.Page:
    page = doc.new_page(width=595, height=842)
    page.insert_font(fontname="SHS", fontfile=fontfile)
    write_lines(page, 56, 60, TABLE_HEADING, size=12, leading=22)

    col_widths = [90, 150, 180, 70]
    x0, y0 = 42.5, 130.0
    row_height = 40.0
    table_width = sum(col_widths)
    table_height = row_height * len(TABLE_ROWS)

    # Draw a plain ruled grid first, then place cell text on top.
    for i in range(len(TABLE_ROWS) + 1):
        y = y0 + i * row_height
        page.draw_line((x0, y), (x0 + table_width, y), width=0.8)
    x = x0
    for width in [0] + col_widths:
        x += width
        page.draw_line((x, y0), (x, y0 + table_height), width=0.8)

    for r, row in enumerate(TABLE_ROWS):
        x = x0
        for c, cell in enumerate(row):
            fontsize = 10.5 if len(cell) <= 8 else 9.5
            page.insert_text(
                (x + 5, y0 + r * row_height + row_height / 2 + 4),
                cell,
                fontname="SHS",
                fontsize=fontsize,
            )
            x += col_widths[c]

    write_lines(page, 56, 330, TABLE_FOOTNOTE, size=11, leading=20)
    return page


def add_technical_page(doc: pymupdf.Document, fontfile: str) -> pymupdf.Page:
    page = doc.new_page(width=595, height=842)
    page.insert_font(fontname="SHS", fontfile=fontfile)
    write_lines(page, 56, 72, PAGE3_LINES, size=12, leading=26)
    return page


def build_clean_pdf(path: Path, fontfile: str) -> None:
    doc = pymupdf.open()
    add_text_page(doc, fontfile)
    add_table_page(doc, fontfile)
    add_technical_page(doc, fontfile)
    doc.set_metadata(METADATA_CLEAN)
    doc.save(path, garbage=4, deflate=True)
    doc.close()


def build_anomaly_pdf(path: Path, fontfile: str) -> None:
    doc = pymupdf.open()

    # Page 1: scanned-style page. Render text to a raster image and place only the
    # image on a fresh page, so the page has no text layer.
    tmp = pymupdf.open()
    tmp_page = tmp.new_page(width=595, height=842)
    tmp_page.insert_font(fontname="SHS", fontfile=fontfile)
    write_lines(tmp_page, 56, 90, SCAN_LINES, size=16, leading=30)
    pix = tmp_page.get_pixmap(dpi=120, alpha=False)
    png_bytes = pix.tobytes("png")
    tmp.close()

    scan_page = doc.new_page(width=595, height=842)
    scan_page.insert_image(scan_page.rect, stream=png_bytes)

    # Page 2: completely blank page (no text, no images).
    doc.new_page(width=595, height=842)

    # Page 3: normal text page so the document mixes normal and abnormal pages.
    text_page = doc.new_page(width=595, height=842)
    text_page.insert_font(fontname="SHS", fontfile=fontfile)
    write_lines(text_page, 56, 72, ANOMALY_TEXT_LINES, size=13, leading=28)
    doc.set_metadata(METADATA_ANOMALY)
    doc.save(path, garbage=4, deflate=True)
    doc.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--font", help="Path to a Simplified Chinese capable font")
    parser.add_argument("--output-dir", default=str(FIXTURES_DIR))
    args = parser.parse_args()

    source_font = find_font(args.font)
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="exp03_font_") as tmp_dir:
        subset_path = Path(tmp_dir) / "fixture_subset.otf"
        subset_font(source_font, all_fixture_text(), subset_path)

        clean = out_dir / "synthetic_tender_clean.pdf"
        anomaly = out_dir / "synthetic_scanned_and_empty.pdf"
        build_clean_pdf(clean, str(subset_path))
        build_anomaly_pdf(anomaly, str(subset_path))

    for path in (clean, anomaly):
        print(f"wrote {path} ({path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
