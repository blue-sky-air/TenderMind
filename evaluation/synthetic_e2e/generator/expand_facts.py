#!/usr/bin/env python3
"""Append five generated synthetic projects (002-006) to facts.v1.json.

The expansion is fact-first and programmatic: each project is a company
profile whose fields (names, codes, certificate validity, contract dates and
amounts, financial completeness, technical responses) drive both the rendered
tender/material pages and the gold evidence quotes.  Tender wording rotates
synonym paraphrases per project so retrieval cannot rely on one fixed phrase.
Re-running is idempotent: projects already present are skipped.
"""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
FACTS_PATH = HERE / "facts.v1.json"
DATASET_PDF_ROOT = "evaluation/synthetic_e2e/datasets/synthetic_e2e_v1/pdfs/projects"

LICENSE_TERMS = [
    "经营主体合法存续证明",
    "主体资格证明文件",
    "法人主体登记证明",
    "营业执照副本",
    "市场主体注册登记证明",
]
FINANCIAL_TERMS = [
    "上一会计年度经审计的财务报告",
    "经审计的财务报表及审计报告",
    "近一个完整会计年度审计报告",
    "合格的年度财务审计报告",
    "经会计师事务所审计的年度财务报告",
]
PERSONNEL_TERMS = [
    "拟任项目经理",
    "拟派项目负责人",
    "项目管理负责人",
    "拟投入的项目经理",
    "项目负责人",
]
TECH_TERMS = [
    "GPU卡显存带宽",
    "加速卡显存带宽",
    "显存带宽",
    "GPU显存带宽",
    "加速卡显存带宽",
]


def cn_date(iso: str) -> str:
    year, month, day = iso.split("-")
    return f"{year} 年 {month} 月 {day} 日"


