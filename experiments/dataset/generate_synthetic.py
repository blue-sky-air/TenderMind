#!/usr/bin/env python3
"""Generate clearly-marked synthetic enterprise materials for TenderMind EXP-01.

Dependencies: Python 3 standard library + reportlab (only used by this generator;
the generated PDFs and manifest.json are committed so consumers do not need
reportlab unless they want to regenerate the materials).

All company names, credit codes, certificate numbers, people, addresses,
amounts and audit figures below are fictional demo data. Every page carries a
visible SYNTHETIC / 合成演示材料 badge and watermark.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "data" / "seed" / "materials" / "synthetic"
# 一家虚拟企业一个文件夹（星澜智算演示）；manifest.json 仍放在 OUT_DIR 下。
PDF_DIR = OUT_DIR / "xinglan-zhisuan-demo"
FONT = "STSong-Light"

COMPANY = "星澜智算科技（演示）有限公司"
COMPANY_CODE = "SYNTHETIC-DEMO-910001"
SYNTHETIC_NOTICE = (
    "合成演示材料 | SYNTHETIC：本文件为 TenderMind 探索阶段合成的虚构样本，"
    "不构成真实证照、证明或承诺，不得用于任何真实投标或商业活动。"
)
GENERATED_AT = "2026-12-20"

# 合成企业介绍文件（伴随生成，见 materials/synthetic/README.md 规则）：
# 每次运行生成器都会把本文件写入 PDF_DIR/profile.md。修改企业设定时须同步更新本段。
PROFILE_MD = """# 企业介绍：星澜智算科技（演示）有限公司（合成企业）

> 性质：**合成演示企业，全部信息虚构**（统一社会信用代码 `SYNTHETIC-DEMO-910001`）。
> 本目录 9 份材料均为该企业的合成证照/证明，无真实效力，不得用于真实投标。
> 本文件由 `experiments/dataset/generate_synthetic.py` 伴随生成；材料增减时同步更新。

## 这是家什么企业

虚拟的软件与信息技术服务企业：经营范围为软件开发、人工智能应用软件开发、
信息系统集成服务、数据处理和存储支持服务（见营业执照合成件 syn_001）。
注册资本（虚构）1000 万元，法定代表人「演示人员甲」。

## 现有材料能证明的能力（均为虚构设定）

| 能力 | 材料 | 关键设定 | 预期判定（测试时注意基准日期） |
|---|---|---|---|
| 主体资格 | syn_001 营业执照 | 名称/信用代码/法人/地址虚构，营业期限长期 | matched；是全套材料的名称/信用代码基准 |
| 质量管理体系 | syn_002 ISO9001 证书 | 2024-06-01 至 2027-05-31，含系统集成与技术服务 | 基准日在有效期内 → matched |
| 信息安全体系 | syn_003 ISO27001 证书（过期变体） | 2022-07-01 至 2025-06-30 | 基准日 2025-08-28 之后 → `expired` |
| 类似项目业绩（正向） | syn_004 业绩证明 | 合同签订 2024-08-15，AIGC/算力调度相关 | matched |
| 类似项目业绩（日期不符变体） | syn_005 业绩证明 | 合同签订 2021-11-20、验收 2022-06-10 | 门槛为 2022-01-01 后签订 → `mismatch` |
| 类似项目业绩（名称冲突变体） | syn_006 业绩证明 | 供应商写成「星澜智算（演示）科技有限公司」、信用代码 …910099 | 跨文档主体冲突 → `pending_review` |
| 人员资质 | syn_007 人员资质证明 | 演示人员乙，信息系统项目管理师（虚构证书） | matched（人员类要求） |
| 财务状况 | syn_008 财务审计报告摘要 | 2024 年度、标准无保留意见（虚构），仅摘要页 | 完整性不足 → `partially_matched` |
| 技术参数响应 | syn_009 技术参数响应表 | 显存带宽 1600<4800 GB/s、卡间互联 400<900 GB/s | 数值不满足 → `mismatch` |

未包含（故意缺失，用于测 `missing`）：ISO45001/ISO14001 证书、信用记录、纳税与社保证明、
资质证书原件——`missing` 只表示当前材料集中无证据，不代表该虚拟企业实际不具备。

## 材料清单

syn_001~syn_009，PDF 均在 `materials/synthetic/xinglan-zhisuan-demo/`，
逐份类型、哈希与测试目的见 `materials/synthetic/manifest.json`。

## 适合测试的招标类型与范围

- **适合**：IT/软件类——AIGC 与算力平台、信息系统集成、软件开发服务、教学/媒体信息化平台
  （如 tender_001、tender_007 一类货物/服务类项目；技术参数、体系认证、类似业绩是其主场）。
