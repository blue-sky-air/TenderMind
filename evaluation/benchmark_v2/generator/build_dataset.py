"""benchmark_v2 数据集生成器：事实源 -> 真实规模 PDF + 金标 JSONL。

用法（系统 python，需 reportlab / PyMuPDF / Pillow）：
  python3 build_dataset.py [--out ../dataset] [--projects p001 p002 p003]
生成后自动校验：页数、需求条目在标注页可定位、证据文本在标注页可定位
（扫描件文档的证据按预期在文本层缺失，单独计数）。
"""
from __future__ import annotations

import argparse
import io
import json
import random
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from textlib import (  # noqa: E402
    CERT_SENTENCES,
    COMPANY_SENTENCES,
    CONTRACT_DOC_SENTENCES,
    CONTRACT_SENTENCES,
    FINANCE_SENTENCES,
    TECH_SENTENCES,
    TENDER_SENTENCES,
    CanvasDoc,
    paragraph,
)
from facts import (  # noqa: E402
    BASE_DATE,
    DOC_PAGES,
    DOC_TITLES,
    DOC_TYPES,
    PROJECTS,
    build_requirements,
    snip_acceptance,
    snip_cert,
    snip_contract,
    snip_finance,
    snip_license,
    snip_patent,
    snip_person,
)

PERSON_SENTENCES = [
    "该人员入职以来先后参与多个同类项目，熟悉项目实施流程与交付标准。",
    "持证期间持续参加行业继续教育，专业能力满足岗位胜任要求。",
    "该人员在本公司社保缴纳记录连续，劳动关系稳定。",
    "项目组对其进行了内部评审，认为其专业背景与本项目要求相匹配。",
]

SECTION_FRACTIONS = [
    ("announce", 0.055),
    ("instruction", 0.22),
    ("evaluation", 0.15),
    ("technical", 0.30),
    ("contract", 0.165),
    ("attachment", 0.12),
]
SECTION_CATEGORIES = {
    "instruction": ("qualification", "business"),
    "evaluation": ("scoring",),
    "technical": ("technical",),
    "attachment": ("submission",),
}
SECTION_TITLES = {
    "announce": "招标公告",
    "instruction": "投标人须知",
    "evaluation": "评标办法",
    "technical": "技术需求书",
    "contract": "合同条款",
    "attachment": "投标文件格式附件",
}


def slots(proj: dict) -> dict[str, str]:
    return {
        "buyer": proj["buyer"],
        "agency": proj["agency"],
        "project_name": proj["name"],
        "field": proj["field"],
        "budget": str(proj["budget_wan"]),
    }


def statements_for(reqs: list[dict], doc_key: str, exclude: tuple[str, ...]) -> list[tuple[str, str]]:
    seen: dict[str, str] = {}
    order: list[str] = []
    for r in reqs:
        for ev in r["evidence"]:
            if ev["document_key"] != doc_key:
                continue
            if any(ev["anchor"].startswith(p) for p in exclude):
                continue
            if ev["anchor"] not in seen:
                seen[ev["anchor"]] = ev["text"]
                order.append(ev["anchor"])
    return [(a, seen[a]) for a in order]


def render_pages(doc: CanvasDoc, total: int, plans: list, filler_fn) -> dict[str, int]:
    """plans[i] 为 callable(doc) 或 None；每页填样板段落至页底（末页保守填充）。"""
    start = doc.page
    for idx in range(total):
        target = start + idx
        while doc.page < target:
            doc.new_page()
        plan = plans[idx] if idx < len(plans) else None
        if plan:
            plan(doc)
        last = idx == total - 1
        guard = 300 if last else 102
        while doc.page == target and doc.y > guard:
            before_y = doc.y
            doc.paragraph(filler_fn(), keep_together=last)
            if doc.y >= before_y and doc.page == target:
                break
        if doc.page == target and not last:
            doc.new_page()
    return doc.anchors


# ---------------------------------------------------------------------------
# 招标文件
# ---------------------------------------------------------------------------