COMPANIES = [
    {
        "suffix": "002",
        "name": "云启数据服务（演示）有限公司",
        "code": "SYN-DEMO-920002",
        "legal": "演示人员丙",
        "capital": "2,000",
        "founded": "2020-01-10",
        "scope": "软件开发、数据处理和存储支持服务",
        "iso9001": ("SYN-ISO9001-2024-002", "2024-06-01", "2027-05-31"),
        "iso27001": ("SYN-ISO27001-2023-012", "2023-03-01", "2026-12-31"),
        "perf_good": (
            "某省级数据交换平台（虚构演示项目）",
            "SYN-PERF-2024-102",
            "2024-03-10",
            12000000,
        ),
        "perf_bad": (
            "某区政务云迁移项目（虚构演示项目）",
            "SYN-PERF-2021-077",
            "2021-05-01",
            6800000,
        ),
        "conflict_name": "云启数据服务（演示）科技公司",
        "conflict_code": "SYN-DEMO-920099",
        "person": "演示人员丁",
        "financial_full": True,
        "tech": (5200, "满足", 1000, "满足"),
        "split": "dev",
    },
    {
        "suffix": "003",
        "name": "衡川软件开发（演示）有限公司",
        "code": "SYN-DEMO-930003",
        "legal": "演示人员戊",
        "capital": "1,500",
        "founded": "2019-07-22",
        "scope": "软件开发、信息系统集成服务",
        "iso9001": ("SYN-ISO9001-2022-031", "2022-02-01", "2025-01-31"),
        "iso27001": ("SYN-ISO27001-2024-021", "2024-01-15", "2027-01-14"),
        "perf_good": (
            "某高校智慧校园平台（虚构演示项目）",
            "SYN-PERF-2023-118",
            "2023-09-01",
            8600000,
        ),
        "perf_bad": (
            "某县融媒体中心系统（虚构演示项目）",
            "SYN-PERF-2020-045",
            "2020-12-01",
            4200000,
        ),
        "conflict_name": "衡川软件开发（演示）科技有限公司",
        "conflict_code": "SYN-DEMO-930099",
        "person": "演示人员己",
        "financial_full": False,
        "tech": (3200, "负偏离", 800, "负偏离"),
        "split": "dev",
    },
    {
        "suffix": "004",
        "name": "朗润系统集成（演示）有限公司",
        "code": "SYN-DEMO-940004",
        "legal": "演示人员庚",
        "capital": "3,000",
        "founded": "2018-11-05",
        "scope": "信息系统集成、软件开发与技术服务",
        "iso9001": ("SYN-ISO9001-2023-004", "2023-05-10", "2026-05-09"),
        "iso27001": ("SYN-ISO27001-2022-044", "2022-08-01", "2025-07-31"),
        "perf_good": (
            "某市政务服务平台（虚构演示项目）",
            "SYN-PERF-2025-006",
            "2025-01-15",
            15000000,
        ),
        "perf_bad": (
            "某园区网络改造项目（虚构演示项目）",
            "SYN-PERF-2021-063",
            "2021-11-30",
            9000000,
        ),
        "conflict_name": "朗润系统集成（演示）科技公司",
        "conflict_code": "SYN-DEMO-940099",
        "person": "演示人员辛",
        "financial_full": True,
        "tech": (5400, "满足", 1100, "满足"),
        "split": "dev",
    },
    {
        "suffix": "005",
        "name": "嘉禾智能应用（演示）有限公司",
        "code": "SYN-DEMO-950005",
        "legal": "演示人员壬",
        "capital": "800",
        "founded": "2021-04-18",
        "scope": "人工智能应用软件开发、数据处理服务",
        "iso9001": ("SYN-ISO9001-2024-055", "2024-09-01", "2027-08-31"),
        "iso27001": ("SYN-ISO27001-2024-065", "2024-10-01", "2027-09-30"),
        "perf_good": (
            "某媒体内容生产系统（虚构演示项目）",
            "SYN-PERF-2022-210",
            "2022-02-01",
            5000000,
        ),
        "perf_bad": (
            "某企业知识库项目（虚构演示项目）",
            "SYN-PERF-2021-198",
            "2021-12-31",
            7000000,
        ),
        "conflict_name": "嘉禾智能应用（演示）科技有限公司",
        "conflict_code": "SYN-DEMO-950099",
        "person": "演示人员癸",
        "financial_full": False,
        "tech": (4800, "满足", 700, "负偏离"),
        "split": "holdout",
    },
    {
        "suffix": "006",
        "name": "卓见信息技术（演示）有限公司",
        "code": "SYN-DEMO-960006",
        "legal": "演示人员甲二",
        "capital": "5,000",
        "founded": "2017-06-30",
        "scope": "软件开发、信息技术咨询与系统集成服务",
        "iso9001": ("SYN-ISO9001-2021-076", "2021-12-01", "2024-12-31"),
        "iso27001": ("SYN-ISO27001-2024-086", "2024-02-01", "2027-01-31"),
        "perf_good": (
            "某省级应急指挥平台（虚构演示项目）",
            "SYN-PERF-2024-306",
            "2024-12-01",
            20000000,
        ),
        "perf_bad": (
            "某局档案数字化项目（虚构演示项目）",
            "SYN-PERF-2019-240",
            "2019-08-15",
            3600000,
        ),
        "conflict_name": "卓见信息技术（演示）科技有限公司",
        "conflict_code": "SYN-DEMO-960099",
        "person": "演示人员乙二",
        "financial_full": True,
        "tech": (5600, "满足", 1200, "满足"),
        "split": "holdout",
    },
]


def _cert_lines(
    title: str,
    standard: str,
    cert_no: str,
    scope: str,
    issuer_date: str,
    valid_until: str,
    company: dict,
) -> list[str]:
    return [
        title,
        f"认证标准 {standard}",
        f"证书编号 {cert_no}（虚构编号）",
        f"获证组织 {company['name']}",
        f"统一社会信用代码 {company['code']}（虚构）",
        f"认证范围 {scope}",
        f"发证日期 {cn_date(issuer_date)}",
        f"有效期至 {cn_date(valid_until)}",
    ]