- **不适合**：工程施工类（房建/市政/EPC，需要施工资质、建造师、安全 B 证等，本企业没有）、
  医疗器械等货物类（需要产品注册证/检测报告，本企业没有）。
- 用法：把本目录整套或子集上传为 `synthetic` 来源材料，基准日期按要测的变体选取
  （如 2025-08-28 可同时压出 ISO27001 过期）；预期判定与 `annotations/tender_001/matching_cases.json` 对照。

## 完整度与局限

单页文本层 PDF，非扫描件，无印章/签章页；财务只有摘要（故意）。它验证的是
「提取→检索→匹配→规则→复核」逻辑闭环，不验证扫描 OCR 与真实版面鲁棒性。
"""

pagesize = A4
W, H = pagesize


def wrap_text(text: str, font: str, size: float, max_width: float) -> list[str]:
    lines: list[str] = []
    for paragraph in text.split("\n"):
        current = ""
        for ch in paragraph:
            trial = current + ch
            if pdfmetrics.stringWidth(trial, font, size) <= max_width or not current:
                current = trial
            else:
                lines.append(current)
                current = ch
        lines.append(current)
    return lines


def draw_background(c: canvas.Canvas, doc_kind: str) -> None:
    # Large diagonal watermark drawn before the foreground content.
    c.saveState()
    c.translate(W / 2, H / 2)
    c.rotate(34)
    c.setFont(FONT, 40)
    c.setFillColor(HexColor("#e4e4e4"))
    for y in (-180, 0, 180):
        c.drawCentredString(0, y, "合成演示材料 | SYNTHETIC")
    c.restoreState()

    # Top badge and rule.
    c.setFillColor(HexColor("#b00020"))
    c.setFont(FONT, 10)
    c.drawRightString(W - 48, H - 38, "SYNTHETIC | 合成演示材料 | 非真实文件")
    c.setStrokeColor(HexColor("#b00020"))
    c.setLineWidth(1.2)
    c.line(48, H - 46, W - 48, H - 46)

    # Footer.
    c.setFillColor(HexColor("#555555"))
    c.setFont(FONT, 8.5)
    c.drawString(48, 32, "synthetic: true | TenderMind EXP-01 | 仅用于探索实验与测试")
    c.drawRightString(W - 48, 32, f"文件类型：{doc_kind}")
    c.setStrokeColor(HexColor("#bbbbbb"))
    c.setLineWidth(0.5)
    c.line(48, 46, W - 48, 46)


def draw_title(c: canvas.Canvas, title: str, subtitle: str) -> float:
    c.setFillColor(HexColor("#111111"))
    c.setFont(FONT, 20)
    c.drawCentredString(W / 2, H - 96, title)
    c.setFont(FONT, 10.5)
    c.setFillColor(HexColor("#b00020"))
    c.drawCentredString(W / 2, H - 116, subtitle)
    c.setStrokeColor(HexColor("#333333"))
    c.setLineWidth(0.8)
    c.line(70, H - 128, W - 70, H - 128)
    return H - 146


def draw_wrapped_block(
    c: canvas.Canvas,
    text: str,
    x: float,
    y: float,
    width: float,
    size: float = 10.5,
    leading: float = 16,
    color: str = "#111111",
) -> float:
    c.setFont(FONT, size)
    c.setFillColor(HexColor(color))
    for line in wrap_text(text, FONT, size, width):
        c.drawString(x, y, line)
        y -= leading
    return y


def draw_kv_table(
    c: canvas.Canvas,
    rows: list[tuple[str, str]],
    x: float,
    y_top: float,
    width: float,
    key_width: float = 132,
    size: float = 10,
    leading: float = 15,
    padding: float = 6,
) -> float:
    y = y_top
    value_width = width - key_width - 2 * padding
    key_font_size = size
    for key, value in rows:
        value_lines = wrap_text(value, FONT, size, value_width)
        key_lines = wrap_text(key, FONT, key_font_size, key_width - 2 * padding)
        lines = max(len(value_lines), len(key_lines))
        row_h = lines * leading + 2 * padding
        # Row box
        c.setStrokeColor(HexColor("#888888"))
        c.setLineWidth(0.5)
        c.rect(x, y - row_h, width, row_h, stroke=1, fill=0)
        c.line(x + key_width, y - row_h, x + key_width, y)
        c.setFillColor(HexColor("#f5f5f5"))
        c.rect(x, y - row_h, key_width, row_h, stroke=0, fill=1)
        c.setFillColor(HexColor("#111111"))
        c.setFont(FONT, key_font_size)
        ky = y - padding - key_font_size
        for line in key_lines:
            c.drawString(x + padding, ky, line)
            ky -= leading
        c.setFont(FONT, size)
        vy = y - padding - size
        for line in value_lines:
            c.drawString(x + key_width + padding, vy, line)
            vy -= leading
        y -= row_h
    return y


def new_canvas(path: Path, title: str) -> canvas.Canvas:
    c = canvas.Canvas(str(path), pagesize=pagesize, invariant=1)
    c.setTitle(title)
    c.setAuthor("TenderMind EXP-01 (synthetic generator)")
    c.setSubject("SYNTHETIC DEMO MATERIAL - NOT A REAL DOCUMENT")
    c.setCreator("experiments/dataset/generate_synthetic.py")
    return c


def finish(c: canvas.Canvas, path: Path, doc_kind: str, closing: str | None = None) -> None:
    if closing:
        draw_wrapped_block(c, closing, 70, 96, W - 140, size=9, leading=13, color="#666666")
    c.showPage()
    c.save()


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def build_materials() -> list[dict]:
    materials: list[dict] = []

    # 01 Business license ---------------------------------------------------
    def make_business_license(path: Path) -> None:
        c = new_canvas(path, "营业执照（合成演示）")
        draw_background(c, "营业执照")
        y = draw_title(c, "营业执照（副本）", "合成演示版 | 非国家企业信用信息公示系统真实证照")
        rows = [
            ("统一社会信用代码", f"{COMPANY_CODE}（虚构编号，非 18 位真实编码）"),
            ("名称", COMPANY),
            ("类型", "有限责任公司（虚构演示）"),
            ("法定代表人", "演示人员甲（虚构人物）"),
            ("注册资本", "人民币 1,000 万元（虚构示例）"),
            ("成立日期", "2019 年 03 月 15 日"),
            ("营业期限", "2019 年 03 月 15 日至长期"),
            ("住所", "演示省演示市示例区合成路 1 号（虚构地址）"),
            (
                "经营范围",
                "软件开发；人工智能应用软件开发；信息系统集成服务；"
                "数据处理和存储支持服务（合成演示文本）。",
            ),
            ("登记机关", "演示市场监督管理局（虚构登记机关）"),
            ("发证日期", "2024 年 01 月 10 日（合成演示）"),
        ]
        y = draw_kv_table(c, rows, 60, y, W - 120, key_width=130, size=10.5, leading=15.5)
        draw_wrapped_block(
            c,
            "说明：本营业执照为虚构样本，用于测试营业执照副本扫描件的匹配逻辑；"
            "证载名称与统一社会信用代码同时作为跨文档一致性校验的基准值。",
            70,
            y - 26,
            W - 140,
            size=9.5,
            leading=14,
            color="#555555",
        )
        finish(c, path, "营业执照", SYNTHETIC_NOTICE)

    # 02 ISO 9001 valid certificate ----------------------------------------
    def make_iso9001(path: Path) -> None:
        c = new_canvas(path, "ISO 9001 认证证书（合成演示）")
        draw_background(c, "体系认证证书")
        y = draw_title(c, "质量管理体系认证证书（合成演示）", "ISO 9001:2015 | 虚构认证机构出具")
        rows = [
            ("证书编号", "SYN-ISO9001-2024-001（虚构编号）"),
            ("获证组织", COMPANY),
            ("统一社会信用代码", f"{COMPANY_CODE}（虚构）"),
            ("认证标准", "ISO 9001:2015"),
            ("认证范围", "计算机软硬件系统集成与技术服务"),
            ("初次发证日期", "2024 年 06 月 01 日"),
            ("有效期至", "2027 年 05 月 31 日"),
            ("截至参考日状态", "有效（参考日期 2025-08-28）"),
            ("认证机构", "合成认证中心（演示）有限公司（虚构认证机构）"),
        ]
        y = draw_kv_table(c, rows, 70, y, W - 140, key_width=140, size=10.5, leading=15.5)
        draw_wrapped_block(
            c,
            "说明：用于测试 tender_001 企业实力评分项中 ISO9001 证书的有效性和范围匹配；"
            "本证书不是任何真实认证机构签发的证明。",
            70,
            y - 26,
            W - 140,
            size=9.5,
            leading=14,
            color="#555555",
        )
        finish(c, path, "ISO9001 证书", SYNTHETIC_NOTICE)

    # 03 ISO 27001 expired certificate -------------------------------------
    def make_iso27001_expired(path: Path) -> None:
        c = new_canvas(path, "ISO 27001 认证证书（合成演示 | 已过期变体）")
        draw_background(c, "体系认证证书（过期变体）")
        y = draw_title(c, "信息安全管理体系认证证书（合成演示）", "ISO/IEC 27001:2022 | 过期变体 | 虚构认证机构")
        rows = [
            ("证书编号", "SYN-ISO27001-2022-007（虚构编号）"),
            ("获证组织", COMPANY),
            ("统一社会信用代码", f"{COMPANY_CODE}（虚构）"),
            ("认证标准", "ISO/IEC 27001:2022"),
            ("认证范围", "软件开发与信息系统运维的信息安全管理"),
            ("发证日期", "2022 年 07 月 01 日"),
            ("有效期至", "2025 年 06 月 30 日"),
            ("截至参考日状态", "已过期（参考日期 2025-08-28 晚于有效期截止日）"),
            ("认证机构", "合成认证中心（演示）有限公司（虚构认证机构）"),
        ]
        y = draw_kv_table(c, rows, 70, y, W - 140, key_width=140, size=10.5, leading=15.5)
        draw_wrapped_block(
            c,
            "说明：故意设置的过期变体，用于测试 expired 状态判定；"
            "投标截止/参考日期取 tender_001 的 2025-08-28。",
            70,
            y - 26,
            W - 140,
            size=9.5,
            leading=14,
            color="#555555",
        )
        finish(c, path, "ISO27001 证书（过期）", SYNTHETIC_NOTICE)

    # 04 Performance 2024 valid --------------------------------------------
    def make_perf_2024(path: Path) -> None:
        c = new_canvas(path, "项目业绩证明（2024 | 合成演示）")
        draw_background(c, "项目业绩证明")
        y = draw_title(c, "项目业绩证明（合成演示）", "合同签订日期在 2022-01-01 之后 | 正向匹配样本")
        rows = [
            ("项目名称", "某省级媒体内容智能生成平台（虚构演示项目）"),
            ("合同编号", "SYN-PERF-2024-021（虚构编号）"),
            ("供应商", COMPANY),
            ("统一社会信用代码", f"{COMPANY_CODE}（虚构）"),
            ("采购人", "演示媒体集团（虚构）"),
            ("合同签订日期", "2024 年 08 月 15 日"),
            ("验收日期", "2025 年 03 月 20 日"),
            ("合同金额", "人民币 9,600,000.00 元（虚构金额）"),
            (
                "服务内容",
                "算力调度平台与 AIGC 工具软件交付、系统集成及配套实施服务"
                "（与 tender_001 包二 AIGC 工具内容相似，仅为合成示例）。",
            ),
            ("项目联系人", "演示联系人（虚构，无真实联系方式）"),
        ]
        y = draw_kv_table(c, rows, 65, y, W - 130, key_width=134, size=10.5, leading=15.5)
        draw_wrapped_block(
            c,
            "说明：用于测试自 2022 年 1 月 1 日以来类似业绩的正向匹配；"
            "本证明为合成演示文件，非真实合同或验收材料。",
            70,
            y - 26,
            W - 140,
            size=9.5,
            leading=14,
            color="#555555",
        )
        finish(c, path, "项目业绩证明（2022 后）", SYNTHETIC_NOTICE)

    # 05 Performance 2021 outdated -----------------------------------------
    def make_perf_2021(path: Path) -> None:
        c = new_canvas(path, "项目业绩证明（2021 | 合成演示）")
        draw_background(c, "项目业绩证明（日期不符变体）")
        y = draw_title(c, "项目业绩证明（合成演示）", "合同签订于 2021 年 | 日期不匹配样本")
        rows = [
            ("项目名称", "某市融媒体内容管理平台一期（虚构演示项目）"),
            ("合同编号", "SYN-PERF-2021-009（虚构编号）"),
            ("供应商", COMPANY),
            ("统一社会信用代码", f"{COMPANY_CODE}（虚构）"),
            ("采购人", "演示市融媒体中心（虚构）"),
            ("合同签订日期", "2021 年 11 月 20 日"),
            ("验收日期", "2022 年 06 月 10 日"),
            ("合同金额", "人民币 4,800,000.00 元（虚构金额）"),
            ("服务内容", "内容管理系统与数据库运维服务（虚构演示范围）。"),
            ("项目联系人", "演示联系人（虚构，无真实联系方式）"),
        ]
        y = draw_kv_table(c, rows, 65, y, W - 130, key_width=134, size=10.5, leading=15.5)
        draw_wrapped_block(
            c,
            "说明：合同签订日期早于 tender_001 要求的 2022-01-01，即使验收日期在 2022 年，"
            "按“以合同签订日为准”仍应判定为 mismatch。",
            70,
            y - 26,
            W - 140,
            size=9.5,
            leading=14,
            color="#555555",
        )
        finish(c, path, "项目业绩证明（2021）", SYNTHETIC_NOTICE)

    # 06 Performance name-conflict variant ---------------------------------
    def make_perf_conflict(path: Path) -> None:
        c = new_canvas(path, "项目业绩证明（名称冲突变体 | 合成演示）")
        draw_background(c, "项目业绩证明（名称冲突变体）")
        y = draw_title(c, "项目业绩证明（合成演示）", "主体名称/信用代码冲突变体 | 用于跨文档一致性测试")
        rows = [
            ("项目名称", "某省级媒体内容智能生成平台（虚构演示项目）"),
            ("合同编号", "SYN-PERF-2024-021-A（虚构编号）"),
            ("供应商", "星澜智算（演示）科技有限公司"),
            ("统一社会信用代码", "SYNTHETIC-DEMO-910099（与营业执照登记编号不一致）"),
            ("采购人", "演示媒体集团（虚构）"),
            ("合同签订日期", "2024 年 08 月 21 日"),
            ("验收日期", "2025 年 03 月 25 日"),
            ("合同金额", "人民币 9,600,000.00 元（虚构金额）"),
            (
                "服务内容",
                "算力调度平台与 AIGC 工具软件交付、系统集成及配套实施服务（虚构演示范围）。",
            ),
            ("项目联系人", "演示联系人（虚构，无真实联系方式）"),
        ]
        y = draw_kv_table(c, rows, 65, y, W - 130, key_width=134, size=10.5, leading=15.5)
        draw_wrapped_block(
            c,
            "说明：本变体故意使用与营业执照不一致的供应商名称和统一社会信用代码，"
            "用于测试跨文档冲突检测与 pending_review。",
            70,
            y - 26,
            W - 140,
            size=9.5,
            leading=14,
            color="#555555",
        )
        finish(c, path, "项目业绩证明（名称冲突）", SYNTHETIC_NOTICE)

    # 07 Personnel qualification -------------------------------------------
    def make_personnel(path: Path) -> None:
        c = new_canvas(path, "人员资质证明（合成演示）")
        draw_background(c, "人员资质证明")
        y = draw_title(c, "人员资质证明（合成演示）", "虚构人员与虚构证书 | 仅用于材料类型覆盖")
        rows = [
            ("姓名", "演示人员乙（虚构人物）"),
            ("身份标识", "DEMO-ID-****-0002（虚构脱敏标识，不含真实身份证号）"),
            ("任职单位", COMPANY),
            ("岗位/方向", "项目负责人 / 系统架构方向（合成演示）"),
            ("职业资格证书", "信息系统项目管理师（高级）（合成演示名称）"),
            ("证书编号", "SYN-PM-2023-0087（虚构编号）"),
            ("发证机构", "合成职业资格认证中心（虚构机构）"),
            ("发证日期", "2023 年 11 月 05 日"),
            ("有效期", "长期有效（按虚构机构规则，仅用于演示）"),
            ("任职证明", "自 2020 年 04 月 01 日起在星澜智算科技（演示）有限公司任职（合成演示）。"),
        ]
        y = draw_kv_table(c, rows, 70, y, W - 140, key_width=140, size=10.5, leading=15.5)
        draw_wrapped_block(
            c,
            "说明：用于满足合成材料对“人员资质”类型的覆盖；"
            "tender_001 当前标注条目中未发现明确的人员资格门槛。",
            70,
            y - 26,
            W - 140,
            size=9.5,
            leading=14,
            color="#555555",
        )
        finish(c, path, "人员资质证明", SYNTHETIC_NOTICE)

    # 08 Financial audit report summary ------------------------------------
    def make_financial(path: Path) -> None:
        c = new_canvas(path, "2024 年度财务审计报告摘要（合成演示）")
        draw_background(c, "财务审计报告摘要")
        y = draw_title(c, "2024 年度财务审计报告摘要（合成演示）", "仅摘要页 | 不含完整报表附注、签章页与注册会计师签字页")
        rows = [
            ("被审计单位", COMPANY),
            ("统一社会信用代码", f"{COMPANY_CODE}（虚构）"),
            ("会计期间", "2024 年 01 月 01 日至 2024 年 12 月 31 日"),
            ("审计机构", "合成会计师事务所（演示）有限公司（虚构）"),
            ("审计报告编号", "SYN-AUDIT-2025-0008（虚构编号）"),
            ("报告日期", "2025 年 04 月 18 日"),
            ("审计意见类型", "标准无保留意见（虚构演示）"),
            ("资产总额", "人民币 128,000,000.00 元（虚构数据）"),
            ("负债总额", "人民币 52,000,000.00 元（虚构数据）"),
            ("营业收入", "人民币 96,000,000.00 元（虚构数据）"),
            ("净利润", "人民币 11,500,000.00 元（虚构数据）"),
        ]
        y = draw_kv_table(c, rows, 65, y, W - 130, key_width=140, size=10.5, leading=15.5)
        draw_wrapped_block(
            c,
            "说明：用于测试“提供合格的 2024 年度财务审计报告”时，仅有摘要页可形成部分匹配"
            "（partially_matched），不能自动认定为完整合格报告。所有财务数据均为虚构。",
            70,
            y - 26,
            W - 140,
            size=9.5,
            leading=14,
            color="#555555",
        )
        finish(c, path, "财务审计报告摘要", SYNTHETIC_NOTICE)

    # 09 Technical parameter response --------------------------------------
    def make_tech_response(path: Path) -> None:
        c = new_canvas(path, "技术参数响应表（合成演示）")
        draw_background(c, "技术参数响应表")
        y = draw_title(c, "技术参数响应表（合成演示）", "训推节点 GPU 卡 | 含故意设置的负偏离参数")
        intro = (
            f"投标人：{COMPANY}（{COMPANY_CODE}）\n"
            "对应条款：tender_001 包一“技术支撑平台建设” |  训推节点 2 台 | ★GPU 卡参数（合成响应）"
        )
        y = draw_wrapped_block(c, intro, 70, y - 4, W - 140, size=10, leading=14) - 10
        headers = ["参数项", "招标要求", "本次合成响应", "结论"]
        rows_data = [
            ("GPU 卡数量", "≥8 张", "8 张", "满足"),
            ("TF32 算力", "≥592 TFLOPS", "480 TFLOPS", "负偏离"),
            ("GPU 显存", "≥1100G", "960G", "负偏离"),
            ("显存带宽", "≥4800 GB/s", "1600 GB/s", "负偏离"),
            ("卡间互联带宽", "≥900 GB/s", "400 GB/s", "负偏离"),
            ("产品型号", "—", "演示算力卡 X1（虚构型号）", "—"),
        ]
        col_widths = [112, 132, 186, 80]
        x0 = (W - sum(col_widths)) / 2
        # header
        row_h = 28
        c.setFillColor(HexColor("#efefef"))
        c.rect(x0, y - row_h, sum(col_widths), row_h, stroke=0, fill=1)
        c.setStrokeColor(HexColor("#666666"))
        c.setLineWidth(0.5)
        c.rect(x0, y - row_h, sum(col_widths), row_h, stroke=1, fill=0)
        cx = x0
        c.setFillColor(HexColor("#111111"))
        c.setFont(FONT, 10)
        for col, w in zip(headers, col_widths):
            c.drawString(cx + 6, y - 19, col)
            cx += w
            c.line(cx, y, cx, y - row_h)
        y -= row_h
        for row in rows_data:
            row_h = 27
            c.setStrokeColor(HexColor("#888888"))
            c.rect(x0, y - row_h, sum(col_widths), row_h, stroke=1, fill=0)
            cx = x0
            c.setFont(FONT, 9.5)
            for idx, (cell, w) in enumerate(zip(row, col_widths)):
                c.setFillColor(HexColor("#b00020") if (idx == 3 and cell != "满足") else HexColor("#111111"))
                c.drawString(cx + 6, y - 18, cell)
                cx += w
                c.line(cx, y, cx, y - row_h)
            y -= row_h
        y = draw_wrapped_block(
            c,
            "说明：本响应表故意给出低于招标要求的算力、显存、显存带宽与互联带宽，"
            "用于测试技术参数的 mismatch 判定；不代表任何真实产品。",
            70,
            y - 22,
            W - 140,
            size=9.5,
            leading=14,
            color="#555555",
        )
        finish(c, path, "技术参数响应表", SYNTHETIC_NOTICE)

    specs = [
        dict(
            filename="synthetic_01_business_license.pdf",
            material_id="syn_001",
            document_type="business_license",
            title="营业执照（合成演示）",
            valid_from="2019-03-15",
            valid_until=None,
            facts={
                "company_name": COMPANY,
                "credit_code": COMPANY_CODE,
                "legal_representative": "演示人员甲",
                "registered_capital_fictional_cny": 10000000,
                "address": "演示省演示市示例区合成路 1 号（虚构）",
                "business_scope_summary": "软件开发、人工智能应用软件开发、信息系统集成服务、数据处理和存储支持服务",
            },
            purpose="匹配营业执照副本资格要求；作为跨文档主体名称/信用代码一致性基准。",
            builder=make_business_license,
        ),
        dict(
            filename="synthetic_02_iso9001_certificate_valid.pdf",
            material_id="syn_002",
            document_type="iso_9001_certificate",
            title="质量管理体系认证证书（合成演示）",
            valid_from="2024-06-01",
            valid_until="2027-05-31",
            facts={
                "standard": "ISO 9001:2015",
                "certificate_no": "SYN-ISO9001-2024-001",
                "scope": "计算机软硬件系统集成与技术服务",
                "certifier": "合成认证中心（演示）有限公司（虚构）",
            },
            purpose="匹配企业实力评分项中的有效 ISO9001 认证证书（参考日期 2025-08-28 有效）。",
            builder=make_iso9001,
        ),
        dict(
            filename="synthetic_03_iso27001_certificate_expired.pdf",
            material_id="syn_003",
            document_type="iso_27001_certificate",
            title="信息安全管理体系认证证书（合成演示 | 过期变体）",
            valid_from="2022-07-01",
            valid_until="2025-06-30",
            facts={
                "standard": "ISO/IEC 27001:2022",
                "certificate_no": "SYN-ISO27001-2022-007",
                "scope": "软件开发与信息系统运维的信息安全管理",
                "certifier": "合成认证中心（演示）有限公司（虚构）",
                "intended_variant": "expired",
            },
            purpose="过期证书变体：有效期至 2025-06-30，早于 tender_001 投标截止/参考日期 2025-08-28，用于 expired 判定。",
            builder=make_iso27001_expired,
        ),
        dict(
            filename="synthetic_04_project_performance_2024.pdf",
            material_id="syn_004",
            document_type="project_performance_proof",
            title="项目业绩证明（2024 | 合成演示）",
            valid_from="2024-08-15",
            valid_until=None,
            facts={
                "project_name": "某省级媒体内容智能生成平台（虚构演示项目）",
                "contract_no": "SYN-PERF-2024-021",
                "contract_signed_date": "2024-08-15",
                "acceptance_date": "2025-03-20",
                "buyer": "演示媒体集团（虚构）",
                "contract_amount_fictional_cny": 9600000.0,
            },
            purpose="正向业绩样本：合同签订于 2024-08-15（晚于 2022-01-01），且内容与 AIGC/算力调度相关，用于 matched 判定。",
            builder=make_perf_2024,
        ),
        dict(
            filename="synthetic_05_project_performance_2021_outdated.pdf",
            material_id="syn_005",
            document_type="project_performance_proof",
            title="项目业绩证明（2021 | 合成演示）",
            valid_from="2021-11-20",
            valid_until=None,
            facts={
                "project_name": "某市融媒体内容管理平台一期（虚构演示项目）",
                "contract_no": "SYN-PERF-2021-009",
                "contract_signed_date": "2021-11-20",
                "acceptance_date": "2022-06-10",
                "buyer": "演示市融媒体中心（虚构）",
                "contract_amount_fictional_cny": 4800000.0,
                "intended_variant": "contract_date_before_2022_01_01",
            },
            purpose="日期不匹配样本：合同签订日期 2021-11-20 早于要求的 2022-01-01，用于 mismatch 判定（以合同签订日为准）。",
            builder=make_perf_2021,
        ),
        dict(
            filename="synthetic_06_project_performance_name_conflict.pdf",
            material_id="syn_006",
            document_type="project_performance_proof",
            title="项目业绩证明（名称冲突变体 | 合成演示）",
            valid_from="2024-08-21",
            valid_until=None,
            facts={
                "project_name": "某省级媒体内容智能生成平台（虚构演示项目）",
                "contract_no": "SYN-PERF-2024-021-A",
                "supplier_name_in_document": "星澜智算（演示）科技有限公司",
                "credit_code_in_document": "SYNTHETIC-DEMO-910099",
                "contract_signed_date": "2024-08-21",
                "intended_variant": "cross_document_name_and_code_conflict",
            },
            purpose="跨文档冲突变体：证载供应商名称和信用代码均与营业执照（syn_001）不一致，用于 pending_review 案例。",
            builder=make_perf_conflict,
        ),
        dict(
            filename="synthetic_07_personnel_qualification.pdf",
            material_id="syn_007",
            document_type="personnel_qualification",
            title="人员资质证明（合成演示）",
            valid_from="2023-11-05",
            valid_until=None,
            facts={
                "person_name": "演示人员乙（虚构）",
                "role": "项目负责人 / 系统架构方向",
                "certificate_name": "信息系统项目管理师（高级）（合成演示）",
                "certificate_no": "SYN-PM-2023-0087",
                "issuer": "合成职业资格认证中心（虚构机构）",
                "issue_date": "2023-11-05",
            },
            purpose="覆盖合成企业材料中的人员资质类型；tender_001 当前条目未发现对应人员资格要求。",
            builder=make_personnel,
        ),
        dict(
            filename="synthetic_08_financial_audit_report_2024_summary.pdf",
            material_id="syn_008",
            document_type="financial_audit_report_summary",
            title="2024 年度财务审计报告摘要（合成演示）",
            valid_from="2025-04-18",
            valid_until=None,
            facts={
                "fiscal_year": 2024,
                "audit_report_no": "SYN-AUDIT-2025-0008",
                "auditor": "合成会计师事务所（演示）有限公司（虚构）",
                "opinion": "标准无保留意见（虚构演示）",
                "fictional_total_assets_cny": 128000000.0,
                "fictional_total_liabilities_cny": 52000000.0,
                "fictional_revenue_cny": 96000000.0,
                "fictional_net_profit_cny": 11500000.0,
                "completeness": "summary_only_no_full_statements_or_signature_pages",
            },
            purpose="财务材料：仅摘要页，用于测试 2024 年度财务审计报告要求的部分匹配（partially_matched）。",
            builder=make_financial,
        ),
        dict(
            filename="synthetic_09_technical_parameter_response.pdf",
            material_id="syn_009",
            document_type="technical_parameter_response",
            title="技术参数响应表（合成演示）",
            valid_from=GENERATED_AT,
            valid_until=None,
            facts={
                "package": "tender_001 包一 | 训推节点 GPU 卡",
                "gpu_card_count": 8,
                "tf32_tflops_response": 480,
                "tf32_tflops_required": 592,
                "gpu_memory_gb_response": 960,
                "gpu_memory_gb_required": 1100,
                "memory_bandwidth_gb_s_response": 1600,
                "memory_bandwidth_gb_s_required": 4800,
                "interconnect_bandwidth_gb_s_response": 400,
                "interconnect_bandwidth_gb_s_required": 900,
                "intended_variant": "technical_negative_deviation",
            },
            purpose="技术不匹配样本：显存带宽 1600<4800 GB/s、卡间互联带宽 400<900 GB/s 等，用于 mismatch 判定。",
            builder=make_tech_response,
        ),
    ]

    for spec in specs:
        path = PDF_DIR / spec["filename"]
        spec["builder"](path)
        pages = 1
        materials.append(
            {
                "document_id": spec["material_id"],
                "material_id": spec["material_id"],
                "synthetic": True,
                "origin": "synthetic",
                "title": spec["title"],
                "file_name": spec["filename"],
                "local_path": f"materials/synthetic/xinglan-zhisuan-demo/{spec['filename']}",
                "announcement_url": None,
                "download_url": None,
                "retrieved_at": GENERATED_AT,
                "document_type": spec["document_type"],
                "language": "zh-CN",
                "page_count": pages,
                "size_bytes": path.stat().st_size,
                "sha256": sha256_of(path),
                "content_features": ["text_layer", "single_page", "synthetic"],
                "scanned": False,
                "has_text_layer": True,
                "ocr_needed": False,
                "redistribution_note": "合成演示材料，无真实证照效力；可随仓库提交（synthetic: true）",
                "committed_to_git": True,
                "valid_from": spec["valid_from"],
                "valid_until": spec["valid_until"],
                "purpose": spec["purpose"],
                "test_purpose": spec["purpose"],
                "facts": spec["facts"],
                "generated_at": GENERATED_AT,
                "generation_method": "由 experiments/dataset/generate_synthetic.py 使用 reportlab 合成生成（单页 PDF，可提取文本）",
            }
        )
    return materials


def main() -> None:
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    pdfmetrics.registerFont(UnicodeCIDFont(FONT))
    materials = build_materials()
    payload = {
        "schema_version": "0.1",
        "dataset": "TenderMind EXP-01 合成企业材料清单",
        "synthetic": True,
        "notice": (
            "本目录全部文件均为合成演示材料（synthetic: true），企业名称、统一社会信用代码、"
            "证书编号、人员、金额和项目均为虚构，不构成真实证明，不得用于真实投标或商业活动。"
        ),
        "company_name": COMPANY,
        "company_credit_code": COMPANY_CODE,
        "generated_at": GENERATED_AT,
        "generator": "experiments/dataset/generate_synthetic.py",
        "description": "9 份明确标记 synthetic=true 的合成企业演示材料；企业名称、证件编号、人员与金额均为虚构，可随仓库提交。",
        "paths_are_relative_to": "data/seed/",
        "files": materials,
        "counts": {"synthetic": len(materials), "total": len(materials)},
    }
    # 伴随生成企业介绍文件（合成目录规则要求，见 materials/synthetic/README.md）
    (PDF_DIR / "profile.md").write_text(PROFILE_MD, encoding="utf-8")
    manifest_path = OUT_DIR / "manifest.json"
    manifest_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Generated {len(materials)} synthetic PDFs in {OUT_DIR}")
    for m in materials:
        print(f"  {m['material_id']} {m['file_name']} {m['size_bytes']} bytes sha256={m['sha256'][:16]}...")


if __name__ == "__main__":
    main()