def tender_plans(proj: dict, reqs: list[dict], rng: random.Random) -> list:
    total = proj["tender_pages"]
    s = slots(proj)
    budgets: dict[str, int] = {}
    used = 2  # 封面 2 页
    for name, frac in SECTION_FRACTIONS:
        budgets[name] = max(2, round(total * frac))
        used += budgets[name]
    budgets["technical"] += total - used  # 余数归技术需求（最长章节）

    plans: list = [None] * total
    # 封面
    def cover(doc: CanvasDoc) -> None:
        doc.heading(proj["name"], size=19, gap=16)
        doc.paragraph(f"采购人：{proj['buyer']}", size=12, indent=0)
        doc.paragraph(f"采购代理机构：{proj['agency']}", size=12, indent=0)
        doc.paragraph(f"项目预算：人民币{proj['budget_wan']}万元", size=12, indent=0)
        doc.paragraph("本文件为完整的招标文件，投标人应当认真阅读并按要求编制投标文件。", size=11)

    def cover2(doc: CanvasDoc) -> None:
        doc.heading("投标须知（重要提示）")
        doc.paragraph("投标人应当关注本文件中的资格条件、评审标准与合同主要条款，"
                      "因未按要求编制投标文件而造成不利后果的，由投标人自行承担。")

    plans[0] = cover
    plans[1] = cover2

    page_cursor = 2
    section_starts = {}
    for name, _frac in SECTION_FRACTIONS:
        section_starts[name] = page_cursor
        page_cursor += budgets[name]

    def section_plan(sec_name: str, sec_reqs: list[dict]):
        start_idx = section_starts[sec_name]
        budget = budgets[sec_name]
        title = SECTION_TITLES[sec_name]
        # 条款均匀分布到本节页（避开末页）；同页多条合并绘制
        by_offset: dict[int, list[dict]] = {}
        if sec_reqs and budget > 2:
            span = max(1, budget - 2)
            for i, req in enumerate(sec_reqs):
                off = 1 + (i * span) // max(1, len(sec_reqs))
                by_offset.setdefault(min(off, budget - 2), []).append(req)

        def first_page(doc: CanvasDoc) -> None:
            doc.heading(title)
            if sec_name == "evaluation":
                rows = [["评审因素", "分值", "评审说明"]]
                sample = [
                    ["投标人业绩", "10", "近三年同类业绩数量与合同金额综合评分"],
                    ["技术方案", "30", "方案完整性、先进性与可实施性"],
                    ["项目团队", "20", "人员配置、职称与同类项目经验"],
                    ["财务状况", "10", "最近一期审计报告营业收入与资产负债率"],
                    ["服务能力", "15", "服务网点、响应时间与售后体系"],
                    ["投标报价", "15", "以满足要求的最低价为基准计算得分"],
                ]
                doc.table(sample)
            elif sec_name == "technical":
                rows = [["指标项", "技术要求", "备注"]]
                for p in proj["params"]:
                    rows.append([p["name"], p["clause"], "投标人须逐项响应并提供证明材料"])
                doc.table(rows)
            elif sec_name == "instruction":
                rows = [["序号", "资格审查项", "审查方式"]]
                for i, cname in enumerate([c["name"] for c in proj["certs"]], 1):
                    rows.append([str(i), cname, "提供证书复印件并核验有效期"])
                doc.table(rows)

        plans[start_idx] = first_page
        for off, page_reqs in by_offset.items():
            def clause_page(doc: CanvasDoc, page_reqs=page_reqs) -> None:
                for req in page_reqs:
                    doc.paragraph(req["clause"], anchor=req["local_id"], keep_together=True)
            plans[start_idx + off] = clause_page

    by_section: dict[str, list[dict]] = {k: [] for k in SECTION_TITLES}
    for r in reqs:
        for sec, cats in SECTION_CATEGORIES.items():
            if r["category"] in cats:
                by_section[sec].append(r)
                break
    for sec in ("instruction", "evaluation", "technical", "attachment"):
        section_plan(sec, by_section[sec])
    return plans


def render_tender(proj: dict, reqs: list[dict], path: Path, rng: random.Random) -> dict[str, int]:
    s = slots(proj)
    doc = CanvasDoc(path, header=f"{proj['name']} · 招标文件")
    doc.start()
    plans = tender_plans(proj, reqs, rng)

    def filler() -> str:
        bank = CONTRACT_SENTENCES if rng.random() < 0.3 else TENDER_SENTENCES
        return paragraph(rng, bank, s, n=rng.randint(3, 5))

    # plans 长度 = tender_pages（含封面 2 页），按其长度渲染
    render_pages(doc, len(plans), plans, filler)
    total = doc.finish()
    return {"__total_pages__": total, **doc.anchors}


# ---------------------------------------------------------------------------
# 企业材料
# ---------------------------------------------------------------------------

