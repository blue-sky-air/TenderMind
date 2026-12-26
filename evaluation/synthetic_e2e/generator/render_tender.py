#!/usr/bin/env python3
"""Render the synthetic tender PDF (and optional scanned twins) from facts.v1.json.

Generator-only dependencies: reportlab (+ PyMuPDF for scanned twins).
Run with the generator environment, e.g. system python3 on this machine:

    python3 evaluation/synthetic_e2e/generator/render_tender.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen import canvas

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]
FONT = "STSong-Light"
W, H = A4


def wrap_text(text: str, size: float, max_width: float) -> list[str]:
    lines: list[str] = []
    current = ""
    for char in text:
        trial = current + char
        if pdfmetrics.stringWidth(trial, FONT, size) <= max_width or not current:
            current = trial
        else:
            lines.append(current)
            current = char
    if current:
        lines.append(current)
    return lines


def draw_background(c: canvas.Canvas, kind: str) -> None:
    c.setFillColor(HexColor("#b00020"))
    c.setFont(FONT, 10)
    c.drawRightString(W - 48, H - 38, "SYNTHETIC | 合成演示材料 | 非真实文件")
    c.setStrokeColor(HexColor("#b00020"))
    c.setLineWidth(1.2)
    c.line(48, H - 46, W - 48, H - 46)
    c.setFillColor(HexColor("#555555"))
    c.setFont(FONT, 8.5)
    c.drawString(48, 32, "synthetic: true | TenderMind synthetic_e2e | 仅用于评测")
    c.drawRightString(W - 48, 32, f"文件类型：{kind}")
    c.setStrokeColor(HexColor("#bbbbbb"))
    c.setLineWidth(0.5)
    c.line(48, 46, W - 48, 46)


def draw_heading(c: canvas.Canvas, title: str, heading: str) -> float:
    c.setFillColor(HexColor("#111111"))
    c.setFont(FONT, 19)
    c.drawCentredString(W / 2, H - 92, title)
    c.setFont(FONT, 14)
    c.drawString(48, H - 130, heading)
    c.setStrokeColor(HexColor("#333333"))
    c.setLineWidth(0.8)
    c.line(48, H - 138, W - 48, H - 138)
    return H - 170


def draw_table(
    c: canvas.Canvas, headers: list[str], rows: list[list[str]], y: float
) -> float:
    column_count = len(headers)
    total_width = W - 96
    base = total_width // column_count
    widths = [base] * column_count
    widths[-1] += total_width - base * column_count
    if column_count == 3:
        widths = [190, 170, total_width - 360]
    x_positions = [48]
    for width in widths[:-1]:
        x_positions.append(x_positions[-1] + width)
    total_width = sum(widths)
    row_height = 34

    def draw_row(values: list[str], top: float, bold: bool = False) -> None:
        c.setStrokeColor(HexColor("#777777"))
        c.setLineWidth(0.6)
        c.rect(48, top - row_height, total_width, row_height, stroke=1, fill=0)
        for boundary in x_positions[1:]:
            c.line(boundary, top - row_height, boundary, top)
        c.setFillColor(HexColor("#111111"))
        c.setFont(FONT, 10 if bold else 9.5)
        for x, value in zip(x_positions, values, strict=True):
            lines = wrap_text(
                str(value), 10 if bold else 9.5, widths[x_positions.index(x)] - 12
            )
            line_y = top - 14
            for line in lines[:2]:
                c.drawString(x + 6, line_y, line)
                line_y -= 13

    draw_row(headers, y, bold=True)
    y -= row_height
    for row in rows:
        draw_row(row, y)
        y -= row_height
    return y


def render_document(
    title: str, pages: list[dict], out_path: Path, kind_label: str
) -> None:
    pdfmetrics.registerFont(UnicodeCIDFont(FONT))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(out_path), pagesize=A4, invariant=1)
    c.setTitle(title)
    c.setAuthor("TenderMind synthetic_e2e generator")
    c.setSubject("SYNTHETIC DEMO DOCUMENT - NOT A REAL DOCUMENT")
    for page in pages:
        draw_background(c, kind_label)
        y = draw_heading(c, title, page["heading"])
        if page["kind"] == "table":
            draw_table(c, page["headers"], page["rows"], y)
        else:
            c.setFillColor(HexColor("#111111"))
            c.setFont(FONT, 11)
            for line_text in page["lines"]:
                for line in wrap_text(line_text, 11, W - 96):
                    c.drawString(48, y, line)
                    y -= 18
                y -= 6
        c.showPage()
    c.save()


def rasterize_to_scanned(source_pdf: Path, out_path: Path, dpi: int = 120) -> None:
    import fitz  # PyMuPDF, generator-only

    with fitz.open(source_pdf) as source:
        output = fitz.open()
        for page in source:
            pixmap = page.get_pixmap(dpi=dpi)
            jpeg = pixmap.tobytes("jpeg", jpg_quality=75)
            new_page = output.new_page(width=page.rect.width, height=page.rect.height)
            new_page.insert_image(page.rect, stream=jpeg)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        output.save(out_path)
        output.close()


def main() -> int:
    facts = json.loads((HERE / "facts.v1.json").read_text(encoding="utf-8"))
    for project in facts["projects"]:
        tender = project["tender"]
        out_path = REPO_ROOT / tender["local_path"]
        render_document(tender["title"], tender["pages"], out_path, "招标文件（合成）")
        print(f"wrote {out_path}")
        for material in project.get("materials", []):
            if "pages" not in material:
                continue
            material_path = REPO_ROOT / material["local_path"]
            render_document(
                material["title"], material["pages"], material_path, "企业材料（合成）"
            )
            print(f"wrote {material_path}")
        scanned_dir = out_path.parent.parent / "scanned"
        if len(project.get("scanned_twins", [])) > 1 or "projects" in str(out_path):
            scanned_dir = (
                REPO_ROOT
                / "evaluation/synthetic_e2e/datasets/synthetic_e2e_v1/pdfs/scanned"
            )
        for twin in project.get("scanned_twins", []):
            if "relative_path" in twin:
                continue  # noisy twins are produced by make_noisy_scanned.py
            source_rel = next(
                item["local_path"]
                for item in project["materials"]
                if item["document_id"] == twin["source_document_id"]
            )
            target = scanned_dir / twin["output_file_name"]
            try:
                rasterize_to_scanned(REPO_ROOT / source_rel, target)
                print(f"wrote scanned twin {target}")
            except ImportError:
                print(
                    "PyMuPDF unavailable; skipped scanned twin "
                    f"{twin['output_file_name']} (install generator requirements)",
                    file=sys.stderr,
                )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
