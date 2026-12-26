#!/usr/bin/env python3
"""Append three LONG synthetic projects (007-009) to facts.v1.json.

Each long project has a ~44-page tender and 10-20 page materials: decisive
evidence pages are buried at varying depths among generic filler pages and
near-duplicate distractor pages (other projects, other amounts, other
parameters).  Tender wording uses rotated synonym paraphrases.  The facts
remain the single source of truth: rendered lines here are exactly the lines
the gold builder later searches for in parsed blocks.
"""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
FACTS_PATH = HERE / "facts.v1.json"
DATASET_PDF_ROOT = "evaluation/synthetic_e2e/datasets/synthetic_e2e_v1/pdfs/projects"

LICENSE_TERMS = [
    "市场主体登记证明",
    "经营主体资格证明",
    "法人登记证明文件",
    "营业执照副本",
    "企业法人营业执照",
]
FINANCIAL_TERMS = [
    "上一完整会计年度审计报告",
    "经审计的财务报告",
    "年度财务审计文件",
    "合格的审计财务报告",
    "经会计师事务所审计的财务报表",
]
PERSONNEL_TERMS = [
    "项目经理",
    "拟派项目负责人",
    "项目管理负责人",
    "拟投入项目经理",
    "项目负责人",
]
TECH_TERMS = [
    "加速卡显存带宽",
    "GPU显存带宽",
    "显存带宽",
    "加速卡显存带宽",
    "GPU卡显存带宽",
]

FILLER_POOL = [
    "本章为项目背景与服务范围的通用说明，不构成资格或评分条款。",
    "服务团队应按照采购人确认的里程碑计划开展工作，按周提交进展报告。",
    "项目实施期间应遵守采购人信息安全管理规定，重要数据变更需书面确认。",
    "双方应建立固定的沟通机制，定期召开项目协调会并形成会议纪要。",
    "交付成果包括系统部署、操作培训和运维手册，验收以双方签署的清单为准。",
    "付款安排按合同约定节点执行，发票与验收材料应保持一致。",
    "承建单位应提供不少于一年的运行维护支持，响应时间按合同附件执行。",
    "本部分条款为模板化通用约定，与具体资格条件无关。",
    "项目涉及的软件著作权与数据使用权按合同正文约定执行。",
    "培训计划应覆盖管理员与普通用户两个层面，培训记录纳入交付物。",
    "质量保障措施包括代码评审、测试验证与上线前检查等环节。",
    "本章所述时间安排为一般性说明，具体以投标文件响应为准。",
]


def cn_date(iso: str) -> str:
    year, month, day = iso.split("-")
    return f"{year} 年 {month} 月 {day} 日"


def filler_page(page_number: int, heading_prefix: str) -> dict:
    start = page_number % len(FILLER_POOL)
    lines = [FILLER_POOL[(start + offset) % len(FILLER_POOL)] for offset in range(6)]
    return {
        "kind": "text",
        "heading": f"{heading_prefix}（第{page_number}页）",
        "lines": lines,
    }


def buried_pages(
    *,
    total_pages: int,
    evidence_page: int,
    evidence_page_spec: dict,
    heading_prefix: str,
    distractors: dict[int, dict] | None = None,
) -> list[dict]:
    pages: list[dict] = []
    for number in range(1, total_pages + 1):
        if number == evidence_page:
            pages.append(evidence_page_spec)
        elif distractors and number in distractors:
            pages.append(distractors[number])
        else:
            pages.append(filler_page(number, heading_prefix))
    return pages