def base_filler(rng: random.Random, proj: dict, bank: list[str]):
    s = slots(proj)
    s = {**s, "company": proj["company"]}
    return lambda: paragraph(rng, bank, s, n=rng.randint(3, 5))


def render_material(proj: dict, doc_key: str, reqs: list[dict], path: Path,
                    rng: random.Random) -> dict[str, int]:
    company = proj["company"]
    total = DOC_PAGES[doc_key]
    doc = CanvasDoc(path, header=f"{company} · {DOC_TITLES[doc_key]}")
    doc.start()
    plans: list = [None] * total

    if doc_key == "license":
        lic = proj["license"]
        def p1(d: CanvasDoc) -> None:
            d.heading(DOC_TITLES[doc_key])
            d.paragraph(snip_license(company, lic), anchor="license:main", keep_together=True)
            d.table([["登记事项", "内容"],
                     ["统一社会信用代码", lic["code"]], ["法定代表人", lic["legal_rep"]],
                     ["注册资本", f"{lic['capital']}万元"], ["成立日期", lic["founded"]],
                     ["经营范围", lic["scope"]]])
        plans[0] = p1
        filler = base_filler(rng, proj, COMPANY_SENTENCES)
    elif doc_key == "certs":
        per = 2
        def intro(d: CanvasDoc) -> None:
            d.heading(DOC_TITLES[doc_key])
            d.paragraph("本汇编收录公司现持有的主要资质证书与体系认证证书复印件，"
                        "证书均在发证机构官方网站可查。以下逐份列示。")
        plans[0] = intro
        idx = 1
        for c in proj["certs"]:
            def certpage(d: CanvasDoc, c=c) -> None:
                d.heading(c["name"])
                d.paragraph(snip_cert(company, c), anchor=f"cert:{c['id']}", keep_together=True)
                d.table([["项目", "内容"],
                         ["证书名称", c["name"]], ["证书编号", c["no"]],
                         ["发证机构", c["issuer"]], ["有效期至", c["valid_until"]],
                         ["覆盖范围", c["scope"]]])
            if idx < total:
                plans[idx] = certpage
            idx += per
        filler = base_filler(rng, proj, CERT_SENTENCES)
    elif doc_key == "contracts":
        def intro(d: CanvasDoc) -> None:
            d.heading(DOC_TITLES[doc_key])
            d.paragraph("本汇编收录公司近三年承接的同类项目合同与验收报告，"
                        "以下逐项列示合同关键信息与验收结论。")
            for anchor, text in statements_for(reqs, "contracts", ("contract:", "accept:")):
                d.paragraph(text, anchor=anchor, keep_together=True)
        plans[0] = intro
        idx = 1
        for c in proj["contracts"]:
            def cpage(d: CanvasDoc, c=c) -> None:
                d.heading(c["name"])
                d.paragraph(snip_contract(company, c), anchor=f"contract:{c['id']}", keep_together=True)
                d.table([["项目", "内容"],
                         ["合同对方", c["counterparty"]], ["合同金额", f"{c['amount']}万元"],
                         ["签订日期", c["signed"]], ["合同范围", c["scope"]]])
            def apage(d: CanvasDoc, c=c) -> None:
                if c["acceptance_date"]:
                    d.heading("验收报告")
                    d.paragraph(snip_acceptance(c), anchor=f"accept:{c['id']}", keep_together=True)
                    d.table([["项目", "内容"],
                             ["验收日期", c["acceptance_date"]],
                             ["验收结论", "合格"], ["报告编号", c["acceptance_no"]]])
                else:
                    d.heading("验收情况说明")
                    d.paragraph("本合同对应阶段成果尚在验收流程中，"
                                "验收报告将在验收完成后另行提供。")
            if idx < total:
                plans[idx] = cpage
            if idx + 1 < total:
                plans[idx + 1] = apage
            idx += 5
        filler = base_filler(rng, proj, CONTRACT_DOC_SENTENCES)
    elif doc_key == "personnel":
        idx = 0
        duty = {}
        for r in reqs:
            for ev in r["evidence"]:
                if ev["document_key"] == "personnel" and ev["anchor"] == "person:pm1_duty":
                    duty["person:pm1_duty"] = ev["text"]
        for p in proj["personnel"]:
            def ppage(d: CanvasDoc, p=p) -> None:
                d.heading(f"{p['name']} · {p['role']}")
                d.paragraph(snip_person(p), anchor=f"person:{p['id']}", keep_together=True)
                if p["id"] == "pm1" and "person:pm1_duty" in duty:
                    d.paragraph(duty["person:pm1_duty"], anchor="person:pm1_duty", keep_together=True)
                d.table([["项目", "内容"],
                         ["姓名", p["name"]], ["证书名称", p["cert_name"]],
                         ["证书编号", p["cert_no"]], ["发证机构", p["issuer"]],
                         ["有效期至", p["valid_until"]]])
            if idx < total:
                plans[idx] = ppage
            idx += 3
        filler = base_filler(rng, proj, PERSON_SENTENCES)
    elif doc_key == "finance":
        f25, f24 = proj["finance"][0], proj["finance"][1]
        def p1(d: CanvasDoc) -> None:
            d.heading(DOC_TITLES[doc_key])
            d.paragraph(snip_finance(company, f25), anchor="finance:2025", keep_together=True)
            d.table([["年度", "营业收入(万元)", "净利润(万元)", "资产负债率"],
                     [str(f24["year"]), str(f24["revenue"]), str(f24["profit"]), f"{f24['ratio']}%"],
                     [str(f25["year"]), str(f25["revenue"]), str(f25["profit"]), f"{f25['ratio']}%"]])
        def p2(d: CanvasDoc) -> None:
            d.heading("上年度审计报告摘要")
            d.paragraph(snip_finance(company, f24), anchor="finance:2024", keep_together=True)
        plans[0], plans[1] = p1, p2
        filler = base_filler(rng, proj, FINANCE_SENTENCES)
    elif doc_key == "credit":
        stmts = statements_for(reqs, "credit", ())
        for i in range(0, len(stmts), 2):
            def cpage(d: CanvasDoc, pair=stmts[i:i + 2], first=(i == 0)) -> None:
                if first:
                    d.heading(DOC_TITLES[doc_key])
                for anchor, text in pair:
                    d.paragraph(text, anchor=anchor, keep_together=True)
            plans[i // 2] = cpage
        filler = base_filler(rng, proj, FINANCE_SENTENCES)
    elif doc_key == "ip":
        idx = 0
        for p in proj["patents"]:
            def ppage(d: CanvasDoc, p=p) -> None:
                d.heading(p["name"])
                d.paragraph(snip_patent(company, p), anchor=f"patent:{p['id']}", keep_together=True)
                d.table([["项目", "内容"],
                         ["专利名称", p["name"]], ["专利号", p["no"]],
                         ["授权公告日", p["date"]], ["权利人", company]])
            if idx < total:
                plans[idx] = ppage
            idx += 2
        filler = base_filler(rng, proj, TECH_SENTENCES)
    elif doc_key == "tech":
        idx = 0
        for par in proj["params"]:
            def parpage(d: CanvasDoc, par=par) -> None:
                d.heading(par["name"])
                d.paragraph(f"所投产品{par['name']}方面的指标为：{par['value']}。",
                            anchor=f"param:{par['id']}", keep_together=True)
                d.table([["检测项", "指标值"],
                         [par["name"], par["value"]],
                         ["检测依据", "第三方检测机构出具报告，报告随投标文件附后"]])
            if idx < total:
                plans[idx] = parpage
            idx += 1
        stmts = statements_for(reqs, "tech", ("param:",))
        for anchor, text in stmts:
            def spage(d: CanvasDoc, anchor=anchor, text=text) -> None:
                d.paragraph(text, anchor=anchor, keep_together=True)
            if idx < total:
                plans[idx] = spage
            idx += 1
        filler = base_filler(rng, proj, TECH_SENTENCES)
    elif doc_key == "bank":
        bk = proj["bank"]
        def p1(d: CanvasDoc) -> None:
            d.heading(DOC_TITLES[doc_key])
            text = next((t for a, t in statements_for(reqs, "bank", ()) if a == "bank:main"),
                        f"{bk['bank']}为{company}出具资信证明，核定综合授信额度为{bk['amount']}万元，有效期至{bk['until']}。")
            d.paragraph(text, anchor="bank:main", keep_together=True)
            d.table([["项目", "内容"],
                     ["出具银行", bk["bank"]], ["综合授信额度", f"{bk['amount']}万元"],
                     ["有效期至", bk["until"]]])
        plans[0] = p1
        filler = base_filler(rng, proj, FINANCE_SENTENCES)
    elif doc_key == "neighbor":
        nb = proj["neighbor"]
        stmts = statements_for(reqs, "neighbor", ())
        def p1(d: CanvasDoc) -> None:
            d.heading(DOC_TITLES[doc_key])
            d.table([["项目", "内容"], ["企业名称", nb],
                     ["统一社会信用代码", "91330000MA2H8K3Q7X"],
                     ["说明", "本材料为关联企业（近名比对件），非投标人本身材料"]])
            for anchor, text in stmts:
                d.paragraph(text, anchor=anchor, keep_together=True)
        plans[0] = p1
        filler = base_filler(rng, proj, COMPANY_SENTENCES)
    else:
        raise ValueError(doc_key)

    render_pages(doc, total, plans, filler)
    total_pages = doc.finish()
    return {"__total_pages__": total_pages, **doc.anchors}


def make_scanned(src: Path, dst: Path, rng: random.Random) -> None:
    """文本层 PDF -> 图片化扫描页 PDF（局部倾斜 + 灰噪声）。"""
    import pymupdf
    from PIL import Image, ImageDraw, ImageFilter
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas as rl_canvas

    src_doc = pymupdf.open(str(src))
    tmp_dst = dst.with_suffix(".tmp.pdf")
    out = rl_canvas.Canvas(str(tmp_dst), pagesize=(595, 842))
    for page in src_doc:
        pix = page.get_pixmap(dpi=150)
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        img = img.convert("L").convert("RGB")
        img = img.rotate(rng.uniform(-0.9, 0.9), expand=False, fillcolor=(245, 245, 240))
        draw = ImageDraw.Draw(img)
        for _ in range(2600):
            x, y = rng.randrange(img.width), rng.randrange(img.height)
            v = rng.randrange(120, 210)
            draw.point((x, y), fill=(v, v, v))
        img = img.filter(ImageFilter.GaussianBlur(0.6))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=82)
        buf.seek(0)
        out.drawImage(ImageReader(buf), 0, 0, width=595, height=842)
        out.showPage()
    out.save()
    src_doc.close()
    tmp_dst.replace(dst)