def build_project(company: dict, variant_index: int) -> dict:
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
    financial_lines = [
        "2024 年度财务审计报告（合成演示）",
        f"被审计单位 {company['name']}",
        f"统一社会信用代码 {company['code']}（虚构）",
        "会计期间 2024 年 01 月 01 日至 2024 年 12 月 31 日（虚构演示）",
        "审计意见 标准无保留意见（虚构演示）",
        "完整报表及签章页齐全（合成演示）"
        if company["financial_full"]
        else "仅摘要页 | 不含完整报表附注、签章页与注册会计师签字页",
    ]

    materials = [
        {
            "document_id": doc_id(1),
            "title": "营业执照（合成演示）",
            "file_name": f"synthetic_{prefix}_01_business_license.pdf",
            "local_path": path(f"synthetic_{prefix}_01_business_license.pdf"),
            "material_type": "business_license",
            "template_group_id": f"{prefix}_license_template",
            "pages": [
                {
                    "kind": "text",
                    "heading": "营业执照（副本）",
                    "lines": [
                        "营业执照（副本）",
                        f"统一社会信用代码 {company['code']}（虚构编号）",
                        f"名称 {company['name']}",
                        "类型 有限责任公司（虚构演示）",
                        f"法定代表人 {company['legal']}（虚构人物）",
                        f"注册资本 人民币 {company['capital']} 万元（虚构示例）",
                        f"成立日期 {cn_date(company['founded'])}",
                        f"经营范围 {company['scope']}",
                    ],
                }
            ],
        },
        {
            "document_id": doc_id(2),
            "title": "质量管理体系认证证书（合成演示）",
            "file_name": f"synthetic_{prefix}_02_iso9001.pdf",
            "local_path": path(f"synthetic_{prefix}_02_iso9001.pdf"),
            "material_type": "certification",
            "template_group_id": f"{prefix}_iso_template",
            "pages": [
                {
                    "kind": "text",
                    "heading": "质量管理体系认证证书",
                    "lines": _cert_lines(
                        "质量管理体系认证证书（合成演示）",
                        "ISO 9001:2015",
                        iso9001_no,
                        "计算机软硬件系统集成与技术服务",
                        iso9001_from,
                        iso9001_to,
                        company,
                    ),
                }
            ],
        },
        {
            "document_id": doc_id(3),
            "title": "信息安全管理体系认证证书（合成演示）",
            "file_name": f"synthetic_{prefix}_03_iso27001.pdf",
            "local_path": path(f"synthetic_{prefix}_03_iso27001.pdf"),
            "material_type": "certification",
            "template_group_id": f"{prefix}_iso_template",
            "pages": [
                {
                    "kind": "text",
                    "heading": "信息安全管理体系认证证书",
                    "lines": _cert_lines(
                        "信息安全管理体系认证证书（合成演示）",
                        "ISO/IEC 27001:2022",
                        iso27001_no,
                        "软件开发与信息系统运维的信息安全管理",
                        iso27001_from,
                        iso27001_to,
                        company,
                    ),
                }
            ],
        },
        {
            "document_id": doc_id(4),
            "title": "项目业绩证明（合成演示）",
            "file_name": f"synthetic_{prefix}_04_performance_good.pdf",
            "local_path": path(f"synthetic_{prefix}_04_performance_good.pdf"),
            "material_type": "project_experience",
            "template_group_id": f"{prefix}_performance_template",
            "pages": [
                {
                    "kind": "text",
                    "heading": "项目业绩证明",
                    "lines": [
                        "项目业绩证明（合成演示）",
                        f"项目名称 {good_name}",
                        f"合同编号 {good_no}（虚构编号）",
                        f"供应商 {company['name']}",
                        f"统一社会信用代码 {company['code']}（虚构）",
                        f"合同签订日期 {cn_date(good_date)}",
                        f"合同金额 {good_amount:,} 元（虚构示例）",
                        "服务内容 算力调度平台与工具软件交付、系统集成及配套实施服务",
                    ],
                }
            ],
        },
        {
            "document_id": doc_id(5),
            "title": "项目业绩证明（合成演示）",
            "file_name": f"synthetic_{prefix}_05_performance_bad.pdf",
            "local_path": path(f"synthetic_{prefix}_05_performance_bad.pdf"),
            "material_type": "project_experience",
            "template_group_id": f"{prefix}_performance_template",
            "pages": [
                {
                    "kind": "text",
                    "heading": "项目业绩证明",
                    "lines": [
                        "项目业绩证明（合成演示）",
                        f"项目名称 {bad_name}",
                        f"合同编号 {bad_no}（虚构编号）",
                        f"供应商 {company['name']}",
                        f"统一社会信用代码 {company['code']}（虚构）",
                        f"合同签订日期 {cn_date(bad_date)}",
                        f"合同金额 {bad_amount:,} 元（虚构示例）",
                        "服务内容 内容管理平台建设与系统集成服务",
                    ],
                }
            ],
        },
        {
            "document_id": doc_id(6),
            "title": "项目业绩证明（名称冲突变体 | 合成演示）",
            "file_name": f"synthetic_{prefix}_06_performance_conflict.pdf",
            "local_path": path(f"synthetic_{prefix}_06_performance_conflict.pdf"),
            "material_type": "project_experience",
            "template_group_id": f"{prefix}_performance_template",
            "pages": [
                {
                    "kind": "text",
                    "heading": "项目业绩证明",
                    "lines": [
                        "项目业绩证明（合成演示）",
                        f"项目名称 {good_name}",
                        f"合同编号 {good_no}-A（虚构编号）",
                        f"供应商 {company['conflict_name']}",
                        f"统一社会信用代码 {company['conflict_code']}（与营业执照登记编号不一致）",
                        f"合同金额 {good_amount:,} 元（虚构示例）",
                        "服务内容 算力调度平台与工具软件交付、系统集成及配套实施服务",
                    ],
                }
            ],
        },
        {
            "document_id": doc_id(7),
            "title": "人员资质证明（合成演示）",
            "file_name": f"synthetic_{prefix}_07_personnel.pdf",
            "local_path": path(f"synthetic_{prefix}_07_personnel.pdf"),
            "material_type": "personnel_certificate",
            "template_group_id": f"{prefix}_personnel_template",
            "pages": [
                {
                    "kind": "text",
                    "heading": "人员资质证明",
                    "lines": [
                        "人员资质证明（合成演示）",
                        f"姓名 {company['person']}（虚构人物）",
                        f"任职单位 {company['name']}",
                        "岗位/方向 项目负责人 / 系统架构方向（合成演示）",
                        "职业资格证书 信息系统项目管理师（高级）（合成演示名称）",
                        f"证书编号 SYN-PM-2023-{suffix}7（虚构编号）",
                    ],
                }
            ],
        },
        {
            "document_id": doc_id(8),
            "title": "2024 年度财务审计报告（合成演示）",
            "file_name": f"synthetic_{prefix}_08_financial.pdf",
            "local_path": path(f"synthetic_{prefix}_08_financial.pdf"),
            "material_type": "financial_document",
            "template_group_id": f"{prefix}_financial_template",
            "pages": [
                {"kind": "text", "heading": "财务审计报告", "lines": financial_lines}
            ],
        },
        {
            "document_id": doc_id(9),
            "title": "技术参数响应表（合成演示）",
            "file_name": f"synthetic_{prefix}_09_technical.pdf",
            "local_path": path(f"synthetic_{prefix}_09_technical.pdf"),
            "material_type": "technical_document",
            "template_group_id": f"{prefix}_technical_template",
            "pages": [
                {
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
                }
            ],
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
            source_page=1,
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
            source_page=1,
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
                    "note": "财务报告完整性按事实库变体标注。",
                }
            ],
        ),
        req(
            3,
            name="纳税证明",
            text="投标人应提供2025年以来任意一个月的纳税证明。",
            source_quote="1.3 投标人应提供2025年以来任意一个月的纳税证明。",
            source_page=1,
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
            source_page=1,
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
            source_page=1,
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
            name="ISO9001 质量管理体系认证",
            text="投标人具备 ISO9001 质量管理体系认证。",
            source_quote="ISO9001 质量管理体系认证",
            source_page=2,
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
                    "note": "有效期按事实库标注。",
                }
            ],
        ),
        req(
            7,
            name="ISO/IEC 27001 信息安全管理体系认证",
            text="投标人具备 ISO/IEC 27001 信息安全管理体系认证。",
            source_quote="ISO/IEC 27001 信息安全管理体系认证",
            source_page=2,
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
                    "note": "有效期按事实库标注。",
                }
            ],
        ),
        req(
            8,
            name="ISO45001 职业健康安全管理体系认证",
            text="投标人具备 ISO45001 职业健康安全管理体系认证。",
            source_quote="ISO45001 职业健康安全管理体系认证",
            source_page=2,
            category="scoring",
            mandatory=False,
            expected_material_types=["certification"],
            expected_status="missing",
            evidence=[],
        ),
        req(
            9,
            name="类似项目业绩（日期门槛）",
            text="自2022年1月1日以来类似业绩案例（以合同签订日为准）。",
            source_quote="类似项目业绩（2022年1月1日以后签订）",
            source_page=2,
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
            10,
            name="类似项目合同金额",
            text="投标人近三年同类项目单项合同金额不低于500万元。",
            source_quote="1.6 投标人近三年同类项目单项合同金额不低于500万元。",
            source_page=1,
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
                    "note": "合同金额（元）与招标门槛（万元）需换算比较。",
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
                    "note": "另一业绩合同金额作对照证据。",
                },
            ],
        ),
        req(
            11,
            name=f"{tech_term}与互联带宽",
            text=f"训推节点{tech_term}不低于4800 GB/s，卡间互联带宽不低于900 GB/s。",
            source_quote=f"3.1 训推节点{tech_term}不低于4800 GB/s，卡间互联带宽不低于900 GB/s。",
            source_page=3,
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
            name="同一投标主体名称与信用代码一致性",
            text="同一投标主体的名称与统一社会信用代码在营业执照与业绩证明等材料中应保持一致。",
            source_quote="1.7 同一投标主体的名称与统一社会信用代码在营业执照与业绩证明等材料中应保持一致。",
            source_page=1,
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
                    "joint_group_id": f"eg_{prefix}_r12_cross_subject",
                    "quotes": [company["name"], company["code"]],
                    "note": "营业执照登记主体作为基准。",
                },
                {
                    "document_id": doc_id(6),
                    "grade": 3,
                    "polarity": "contradicts",
                    "relation_type": "cross_document_conflict",
                    "joint_support": True,
                    "joint_group_id": f"eg_{prefix}_r12_cross_subject",
                    "quotes": [company["conflict_name"], company["conflict_code"]],
                    "note": "业绩证明供应商名称与信用代码不一致。",
                },
            ],
        ),
    ]

    tender = {
        "document_id": f"{prefix}_tender",
        "title": f"合成端到端测试招标文件 {suffix}（虚构）",
        "file_name": f"synthetic_tender_e2e_{suffix}.pdf",
        "local_path": path(f"synthetic_tender_e2e_{suffix}.pdf"),
        "pages": [
            {
                "kind": "text",
                "heading": "第一章 资格与商务要求",
                "lines": [
                    f"1.1 投标人应提供{license_term}，以证明其合法存续并具有独立承担民事责任的能力。",
                    f"1.2 投标人应提供{financial_term}。",
                    "1.3 投标人应提供2025年以来任意一个月的纳税证明。",
                    "1.4 投标人递交投标文件时应提供信用查询截图。",
                    f"1.5 投标人{personnel_term}应具有信息系统项目管理师（高级）证书。",
                    "1.6 投标人近三年同类项目单项合同金额不低于500万元。",
                    "1.7 同一投标主体的名称与统一社会信用代码在营业执照与业绩证明等材料中应保持一致。",
                ],
            },
            {
                "kind": "table",
                "heading": "第二章 评分标准",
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
            },
            {
                "kind": "text",
                "heading": "第三章 技术要求",
                "lines": [
                    f"3.1 训推节点{tech_term}不低于4800 GB/s，卡间互联带宽不低于900 GB/s。",
                    "3.2 加密电子投标文件应在投标截止时间前通过电子交易平台上传。",
                ],
            },
        ],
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
        project = build_project(company, index)
        if project["project_id"] in existing:
            print(f"skip existing {project['project_id']}")
            continue
        facts["projects"].append(project)
        print(f"added {project['project_id']} split={project['split']}")
    FACTS_PATH.write_text(
        json.dumps(facts, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"projects={len(facts['projects'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