COMPANIES = [
    {
        "suffix": "007",
        "name": "星野云服务（演示）有限公司",
        "code": "SYN-DEMO-970007",
        "legal": "演示人员子",
        "capital": "2,500",
        "founded": "2019-09-12",
        "scope": "软件开发、云计算服务与信息系统集成",
        "iso9001": ("SYN-ISO9001-2024-007", "2024-04-01", "2027-03-31"),
        "iso27001": ("SYN-ISO27001-2024-017", "2024-05-01", "2027-04-30"),
        "perf_good": (
            "某省政务云平台（虚构演示项目）",
            "SYN-PERF-2024-707",
            "2024-06-18",
            12800000,
        ),
        "perf_bad": (
            "某市数据中心搬迁项目（虚构演示项目）",
            "SYN-PERF-2021-704",
            "2021-03-22",
            4200000,
        ),
        "conflict_name": "星野云服务（演示）科技有限公司",
        "conflict_code": "SYN-DEMO-970099",
        "person": "演示人员丑",
        "financial_full": True,
        "tech": (5200, "满足", 1000, "满足"),
        "split": "dev",
    },
    {
        "suffix": "008",
        "name": "天工智联系统（演示）有限公司",
        "code": "SYN-DEMO-980008",
        "legal": "演示人员寅",
        "capital": "1,200",
        "founded": "2020-12-08",
        "scope": "信息系统集成、物联网技术服务",
        "iso9001": ("SYN-ISO9001-2022-008", "2022-02-01", "2025-01-31"),
        "iso27001": ("SYN-ISO27001-2024-028", "2024-03-15", "2027-03-14"),
        "perf_good": (
            "某产业园区网络平台（虚构演示项目）",
            "SYN-PERF-2023-808",
            "2023-10-11",
            8600000,
        ),
        "perf_bad": (
            "某县应急信息系统（虚构演示项目）",
            "SYN-PERF-2020-801",
            "2020-06-30",
            3400000,
        ),
        "conflict_name": "天工智联系统（演示）科技有限公司",
        "conflict_code": "SYN-DEMO-980099",
        "person": "演示人员卯",
        "financial_full": False,
        "tech": (3000, "负偏离", 750, "负偏离"),
        "split": "dev",
    },
    {
        "suffix": "009",
        "name": "晨曦数码科技（演示）有限公司",
        "code": "SYN-DEMO-990009",
        "legal": "演示人员辰",
        "capital": "4,000",
        "founded": "2018-03-19",
        "scope": "软件开发、人工智能应用与数据服务",
        "iso9001": ("SYN-ISO9001-2024-009", "2024-07-01", "2027-06-30"),
        "iso27001": ("SYN-ISO27001-2022-039", "2022-07-01", "2025-06-30"),
        "perf_good": (
            "某省级融媒体平台（虚构演示项目）",
            "SYN-PERF-2024-909",
            "2024-11-05",
            4800000,
        ),
        "perf_bad": (
            "某市档案系统项目（虚构演示项目）",
            "SYN-PERF-2019-901",
            "2019-05-20",
            3600000,
        ),
        "conflict_name": "晨曦数码科技（演示）科技有限公司",
        "conflict_code": "SYN-DEMO-990099",
        "person": "演示人员巳",
        "financial_full": True,
        "tech": (4800, "满足", 700, "负偏离"),
        "split": "holdout",
    },
]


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


