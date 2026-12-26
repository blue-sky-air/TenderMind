#!/usr/bin/env python3
"""Append two HARD synthetic projects (010 dev, 011 holdout) to facts.v1.json.

Hard slices relative to the short/long sets:
- cross-page table evidence (project/amount rows split across pages, the
  continuation page has no column headers);
- OCR-noise text-layer personnel certificate (0/O confusions in the text
  layer itself, so BM25 exact tokens miss while semantic retrieval can hit);
- a wrong-entity near-duplicate licence and a distractor performance proof
  as hard negatives inside the same material pool;
- noisy scanned twins (rotation + blur + speckle, generated separately by
  make_noisy_scanned.py) evaluated through the MinerU parser stage.
"""

from __future__ import annotations

import json
from pathlib import Path

from expand_long_facts import buried_pages, cn_date, filler_page

HERE = Path(__file__).resolve().parent
FACTS_PATH = HERE / "facts.v1.json"
DATASET_PDF_ROOT = "evaluation/synthetic_e2e/datasets/synthetic_e2e_v1/pdfs/projects"

LICENSE_TERMS = ["经营主体合法存续证明", "市场主体注册登记证明"]
FINANCIAL_TERMS = ["上一完整会计年度审计报告", "经审计的财务报告"]
PERSONNEL_TERMS = ["拟派项目负责人", "拟投入项目经理"]
TECH_TERMS = ["加速卡显存带宽", "GPU显存带宽"]

COMPANIES = [
    {
        "suffix": "010",
        "name": "澄明科技（演示）有限公司",
        "code": "SYN-DEMO-010010",
        "legal": "演示人员午",
        "capital": "1,800",
        "founded": "2019-05-14",
        "scope": "软件开发与信息系统集成服务",
        "iso9001": ("SYN-ISO9001-2024-010", "2024-03-01", "2027-02-28"),
        "iso27001": ("SYN-ISO27001-2024-110", "2024-04-01", "2027-03-31"),
        "perf_good": (
            "某省级政务数据交换平台（虚构演示项目）",
            "SYN-PERF-2024-010",
            "2024-08-15",
            9600000,
        ),
        "perf_bad": (
            "某市公共服务热线系统（虚构演示项目）",
            "SYN-PERF-2021-011",
            "2021-11-20",
            4200000,
        ),
        "conflict_name": "澄明科技（演示）科技有限公司",
        "conflict_code": "SYN-DEMO-010099",
        "wrong_entity_name": "澄明科技（演示）近似有限公司",
        "wrong_entity_code": "SYN-DEMO-010088",
        "person": "演示人员申",
        "financial_full": True,
        "tech": (5200, "满足", 1000, "满足"),
        "split": "dev",
    },
    {
        "suffix": "011",
        "name": "屹立信息系统（演示）有限公司",
        "code": "SYN-DEMO-011011",
        "legal": "演示人员未",
        "capital": "900",
        "founded": "2021-02-25",
        "scope": "信息系统集成与软件技术服务",
        "iso9001": ("SYN-ISO9001-2022-011", "2022-01-10", "2025-01-31"),
        "iso27001": ("SYN-ISO27001-2024-111", "2024-06-01", "2027-05-31"),
        "perf_good": (
            "某区域医疗信息化平台（虚构演示项目）",
            "SYN-PERF-2024-011",
            "2024-05-20",
            4800000,
        ),
        "perf_bad": (
            "某县应急指挥系统（虚构演示项目）",
            "SYN-PERF-2020-012",
            "2020-08-01",
            3000000,
        ),
        "conflict_name": "屹立信息系统（演示）科技有限公司",
        "conflict_code": "SYN-DEMO-011099",
        "wrong_entity_name": "屹立信息系统（演示）近似有限公司",
        "wrong_entity_code": "SYN-DEMO-011088",
        "person": "演示人员酉",
        "financial_full": False,
        "tech": (3200, "负偏离", 700, "负偏离"),
        "split": "holdout",
    },
]


def text_page(heading: str, lines: list[str]) -> dict:
    return {"kind": "text", "heading": heading, "lines": lines}


def _cert_lines(title, standard, cert_no, scope, issue, valid_until, company):
    return [
        title,
        f"认证标准 {standard}",
        f"证书编号 {cert_no}（虚构编号）",
        f"获证组织 {company['name']}",
        f"统一社会信用代码 {company['code']}（虚构）",
        f"认证范围 {scope}",
        f"发证日期 {cn_date(issue)}",
        f"有效期至 {cn_date(valid_until)}",
    ]