# ---------------------------------------------------------------------------
# 校验
# ---------------------------------------------------------------------------

def norm_ws(text: str) -> str:
    return re.sub(r"\s+", "", text)


def page_texts(path: Path) -> list[str]:
    import pymupdf
    doc = pymupdf.open(str(path))
    texts = [page.get_text() for page in doc]
    doc.close()
    return texts


def validate(out_dir: Path, projects: list[dict]) -> int:
    failures: list[str] = []
    scanned_fail = 0
    for proj in projects:
        pid = proj["id"]
        print(f"[{pid}] {proj['name']}（扫描件文档：{proj['scanned_doc'] or '无'}）")
        doc_rows = [json.loads(l) for l in (out_dir / "documents.jsonl").read_text().splitlines() if l]
        req_rows = [json.loads(l) for l in (out_dir / "requirements.jsonl").read_text().splitlines() if l]
        texts: dict[str, list[str]] = {}
        for row in doc_rows:
            if row["project_id"] != pid:
                continue
            texts[row["document_id"]] = page_texts(out_dir / row["local_path"])
            scanned = row["document_key"] == proj["scanned_doc"]
            print(f"  doc {row['document_id']:22s} 页数={len(texts[row['document_id']])}"
                  f"{'（扫描件）' if scanned else ''}")
            if row["document_role"] == "tender" and len(texts[row["document_id"]]) != proj["tender_pages"]:
                failures.append(f"{pid} tender 页数 {len(texts[row['document_id']])} != {proj['tender_pages']}")
        preq = [r for r in req_rows if r["project_id"] == pid]
        print(f"  需求 {len(preq)} 条；状态分布 {dict(Counter(r['expected_status'] for r in preq))}")
        for r in preq:
            tpage = texts[r["document_id"]][r["source_page"] - 1]
            if norm_ws(r["source_text"]) not in norm_ws(tpage):
                failures.append(f"{pid} {r['requirement_id']} 条款未在 tender 第{r['source_page']}页定位")
            for ev in r["evidence"]:
                doc_id = ev["document_id"]
                drow = next(d for d in doc_rows if d["document_id"] == doc_id)
                epage = texts[doc_id][ev["page_number"] - 1]
                if norm_ws(ev["source_text"]) not in norm_ws(epage):
                    if drow["document_key"] == proj["scanned_doc"]:
                        scanned_fail += 1
                    else:
                        failures.append(
                            f"{pid} {r['requirement_id']} 证据({ev['anchor']})未在 {doc_id} 第{ev['page_number']}页定位")
    print(f"校验：扫描件预期落空 {scanned_fail} 处；真失败 {len(failures)} 处")
    for f in failures[:30]:
        print("  FAIL:", f)
    return 1 if failures else 0


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "dataset"))
    ap.add_argument("--projects", nargs="*", default=None)
    ap.add_argument("--no-validate", action="store_true")
    args = ap.parse_args()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    selected = [p for p in PROJECTS if not args.projects or p["id"] in args.projects]

    documents: list[dict] = []
    requirements: list[dict] = []

    for proj in selected:
        pid = proj["id"]
        rng = random.Random(20261228 + int(pid[-1]) * 1000)
        pdir = out_dir / pid
        pdir.mkdir(parents=True, exist_ok=True)
        reqs = build_requirements(proj)
        anchors_by_doc: dict[str, dict[str, int]] = {}

        # tender
        tname = f"{pid}_tender.pdf"
        anchors_by_doc["tender"] = render_tender(proj, reqs, pdir / tname, rng)
        documents.append(dict(
            document_id=f"{pid}_tender", project_id=pid, document_key="tender",
            document_role="tender", material_type="other",
            file_name=tname, local_path=f"{pid}/{tname}",
            page_count=anchors_by_doc["tender"]["__total_pages__"],
            data_origin="synthetic", scanned=False,
        ))

        for doc_key in DOC_PAGES:
            fname = f"{pid}_{doc_key}.pdf"
            anchors = render_material(proj, doc_key, reqs, pdir / fname, rng)
            scanned = proj["scanned_doc"] == doc_key
            if scanned:
                make_scanned(pdir / fname, pdir / fname, rng)
            anchors_by_doc[doc_key] = anchors
            documents.append(dict(
                document_id=f"{pid}_{doc_key}", project_id=pid, document_key=doc_key,
                document_role="enterprise_material", material_type=DOC_TYPES[doc_key],
                file_name=fname, local_path=f"{pid}/{fname}",
                page_count=anchors["__total_pages__"],
                data_origin="synthetic", scanned=scanned,
            ))

        for r in reqs:
            evidence = []
            for ev in r["evidence"]:
                dk = ev["document_key"]
                page = anchors_by_doc[dk].get(ev["anchor"])
                if page is None:
                    raise SystemExit(f"锚点缺失: {pid} {r['local_id']} {dk}/{ev['anchor']}")
                evidence.append({
                    "document_id": f"{pid}_{dk}", "document_key": dk,
                    "anchor": ev["anchor"], "page_number": page,
                    "source_text": ev["text"],
                })
            tpage = anchors_by_doc["tender"].get(r["local_id"])
            if tpage is None:
                raise SystemExit(f"条款锚点缺失: {pid} {r['local_id']}")
            requirements.append(dict(
                requirement_id=r["local_id"], project_id=pid,
                category=r["category"], mandatory=r["mandatory"],
                name=r["clause"][:36], description=r["clause"],
                source_text=r["clause"], source_page=tpage,
                document_id=f"{pid}_tender",
                expected_status=r["expected_status"], evidence=evidence,
            ))
        print(f"[{pid}] rendered tender={anchors_by_doc['tender']['__total_pages__']}p "
              f"reqs={len(reqs)}")

    # 子集生成时与既有文件合并（按 project_id 替换）
    def _merge_existing(path: Path, new_rows: list[dict]) -> list[dict]:
        if not path.exists() or len(selected) == len(PROJECTS):
            return new_rows
        old = [json.loads(l) for l in path.read_text().splitlines() if l]
        keep = {p["id"] for p in selected}
        return [r for r in old if r.get("project_id") not in keep] + new_rows

    doc_path = out_dir / "documents.jsonl"
    all_docs = _merge_existing(doc_path, documents)
    doc_path.write_text(
        "".join(json.dumps(d, ensure_ascii=False) + "\n" for d in all_docs))
    req_path = out_dir / "requirements.jsonl"
    all_reqs = _merge_existing(req_path, requirements)
    req_path.write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in all_reqs))

    manifest = {
        "dataset": "benchmark_v2_synthetic_v1",
        "base_date": BASE_DATE,
        "projects": [p["id"] for p in selected],
        "status_distribution": dict(Counter(r["expected_status"] for r in all_reqs)),
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    print(json.dumps(manifest, ensure_ascii=False, indent=2))

    if not args.no_validate:
        return validate(out_dir, selected)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