def build_long_project(company: dict, variant_index: int) -> dict:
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

    def text_page(heading: str, lines: list[str]) -> dict:
        return {"kind": "text", "heading": heading, "lines": lines}

    materials = [
        {
            "document_id": doc_id(1),
            "title": "营业执照（合成演示）",
            "file_name": f"synthetic_{prefix}_01_business_license_long.pdf",
            "local_path": path(f"synthetic_{prefix}_01_business_license_long.pdf"),
            "material_type": "business_license",
            "template_group_id": f"{prefix}_license_template",
            "pages": buried_pages(
                total_pages=16,
                evidence_page=12,
                heading_prefix="企业介绍",
                evidence_page_spec=text_page(
                    "营业执照（副本）",
                    [
                        "营业执照（副本）",
                        f"统一社会信用代码 {company['code']}（虚构编号）",
                        f"名称 {company['name']}",
                        "类型 有限责任公司（虚构演示）",
                        f"法定代表人 {company['legal']}（虚构人物）",
                        f"注册资本 人民币 {company['capital']} 万元（虚构示例）",
                        f"成立日期 {cn_date(company['founded'])}",
                        f"经营范围 {company['scope']}",
                    ],
                ),
            ),
        },
        {
            "document_id": doc_id(2),
            "title": "质量管理体系认证证书（合成演示）",
            "file_name": f"synthetic_{prefix}_02_iso9001_long.pdf",
            "local_path": path(f"synthetic_{prefix}_02_iso9001_long.pdf"),
            "material_type": "certification",
            "template_group_id": f"{prefix}_iso_template",
            "pages": buried_pages(
                total_pages=10,
                evidence_page=4,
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
            "file_name": f"synthetic_{prefix}_03_iso27001_long.pdf",
            "local_path": path(f"synthetic_{prefix}_03_iso27001_long.pdf"),
            "material_type": "certification",
            "template_group_id": f"{prefix}_iso_template",
            "pages": buried_pages(
                total_pages=12,
                evidence_page=9,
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
            "title": "项目业绩证明（合成演示）",
            "file_name": f"synthetic_{prefix}_04_performance_good_long.pdf",
            "local_path": path(f"synthetic_{prefix}_04_performance_good_long.pdf"),
            "material_type": "project_experience",
            "template_group_id": f"{prefix}_performance_template",
            "pages": buried_pages(
                total_pages=18,
                evidence_page=15,
                heading_prefix="项目业绩材料",
                distractors={
                    14: text_page(
                        "历史项目一览（节选）",
                        [
                            "历史项目一览（合成演示，非本证明页）",
                            "某早期办公自动化项目 合同金额 2,100,000 元 合同签订日期 2020 年 01 月 10 日",
                            "某网站改版项目 合同金额 3,600,000 元 合同签订日期 2021 年 06 月 01 日",
                            "本页仅为项目索引，具体证明以单独合同页为准。",
                        ],
                    )
                },
                evidence_page_spec=text_page(
                    "项目业绩证明",
                    [
                        "项目业绩证明（合成演示）",
                        f"项目名称 {good_name}",
                        f"合同编号 {good_no}（虚构编号）",
                        f"供应商 {company['name']}",
                        f"统一社会信用代码 {company['code']}（虚构）",
                        f"合同签订日期 {cn_date(good_date)}",
                        f"合同金额 {good_amount:,} 元（虚构示例）",
                        "服务内容 云平台建设与系统集成及配套实施服务",
                    ],
                ),
            ),
        },
        {
            "document_id": doc_id(5),
            "title": "项目业绩证明（合成演示）",
            "file_name": f"synthetic_{prefix}_05_performance_bad_long.pdf",
            "local_path": path(f"synthetic_{prefix}_05_performance_bad_long.pdf"),
            "material_type": "project_experience",
            "template_group_id": f"{prefix}_performance_template",
            "pages": buried_pages(
                total_pages=14,
                evidence_page=3,
                heading_prefix="项目业绩材料",
                evidence_page_spec=text_page(
                    "项目业绩证明",
                    [
                        "项目业绩证明（合成演示）",
                        f"项目名称 {bad_name}",
                        f"合同编号 {bad_no}（虚构编号）",
                        f"供应商 {company['name']}",
                        f"统一社会信用代码 {company['code']}（虚构）",
                        f"合同签订日期 {cn_date(bad_date)}",
                        f"合同金额 {bad_amount:,} 元（虚构示例）",
                        "服务内容 系统建设与集成服务",
                    ],
                ),
            ),
        },
        {
            "document_id": doc_id(6),
            "title": "项目业绩证明（名称冲突变体 | 合成演示）",
            "file_name": f"synthetic_{prefix}_06_performance_conflict_long.pdf",
            "local_path": path(f"synthetic_{prefix}_06_performance_conflict_long.pdf"),
            "material_type": "project_experience",
            "template_group_id": f"{prefix}_performance_template",
            "pages": buried_pages(
                total_pages=12,
                evidence_page=10,
                heading_prefix="项目业绩材料",
                evidence_page_spec=text_page(
                    "项目业绩证明",
                    [
                        "项目业绩证明（合成演示）",
                        f"项目名称 {good_name}",
                        f"合同编号 {good_no}-A（虚构编号）",
                        f"供应商 {company['conflict_name']}",
                        f"统一社会信用代码 {company['conflict_code']}（与营业执照登记编号不一致）",
                        f"合同金额 {good_amount:,} 元（虚构示例）",
                        "服务内容 云平台建设与系统集成及配套实施服务",
                    ],
                ),
            ),
        },
        {
            "document_id": doc_id(7),
            "title": "人员资质证明（合成演示）",
            "file_name": f"synthetic_{prefix}_07_personnel_long.pdf",
            "local_path": path(f"synthetic_{prefix}_07_personnel_long.pdf"),
            "material_type": "personnel_certificate",
            "template_group_id": f"{prefix}_personnel_template",
            "pages": buried_pages(
                total_pages=14,
                evidence_page=6,
                heading_prefix="人员材料",
                evidence_page_spec=text_page(
                    "人员资质证明",
                    [
                        "人员资质证明（合成演示）",
                        f"姓名 {company['person']}（虚构人物）",
                        f"任职单位 {company['name']}",
                        "岗位/方向 项目负责人 / 系统架构方向（合成演示）",
                        "职业资格证书 信息系统项目管理师（高级）（合成演示名称）",
                        f"证书编号 SYN-PM-2023-{suffix}7（虚构编号）",
                    ],
                ),
            ),
        },
        {
            "document_id": doc_id(8),
            "title": "2024 年度财务审计报告（合成演示）",
            "file_name": f"synthetic_{prefix}_08_financial_long.pdf",
            "local_path": path(f"synthetic_{prefix}_08_financial_long.pdf"),
            "material_type": "financial_document",
            "template_group_id": f"{prefix}_financial_template",
            "pages": buried_pages(
                total_pages=20,
                evidence_page=18,
                heading_prefix="财务材料",
                distractors={
                    10: {
                        "kind": "table",
                        "heading": "主要财务指标概要（节选）",
                        "headers": ["指标", "数值（虚构）", "说明"],
                        "rows": [
                            ["营业收入", "66,000,000 元", "未经审计概要"],
                            ["总资产", "88,000,000 元", "未经审计概要"],
                        ],
                    }
                },
                evidence_page_spec=text_page(
                    "财务审计报告",
                    [
                        "2024 年度财务审计报告（合成演示）",
                        f"被审计单位 {company['name']}",
                        f"统一社会信用代码 {company['code']}（虚构）",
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
            "title": "技术参数响应表（合成演示）",
            "file_name": f"synthetic_{prefix}_09_technical_long.pdf",
            "local_path": path(f"synthetic_{prefix}_09_technical_long.pdf"),
            "material_type": "technical_document",
            "template_group_id": f"{prefix}_technical_template",
            "pages": buried_pages(
                total_pages=16,
                evidence_page=9,
                heading_prefix="技术材料",
                distractors={
                    5: {
                        "kind": "table",
                        "heading": "外设参数一览（节选）",
                        "headers": ["参数项", "招标要求", "本次合成响应", "结论"],
                        "rows": [
                            ["显示器尺寸", "≥27 英寸", "24 英寸", "负偏离"],
                            ["机箱功耗", "≤500W", "450W", "满足"],
                        ],
                    }
                },
                evidence_page_spec={
                    "kind": "table",
                    "heading": "技术参数响应表",
                    "headers": ["参数项", "招标要求", "本次合成响应", "结论"],
                    "rows": [
                        ["显存带宽", "≥4800 GB/s", f"{bw_value} GB/s", bw_conclusion],
                        [
                            "卡间互联带宽",
                            "≥900 GB/s",
                            f"{ic_value} GB/s",
                            ic_conclusion,
                        ],
                    ],
                },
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
            source_page=28,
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
                    "note": "营业执照载明主体名称与统一社会信用代码。",
                }
            ],
        ),
        req(
            2,
            name=financial_term,
            text=f"投标人应提供{financial_term}。",
            source_quote=f"1.2 投标人应提供{financial_term}。",
            source_page=29,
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
                    "note": "财务报告完整性按变体标注。",
                }
            ],
        ),
        req(
            3,
            name="纳税证明",
            text="投标人应提供2025年以来任意一个月的纳税证明。",
            source_quote="1.3 投标人应提供2025年以来任意一个月的纳税证明。",
            source_page=30,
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
            source_page=31,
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
            source_page=32,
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
                    "quotes": ["信息系统项目管理师（高级）（合成演示名称）"],
                    "note": "人员证书名称对应要求。",
                }
            ],
        ),
        req(
            6,
            name="单项合同金额门槛",
            text="投标人近三年同类项目单项合同金额不低于500万元。",
            source_quote="1.6 投标人近三年同类项目单项合同金额不低于500万元。",
            source_page=33,
            category="business",
            mandatory=True,
            expected_material_types=["project_experience"],
            expected_status="matched" if good_amount >= 5000000 else "mismatch",
            evidence=[
                {
                    "document_id": doc_id(4),
                    "grade": 3,
                    "polarity": "supports" if good_amount >= 5000000 else "contradicts",
                    "relation_type": "none",
                    "joint_support": False,
                    "quotes": [f"{good_amount:,} 元"],
                    "note": "合同金额（元）与门槛（万元）换算比较。",
                },
                {
                    "document_id": doc_id(5),
                    "grade": 3,
                    "polarity": "supports" if bad_amount >= 5000000 else "contradicts",
                    "relation_type": "none",
                    "joint_support": False,
                    "quotes": [f"{bad_amount:,} 元"],
                    "negative_reason": None
                    if bad_amount >= 5000000
                    else "wrong_value_or_unit",
                    "note": "另一业绩合同金额作对照。",
                },
            ],
        ),
        req(
            7,
            name="同一投标主体一致性",
            text="同一投标主体的名称与统一社会信用代码在营业执照与业绩证明等材料中应保持一致。",
            source_quote="1.7 同一投标主体的名称与统一社会信用代码在营业执照与业绩证明等材料中应保持一致。",
            source_page=34,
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
                    "note": "营业执照登记主体作为基准。",
                },
                {
                    "document_id": doc_id(6),
                    "grade": 3,
                    "polarity": "contradicts",
                    "relation_type": "cross_document_conflict",
                    "joint_support": True,
                    "joint_group_id": f"eg_{prefix}_r07_cross_subject",
                    "quotes": [company["conflict_name"], company["conflict_code"]],
                    "note": "业绩证明供应商不一致。",
                },
            ],
        ),
        req(
            8,
            name="ISO9001 质量管理体系认证",
            text="投标人具备 ISO9001 质量管理体系认证。",
            source_quote="ISO9001 质量管理体系认证",
            source_page=35,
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
            source_page=35,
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
            source_page=35,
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
                    "joint_support": False,
                    "quotes": [cn_date(good_date)],
                    "note": "合同签订日期满足门槛。",
                },
                {
                    "document_id": doc_id(5),
                    "grade": 3,
                    "polarity": "contradicts",
                    "relation_type": "none",
                    "joint_support": False,
                    "quotes": [cn_date(bad_date)],
                    "negative_reason": "wrong_time_period",
                    "note": "合同签订日期早于门槛。",
                },
            ],
        ),
        req(
            11,
            name=f"{tech_term}与互联带宽",
            text=f"训推节点{tech_term}不低于4800 GB/s，卡间互联带宽不低于900 GB/s。",
            source_quote=f"3.1 训推节点{tech_term}不低于4800 GB/s，卡间互联带宽不低于900 GB/s。",
            source_page=39,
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
                    "joint_support": False,
                    "quotes": ["显存带宽", f"{bw_value} GB/s"],
                    "note": "响应表数值与门槛比较。",
                }
            ],
        ),
        req(
            12,
            name="处理器主频与核心数",
            text="处理器单颗主频不低于2.1GHz，核心数不少于96核。",
            source_quote="3.2 处理器单颗主频不低于2.1GHz，核心数不少于96核。",
            source_page=40,
            category="technical",
            mandatory=False,
            expected_material_types=["technical_document"],
            expected_status="missing",
            evidence=[],
        ),
        req(
            13,
            name="加密电子投标文件上传",
            text="加密电子投标文件应在投标截止时间前通过电子交易平台上传。",
            source_quote="3.3 加密电子投标文件应在投标截止时间前通过电子交易平台上传。",
            source_page=44,
            category="submission",
            mandatory=True,
            expected_material_types=["other"],
            expected_status="pending_review",
            evidence=[],
        ),
    ]

    tender_pages: list[dict] = []
    for number in range(1, 28):
        tender_pages.append(filler_page(number, "项目背景"))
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
    # page 34 is the cross-subject line above? No: pages list index: 27 filler + 6 pages = 33; add one filler to exceed.
    tender_pages.append(filler_page(34, "资格说明补充"))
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
    for number in (36, 37, 38):
        tender_pages.append(filler_page(number, "评分说明"))
    tender_pages.append(
        text_page(
            "技术要求（一）",
            [f"3.1 训推节点{tech_term}不低于4800 GB/s，卡间互联带宽不低于900 GB/s。"],
        )
    )
    tender_pages.append(
        text_page(
            "技术要求（二）", ["3.2 处理器单颗主频不低于2.1GHz，核心数不少于96核。"]
        )
    )
    for number in (41, 42, 43):
        tender_pages.append(filler_page(number, "实施与验收"))
    tender_pages.append(
        text_page(
            "提交要求", ["3.3 加密电子投标文件应在投标截止时间前通过电子交易平台上传。"]
        )
    )
    assert len(tender_pages) == 44, len(tender_pages)
    # Fix source pages to actual positions: license=28, financial=29, tax=30,
    # credit=31, personnel=32, amount+cross share page 33, scoring table=35.
    # Adjust requirement source_page values accordingly.
    page_map = {"e2e_r01": 28}
    for requirement in requirements:
        if requirement["requirement_id"].endswith("_r01"):
            requirement["source_page"] = 28
        elif requirement["requirement_id"].endswith("_r02"):
            requirement["source_page"] = 29
        elif requirement["requirement_id"].endswith("_r03"):
            requirement["source_page"] = 30
        elif requirement["requirement_id"].endswith("_r04"):
            requirement["source_page"] = 31
        elif requirement["requirement_id"].endswith("_r05"):
            requirement["source_page"] = 32
        elif requirement["requirement_id"].endswith(("_r06", "_r07")):
            requirement["source_page"] = 33
        elif requirement["requirement_id"].endswith(("_r08", "_r09", "_r10")):
            requirement["source_page"] = 35
        elif requirement["requirement_id"].endswith("_r11"):
            requirement["source_page"] = 39
        elif requirement["requirement_id"].endswith("_r12"):
            requirement["source_page"] = 40
        elif requirement["requirement_id"].endswith("_r13"):
            requirement["source_page"] = 44
    _ = page_map

    tender = {
        "document_id": f"{prefix}_tender",
        "title": f"合成端到端测试招标文件 {suffix}（长文档版，虚构）",
        "file_name": f"synthetic_tender_long_{suffix}.pdf",
        "local_path": path(f"synthetic_tender_long_{suffix}.pdf"),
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
                "output_file_name": f"{doc_id(1)}_scanned.pdf",
                "gold_quotes": ["营业执照（副本）", company["name"], company["code"]],
            }
        ],
    }


def main() -> int:
    facts = json.loads(FACTS_PATH.read_text(encoding="utf-8"))
    existing = {project["project_id"] for project in facts["projects"]}
    for index, company in enumerate(COMPANIES):
        project = build_long_project(company, index)
        if project["project_id"] in existing:
            print(f"skip existing {project['project_id']}")
            continue
        facts["projects"].append(project)
        print(
            f"added long {project['project_id']} split={project['split']} tender_pages={len(project['tender']['pages'])}"
        )
    FACTS_PATH.write_text(
        json.dumps(facts, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"projects={len(facts['projects'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