def build_hard_project(company: dict, variant_index: int) -> dict:
    suffix = company["suffix"]
    project_id = f"proj_synthetic_e2e_{suffix}"
    prefix = f"p{suffix}"
    license_term = LICENSE_TERMS[variant_index % len(LICENSE_TERMS)]
    financial_term = FINANCIAL_TERMS[variant_index % len(FINANCIAL_TERMS)]
    personnel_term = PERSONNEL_TERMS[variant_index % len(PERSONNEL_TERMS)]
    tech_term = TECH_TERMS[variant_index % len(TECH_TERMS)]

    def doc_id(n: int) -> str:
        return f"{prefix}_{n:03d}"

    def path(file_name: str) -> str:
        return f"{DATASET_PDF_ROOT}/{project_id}/{file_name}"

    iso9001_no, iso9001_from, iso9001_to = company["iso9001"]
    iso27001_no, iso27001_from, iso27001_to = company["iso27001"]
    iso9001_expired = iso9001_to < "2025-08-28"
    iso27001_expired = iso27001_to < "2025-08-28"
    good_name, good_no, good_date, good_amount = company["perf_good"]
    bad_name, bad_no, bad_date, bad_amount = company["perf_bad"]
    bw_value, bw_conclusion, ic_value, ic_conclusion = company["tech"]
    tech_expected = (
        "matched" if bw_conclusion == "满足" and ic_conclusion == "满足" else "mismatch"
    )
    amount_expected = "matched" if good_amount >= 5000000 else "mismatch"

    materials = [
        {
            "document_id": doc_id(1),
            "title": "营业执照（合成演示）",
            "file_name": f"synthetic_{prefix}_01_license_hard.pdf",
            "local_path": path(f"synthetic_{prefix}_01_license_hard.pdf"),
            "material_type": "business_license",
            "template_group_id": f"{prefix}_license_template",
            "pages": buried_pages(
                total_pages=12,
                evidence_page=6,
                heading_prefix="企业介绍",
                evidence_page_spec=text_page(
                    "营业执照（副本）",
                    [
                        "营业执照（副本）",
                        f"统一社会信用代码 {company['code']}（虚构编号）",
                        f"名称 {company['name']}",
                        f"法定代表人 {company['legal']}（虚构人物）",
                        f"注册资本 人民币 {company['capital']} 万元（虚构示例）",
                        f"经营范围 {company['scope']}",
                    ],
                ),
            ),
        },
        {
            "document_id": doc_id(2),
            "title": "质量管理体系认证证书（合成演示）",
            "file_name": f"synthetic_{prefix}_02_iso9001_hard.pdf",
            "local_path": path(f"synthetic_{prefix}_02_iso9001_hard.pdf"),
            "material_type": "certification",
            "template_group_id": f"{prefix}_iso_template",
            "pages": buried_pages(
                total_pages=8,
                evidence_page=3,
                heading_prefix="体系认证材料",
                evidence_page_spec=text_page(
                    "质量管理体系认证证书",
                    _cert_lines(
                        "质量管理体系认证证书（合成演示）",
                        "ISO 9001:2015",
                        iso9001_no,
                        "计算机软硬件系统集成与技术服务",
                        iso9001_from,
                        iso9001_to,
                        company,
                    ),
                ),
            ),
        },
        {
            "document_id": doc_id(3),
            "title": "信息安全管理体系认证证书（合成演示）",
            "file_name": f"synthetic_{prefix}_03_iso27001_hard.pdf",
            "local_path": path(f"synthetic_{prefix}_03_iso27001_hard.pdf"),
            "material_type": "certification",
            "template_group_id": f"{prefix}_iso_template",
            "pages": buried_pages(
                total_pages=10,
                evidence_page=7,
                heading_prefix="体系认证材料",
                evidence_page_spec=text_page(
                    "信息安全管理体系认证证书",
                    _cert_lines(
                        "信息安全管理体系认证证书（合成演示）",
                        "ISO/IEC 27001:2022",
                        iso27001_no,
                        "软件开发与信息系统运维的信息安全管理",
                        iso27001_from,
                        iso27001_to,
                        company,
                    ),
                ),
            ),
        },
        {
            "document_id": doc_id(4),
            "title": "项目业绩证明（跨页表格 | 合成演示）",
            "file_name": f"synthetic_{prefix}_04_performance_crosspage.pdf",
            "local_path": path(f"synthetic_{prefix}_04_performance_crosspage.pdf"),
            "material_type": "project_experience",
            "template_group_id": f"{prefix}_performance_template",
            "pages": buried_pages(
                total_pages=10,
                evidence_page=4,
                heading_prefix="项目业绩材料",
                distractors={
                    5: text_page(
                        "合同金额一览（节选，续前页）",
                        [
                            f"{cn_date(good_date)} | {good_amount:,} 元",
                            "（续表：金额为人民币元，与前页项目对应）",
                        ],
                    ),
                },
                evidence_page_spec=text_page(
                    "项目业绩证明（上页）",
                    [
                        "项目业绩证明（合成演示）",
                        f"项目名称 {good_name}",
                        f"合同编号 {good_no}（虚构编号）",
                        f"供应商 {company['name']}",
                        f"统一社会信用代码 {company['code']}（虚构）",
                        "服务内容 云平台建设与系统集成及配套实施服务",
                    ],
                ),
            ),
        },
        {
            "document_id": doc_id(5),
            "title": "项目业绩证明（合成演示）",
            "file_name": f"synthetic_{prefix}_05_performance_bad_hard.pdf",
            "local_path": path(f"synthetic_{prefix}_05_performance_bad_hard.pdf"),
            "material_type": "project_experience",
            "template_group_id": f"{prefix}_performance_template",
            "pages": buried_pages(
                total_pages=8,
                evidence_page=2,
                heading_prefix="项目业绩材料",
                evidence_page_spec=text_page(
                    "项目业绩证明",
                    [
                        "项目业绩证明（合成演示）",
                        f"项目名称 {bad_name}",
                        f"合同编号 {bad_no}（虚构编号）",
                        f"供应商 {company['name']}",
                        f"合同签订日期 {cn_date(bad_date)}",
                        f"合同金额 {bad_amount:,} 元（虚构示例）",
                    ],
                ),
            ),
        },
        {
            "document_id": doc_id(6),
            "title": "项目业绩证明（名称冲突变体 | 合成演示）",
            "file_name": f"synthetic_{prefix}_06_performance_conflict_hard.pdf",
            "local_path": path(f"synthetic_{prefix}_06_performance_conflict_hard.pdf"),
            "material_type": "project_experience",
            "template_group_id": f"{prefix}_performance_template",
            "pages": buried_pages(
                total_pages=9,
                evidence_page=8,
                heading_prefix="项目业绩材料",
                evidence_page_spec=text_page(
                    "项目业绩证明",
                    [
                        "项目业绩证明（合成演示）",
                        f"项目名称 {good_name}",
                        f"供应商 {company['conflict_name']}",
                        f"统一社会信用代码 {company['conflict_code']}（与营业执照登记编号不一致）",
                        f"合同金额 {good_amount:,} 元（虚构示例）",
                    ],
                ),
            ),
        },
        {
            "document_id": doc_id(7),
            "title": "人员资质证明（OCR 噪声文本层 | 合成演示）",
            "file_name": f"synthetic_{prefix}_07_personnel_noisy.pdf",
            "local_path": path(f"synthetic_{prefix}_07_personnel_noisy.pdf"),
            "material_type": "personnel_certificate",
            "template_group_id": f"{prefix}_personnel_template",
            "pages": buried_pages(
                total_pages=9,
                evidence_page=5,
                heading_prefix="人员材料",
                evidence_page_spec=text_page(
                    "人员资质证明",
                    [
                        "人员资质证明（合成演示）",
                        f"姓名 {company['person']}（虚构人物）",
                        f"任职单位 {company['name']}",
                        "职业资格证书 信息系统项0目管理师（高级）（合成演示名称）",
                        f"证书编号 SYN-PM-O23-{suffix}O7（虚构编号）",
                    ],
                ),
            ),
        },
        {
            "document_id": doc_id(8),
            "title": "2024 年度财务审计报告（合成演示）",
            "file_name": f"synthetic_{prefix}_08_financial_hard.pdf",
            "local_path": path(f"synthetic_{prefix}_08_financial_hard.pdf"),
            "material_type": "financial_document",
            "template_group_id": f"{prefix}_financial_template",
            "pages": buried_pages(
                total_pages=14,
                evidence_page=11,
                heading_prefix="财务材料",
                evidence_page_spec=text_page(
                    "财务审计报告",
                    [
                        "2024 年度财务审计报告（合成演示）",
                        f"被审计单位 {company['name']}",
                        "会计期间 2024 年 01 月 01 日至 2024 年 12 月 31 日（虚构演示）",
                        "审计意见 标准无保留意见（虚构演示）",
                        "完整报表及签章页齐全（合成演示）"
                        if company["financial_full"]
                        else "仅摘要页 | 不含完整报表附注、签章页与注册会计师签字页",
                    ],
                ),
            ),
        },
        {
            "document_id": doc_id(9),
            "title": "技术参数响应表（跨页 | 合成演示）",
            "file_name": f"synthetic_{prefix}_09_technical_crosspage.pdf",
            "local_path": path(f"synthetic_{prefix}_09_technical_crosspage.pdf"),
            "material_type": "technical_document",
            "template_group_id": f"{prefix}_technical_template",
            "pages": buried_pages(
                total_pages=12,
                evidence_page=6,
                heading_prefix="技术材料",
                distractors={
                    7: text_page(
                        "技术参数响应表（续表）",
                        [
                            f"卡间互联带宽 | ≥900 GB/s | {ic_value} GB/s | {ic_conclusion}",
                            "（续表数值与前页参数项对应）",
                        ],
                    ),
                },
                evidence_page_spec={
                    "kind": "table",
                    "heading": "技术参数响应表",
                    "headers": ["参数项", "招标要求", "本次合成响应", "结论"],
                    "rows": [
                        ["显存带宽", "≥4800 GB/s", f"{bw_value} GB/s", bw_conclusion]
                    ],
                },
            ),
        },
        {
            "document_id": doc_id(10),
            "title": "营业执照（错误主体近似件 | 合成演示）",
            "file_name": f"synthetic_{prefix}_10_license_wrong_entity.pdf",
            "local_path": path(f"synthetic_{prefix}_10_license_wrong_entity.pdf"),
            "material_type": "business_license",
            "template_group_id": f"{prefix}_license_template",
            "pages": buried_pages(
                total_pages=6,
                evidence_page=2,
                heading_prefix="主体资格材料",
                evidence_page_spec=text_page(
                    "营业执照（副本）",
                    [
                        "营业执照（副本）",
                        f"统一社会信用代码 {company['wrong_entity_code']}（虚构编号）",
                        f"名称 {company['wrong_entity_name']}",
                        "类型 有限责任公司（虚构演示）",
                    ],
                ),
            ),
        },
        {
            "document_id": doc_id(11),
            "title": "项目业绩证明（同名项目低金额干扰件 | 合成演示）",
            "file_name": f"synthetic_{prefix}_11_performance_distractor.pdf",
            "local_path": path(f"synthetic_{prefix}_11_performance_distractor.pdf"),
            "material_type": "project_experience",
            "template_group_id": f"{prefix}_performance_template",
            "pages": buried_pages(
                total_pages=7,
                evidence_page=4,
                heading_prefix="项目业绩材料",
                evidence_page_spec=text_page(
                    "项目业绩证明",
                    [
                        "项目业绩证明（合成演示）",
                        f"项目名称 {good_name}",
                        f"供应商 {company['name']}",
                        f"合同签订日期 {cn_date(good_date)}",
                        "合同金额 1,200,000 元（虚构示例）",
                    ],
                ),
            ),
        },
    ]

    def req(n: int, **values: object) -> dict:
        return {
            "requirement_id": f"{prefix}_r{n:02d}",
            "query_id": f"rq_{prefix}_r{n:02d}",
            **values,
        }

    requirements = [
        req(
            1,
            name=license_term,
            text=f"投标人应提供{license_term}，以证明其合法存续并具有独立承担民事责任的能力。",
            source_quote=f"1.1 投标人应提供{license_term}，以证明其合法存续并具有独立承担民事责任的能力。",
            source_page=21,
            category="qualification",
            mandatory=True,
            expected_material_types=["business_license"],
            expected_status="matched",
            evidence=[
                {
                    "document_id": doc_id(1),
                    "grade": 3,
                    "polarity": "supports",
                    "relation_type": "none",
                    "joint_support": False,
                    "quotes": ["营业执照（副本）", company["name"], company["code"]],
                    "note": "正确主体营业执照；错误主体近似件为干扰。",
                }
            ],
        ),
        req(
            2,
            name=financial_term,
            text=f"投标人应提供{financial_term}。",
            source_quote=f"1.2 投标人应提供{financial_term}。",
            source_page=22,
            category="qualification",
            mandatory=True,
            expected_material_types=["financial_document"],
            expected_status="matched"
            if company["financial_full"]
            else "partially_matched",
            evidence=[
                {
                    "document_id": doc_id(8),
                    "grade": 3 if company["financial_full"] else 2,
                    "polarity": "supports",
                    "relation_type": "none",
                    "joint_support": False,
                    "quotes": ["2024 年 01 月 01 日至 2024 年 12 月 31 日"]
                    + ([] if company["financial_full"] else ["仅摘要页"]),
                    "note": "完整性按变体。",
                }
            ],
        ),
        req(
            3,
            name="纳税证明",
            text="投标人应提供2025年以来任意一个月的纳税证明。",
            source_quote="1.3 投标人应提供2025年以来任意一个月的纳税证明。",
            source_page=23,
            category="qualification",
            mandatory=True,
            expected_material_types=["tax_social_security"],
            expected_status="missing",
            evidence=[],
        ),
        req(
            4,
            name="信用查询截图",
            text="投标人递交投标文件时应提供信用查询截图。",
            source_quote="1.4 投标人递交投标文件时应提供信用查询截图。",
            source_page=24,
            category="qualification",
            mandatory=True,
            expected_material_types=["credit_record"],
            expected_status="missing",
            evidence=[],
        ),
        req(
            5,
            name="项目负责人资格",
            text=f"投标人{personnel_term}应具有信息系统项目管理师（高级）证书。",
            source_quote=f"1.5 投标人{personnel_term}应具有信息系统项目管理师（高级）证书。",
            source_page=25,
            category="qualification",
            mandatory=True,
            expected_material_types=["personnel_certificate"],
            expected_status="matched",
            evidence=[
                {
                    "document_id": doc_id(7),
                    "grade": 3,
                    "polarity": "supports",
                    "relation_type": "none",
                    "joint_support": False,
                    "quotes": ["信息系统项0目管理师（高级）（合成演示名称）"],
                    "note": "OCR 噪声文本层：证书名含 0/O 混淆字符。",
                }
            ],
        ),
        req(
            6,
            name="单项合同金额门槛",
            text="投标人近三年同类项目单项合同金额不低于500万元。",
            source_quote="1.6 投标人近三年同类项目单项合同金额不低于500万元。",
            source_page=26,
            category="business",
            mandatory=True,
            expected_material_types=["project_experience"],
            expected_status=amount_expected,
            evidence=[
                {
                    "document_id": doc_id(4),
                    "grade": 3,
                    "polarity": "supports"
                    if amount_expected == "matched"
                    else "contradicts",
                    "relation_type": "none",
                    "joint_support": True,
                    "quotes": [good_name, f"{good_amount:,} 元"],
                    "note": "跨页证据：项目名在本证明上页、日期金额在续页；同名低金额干扰件为另一文档。",
                },
            ],
        ),
        req(
            7,
            name="同一投标主体一致性",
            text="同一投标主体的名称与统一社会信用代码在营业执照与业绩证明等材料中应保持一致。",
            source_quote="1.7 同一投标主体的名称与统一社会信用代码在营业执照与业绩证明等材料中应保持一致。",
            source_page=27,
            category="qualification",
            mandatory=True,
            expected_material_types=["business_license", "project_experience"],
            expected_status="pending_review",
            evidence=[
                {
                    "document_id": doc_id(1),
                    "grade": 3,
                    "polarity": "supports",
                    "relation_type": "cross_document_conflict",
                    "joint_support": True,
                    "joint_group_id": f"eg_{prefix}_r07_cross_subject",
                    "quotes": [company["name"], company["code"]],
                    "note": "正确主体营业执照。",
                },
                {
                    "document_id": doc_id(6),
                    "grade": 3,
                    "polarity": "contradicts",
                    "relation_type": "cross_document_conflict",
                    "joint_support": True,
                    "joint_group_id": f"eg_{prefix}_r07_cross_subject",
                    "quotes": [company["conflict_name"], company["conflict_code"]],
                    "note": "冲突业绩证明。",
                },
            ],
        ),
        req(
            8,
            name="ISO9001 质量管理体系认证",
            text="投标人具备 ISO9001 质量管理体系认证。",
            source_quote="ISO9001 质量管理体系认证",
            source_page=28,
            category="scoring",
            mandatory=False,
            expected_material_types=["certification"],
            expected_status="expired" if iso9001_expired else "matched",
            evidence=[
                {
                    "document_id": doc_id(2),
                    "grade": 3,
                    "polarity": "contradicts" if iso9001_expired else "supports",
                    "relation_type": "none",
                    "joint_support": False,
                    "quotes": ["ISO 9001:2015", cn_date(iso9001_to)],
                    "note": "有效期按标注。",
                }
            ],
        ),
        req(
            9,
            name="ISO/IEC 27001 信息安全管理体系认证",
            text="投标人具备 ISO/IEC 27001 信息安全管理体系认证。",
            source_quote="ISO/IEC 27001 信息安全管理体系认证",
            source_page=28,
            category="scoring",
            mandatory=False,
            expected_material_types=["certification"],
            expected_status="expired" if iso27001_expired else "matched",
            evidence=[
                {
                    "document_id": doc_id(3),
                    "grade": 3,
                    "polarity": "contradicts" if iso27001_expired else "supports",
                    "relation_type": "none",
                    "joint_support": False,
                    "quotes": ["ISO/IEC 27001:2022", cn_date(iso27001_to)],
                    "note": "有效期按标注。",
                }
            ],
        ),
        req(
            10,
            name="类似项目业绩（日期门槛）",
            text="自2022年1月1日以来类似业绩案例（以合同签订日为准）。",
            source_quote="类似项目业绩（2022年1月1日以后签订）",
            source_page=28,
            category="scoring",
            mandatory=False,
            expected_material_types=["project_experience"],
            expected_status="partially_matched",
            evidence=[
                {
                    "document_id": doc_id(4),
                    "grade": 3,
                    "polarity": "supports",
                    "relation_type": "none",
                    "joint_support": True,
                    "quotes": [good_name, cn_date(good_date)],
                    "note": "跨页：项目名在上页、签订日期在续页。",
                },
                {
                    "document_id": doc_id(5),
                    "grade": 3,
                    "polarity": "contradicts",
                    "relation_type": "none",
                    "joint_support": False,
                    "quotes": [cn_date(bad_date)],
                    "negative_reason": "wrong_time_period",
                    "note": "日期早于门槛。",
                },
            ],
        ),
        req(
            11,
            name=f"{tech_term}与互联带宽",
            text=f"训推节点{tech_term}不低于4800 GB/s，卡间互联带宽不低于900 GB/s。",
            source_quote=f"3.1 训推节点{tech_term}不低于4800 GB/s，卡间互联带宽不低于900 GB/s。",
            source_page=29,
            category="technical",
            mandatory=True,
            expected_material_types=["technical_document"],
            expected_status=tech_expected,
            evidence=[
                {
                    "document_id": doc_id(9),
                    "grade": 3,
                    "polarity": "supports"
                    if tech_expected == "matched"
                    else "contradicts",
                    "relation_type": "none",
                    "joint_support": True,
                    "quotes": [
                        "显存带宽",
                        f"卡间互联带宽 | ≥900 GB/s | {ic_value} GB/s",
                    ],
                    "note": "跨页参数表：显存带宽在上页表、互联带宽在续页无表头文本。",
                }
            ],
        ),
        req(
            12,
            name="加密电子投标文件上传",
            text="加密电子投标文件应在投标截止时间前通过电子交易平台上传。",
            source_quote="3.2 加密电子投标文件应在投标截止时间前通过电子交易平台上传。",
            source_page=36,
            category="submission",
            mandatory=True,
            expected_material_types=["other"],
            expected_status="pending_review",
            evidence=[],
        ),
    ]

    tender_pages: list[dict] = [filler_page(n, "项目背景") for n in range(1, 21)]
    tender_pages.append(
        text_page(
            "资格要求（一）",
            [
                f"1.1 投标人应提供{license_term}，以证明其合法存续并具有独立承担民事责任的能力。"
            ],
        )
    )
    tender_pages.append(
        text_page("资格要求（二）", [f"1.2 投标人应提供{financial_term}。"])
    )
    tender_pages.append(
        text_page(
            "资格要求（三）", ["1.3 投标人应提供2025年以来任意一个月的纳税证明。"]
        )
    )
    tender_pages.append(
        text_page("资格要求（四）", ["1.4 投标人递交投标文件时应提供信用查询截图。"])
    )
    tender_pages.append(
        text_page(
            "资格要求（五）",
            [f"1.5 投标人{personnel_term}应具有信息系统项目管理师（高级）证书。"],
        )
    )
    tender_pages.append(
        text_page(
            "商务要求",
            [
                "1.6 投标人近三年同类项目单项合同金额不低于500万元。",
                "1.7 同一投标主体的名称与统一社会信用代码在营业执照与业绩证明等材料中应保持一致。",
            ],
        )
    )
    # pages 21-26 above (amount+cross share page 26), filler 27? No: count:
    # 20 filler + 6 requirement pages = 26 pages; next page 27 filler, scoring table 28.
    tender_pages.append(filler_page(27, "评分说明补充"))
    tender_pages.append(
        {
            "kind": "table",
            "heading": "评分标准",
            "headers": ["评分项", "条件", "证明材料"],
            "rows": [
                ["ISO9001 质量管理体系认证", "企业实力评分", "认证证书"],
                ["ISO/IEC 27001 信息安全管理体系认证", "企业实力评分", "认证证书"],
                ["ISO45001 职业健康安全管理体系认证", "企业实力评分", "认证证书"],
                [
                    "类似项目业绩（2022年1月1日以后签订）",
                    "每份合同2分，最多4分",
                    "合同协议书",
                ],
            ],
        }
    )
    tender_pages.append(
        text_page(
            "技术要求",
            [f"3.1 训推节点{tech_term}不低于4800 GB/s，卡间互联带宽不低于900 GB/s。"],
        )
    )
    for number in (30, 31, 32, 33, 34, 35):
        tender_pages.append(filler_page(number, "实施与验收"))
    tender_pages.append(
        text_page(
            "提交要求", ["3.2 加密电子投标文件应在投标截止时间前通过电子交易平台上传。"]
        )
    )
    assert len(tender_pages) == 36, len(tender_pages)
    # Fix source pages to actual positions.
    page_by_suffix = {
        "_r01": 21,
        "_r02": 22,
        "_r03": 23,
        "_r04": 24,
        "_r05": 25,
        "_r06": 26,
        "_r07": 26,
        "_r08": 28,
        "_r09": 28,
        "_r10": 28,
        "_r11": 29,
        "_r12": 36,
    }
    for requirement in requirements:
        for marker, page in page_by_suffix.items():
            if requirement["requirement_id"].endswith(marker):
                requirement["source_page"] = page

    tender = {
        "document_id": f"{prefix}_tender",
        "title": f"合成端到端测试招标文件 {suffix}（hard 版，虚构）",
        "file_name": f"synthetic_tender_hard_{suffix}.pdf",
        "local_path": path(f"synthetic_tender_hard_{suffix}.pdf"),
        "pages": tender_pages,
    }
    return {
        "project_id": project_id,
        "split": company["split"],
        "tender": tender,
        "materials": materials,
        "requirements": requirements,
        "scanned_twins": [
            {
                "source_document_id": doc_id(1),
                "output_file_name": f"{doc_id(1)}_scanned_noisy.pdf",
                "gold_quotes": ["营业执照（副本）", company["name"], company["code"]],
                "relative_path": f"evaluation/synthetic_e2e/datasets/synthetic_e2e_v1/pdfs/scanned_noise/{doc_id(1)}_scanned_noisy.pdf",
                "expected_item_type": "scanned_noisy_expectation",
                "source_page": 6,
                "degradation": {
                    "angle_degrees": -2.0,
                    "blur_radius": 1.1,
                    "contrast": 0.85,
                    "downscale": 0.7,
                    "speckle_count": 900,
                },
            }
        ],
    }


def main() -> int:
    facts = json.loads(FACTS_PATH.read_text(encoding="utf-8"))
    existing = {project["project_id"] for project in facts["projects"]}
    for index, company in enumerate(COMPANIES):
        project = build_hard_project(company, index)
        if project["project_id"] in existing:
            print(f"skip existing {project['project_id']}")
            continue
        facts["projects"].append(project)
        print(
            f"added hard {project['project_id']} split={project['split']} tender_pages={len(project['tender']['pages'])}"
        )
    FACTS_PATH.write_text(
        json.dumps(facts, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"projects={len(facts['projects'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
