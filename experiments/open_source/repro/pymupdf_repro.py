"""EXP-02 PyMuPDF minimal reproduction.

Creates a purely synthetic 2-page Chinese PDF (no real company data):
  page 1: text + drawn table (text layer)
  page 2: raster image of page 1 (no text layer -> requires OCR)
Then verifies text, page numbers, bbox, exact phrase lookup and table extraction.
"""
import json
import platform
import time
from pathlib import Path

import pymupdf

OUT = Path(__file__).resolve().parent / "out"
OUT.mkdir(exist_ok=True)
pdf_path = OUT / "synthetic_zh.pdf"

doc = pymupdf.open()
page = doc.new_page(width=595, height=842)
font = "china-s"
page.insert_text((72, 90), "演示招标文件（合成数据，仅用于解析验证）", fontname=font, fontsize=16)
lines = [
    "第一章 资格要求",
    "1. 投标人须具有独立承担民事责任的能力。",
    "2. 近三年内至少完成一项类似项目，合同金额不低于100万元。",
    "3. 拟派项目经理须具备高级职称证书。",
]
y = 130
for line in lines:
    page.insert_text((72, y), line, fontname=font, fontsize=12)
    y += 26

# Draw a simple 3x3 table; cells contain Chinese text.
x0, y0 = 72, 260
col_w = [140, 180, 120]
row_h = 32
rows = [
    ["评审因素", "资格条件", "分值"],
    ["营业执照", "有效期内", "10"],
    ["项目经理证书", "高级职称", "5"],
]
x = x0
for w in col_w:
    page.draw_line((x, y0), (x, y0 + row_h * len(rows)))
    x += w
page.draw_line((x, y0), (x, y0 + row_h * len(rows)))
for r in range(len(rows) + 1):
    page.draw_line((x0, y0 + r * row_h), (x0 + sum(col_w), y0 + r * row_h))
for r, row in enumerate(rows):
    x = x0
    for c, text in enumerate(row):
        page.insert_text((x + 6, y0 + r * row_h + 21), text, fontname=font, fontsize=11)
        x += col_w[c]

# Page 2: scanned-like page (image only, no text layer).
pix = page.get_pixmap(dpi=120)
page2 = doc.new_page(width=595, height=842)
page2.insert_image(page2.rect, pixmap=pix)
doc.save(pdf_path)

t0 = time.perf_counter()
doc = pymupdf.open(pdf_path)
result = {"pymupdf": pymupdf.__version__, "python": platform.python_version(), "pages": doc.page_count}
pages = []
for i, p in enumerate(doc):
    blocks = [b for b in p.get_text("dict")["blocks"] if b["type"] == 0]
    text_blocks = []
    for b in blocks:
        text = "".join(s["text"] for l in b["lines"] for s in l["spans"])
        text_blocks.append({"text": text, "bbox": [round(v, 1) for v in b["bbox"]]})
    pages.append({
        "page_number_1_based": i + 1,
        "char_count": len(p.get_text()),
        "first_blocks": text_blocks[:3],
        "image_count": len(p.get_images(full=True)),
    })
result["pages_extracted"] = pages

p1 = doc[0]
hits = p1.search_for("独立承担民事责任")
result["exact_phrase_bbox"] = [[round(v, 1) for v in r] for r in hits]
result["exact_phrase_found"] = bool(hits)

tables = p1.find_tables()
table_rows = []
for t in tables.tables:
    table_rows.append({
        "bbox": [round(v, 1) for v in t.bbox],
        "row_count": t.row_count,
        "col_count": t.col_count,
        "extract": t.extract(),
    })
result["tables"] = table_rows

# Scan page OCR capability check (likely fails without Tesseract/RapidOCR installed).
try:
    tp = doc[1].get_textpage_ocr(language="chi_sim", dpi=150, full=True)
    result["ocr_scan_page"] = {"ok": True, "chars": len(doc[1].get_text(textpage=tp))}
except Exception as e:  # record the real error
    result["ocr_scan_page"] = {"ok": False, "error": f"{type(e).__name__}: {e}"}
result["elapsed_seconds"] = round(time.perf_counter() - t0, 3)
(OUT / "pymupdf_result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(result, ensure_ascii=False, indent=2))
