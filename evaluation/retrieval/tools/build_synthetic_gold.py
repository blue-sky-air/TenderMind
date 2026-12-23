#!/usr/bin/env python3
"""Generate complete synthetic expected labels for retrieval_pilot_v0.

This is an *automatic synthetic reference* (label_source=synthetic_generator),
not a human blind annotation. It reads the existing synthetic material facts and
frozen parsed blocks, builds one judgment for every query x document cell, and
verifies every quoted span against the parsed blocks before writing.

Usage:
    python evaluation/retrieval/tools/build_synthetic_gold.py \
      --dataset evaluation/retrieval/datasets/retrieval_pilot_v0
    # add --write to overwrite judgments.jsonl / queries.jsonl / manifest.json
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import (
    DATASETS_DIR,
    default_blocks_dir,
    load_json,
    load_jsonl,
    load_parsed_document,
    norm_ws,
    write_json,
    write_jsonl,
)

ALL_DOCS = [f"syn_{index:03d}" for index in range(1, 10)]

# Each entry: label -> (block_id, quote, span_type)
DOC_SPANS: dict[str, dict[str, tuple[str, str, str]]] = {
    "syn_001": {
        "title": ("block_0001_0001", "营业执照（副本）", "text"),
        "name": ("block_0001_0028", "星澜智算科技（演示）有限公司", "text"),
        "credit_code": (
            "block_0001_0028",
            "SYNTHETIC-DEMO-910001（虚构编号，非 18 位真实编码）",
            "text",
        ),
        "validity": ("block_0001_0028", "2019 年 03 月 15 日至长期", "text"),
    },
    "syn_002": {
        "title": ("block_0001_0001", "质量管理体系认证证书（合成演示）", "text"),
        "standard": ("block_0001_0031", "ISO 9001:2015", "text"),
        "cert_no": ("block_0001_0031", "SYN-ISO9001-2024-001（虚构编号）", "text"),
        "scope": ("block_0001_0031", "计算机软硬件系统集成与技术服务", "text"),
        "validity": ("block_0001_0031", "2027 年 05 月 31 日", "text"),
        "status": ("block_0001_0031", "有效（参考日期 2025-08-28）", "text"),
        "name": ("block_0001_0031", "星澜智算科技（演示）有限公司", "text"),
        "credit_code": ("block_0001_0031", "SYNTHETIC-DEMO-910001（虚构）", "text"),
    },
    "syn_003": {
        "title": ("block_0001_0001", "信息安全管理体系认证证书（合成演示）", "text"),
        "standard": ("block_0001_0031", "ISO/IEC 27001:2022", "text"),
        "cert_no": ("block_0001_0031", "SYN-ISO27001-2022-007（虚构编号）", "text"),
        "scope": (
            "block_0001_0031",
            "软件开发与信息系统运维的信息安全管理",
            "text",
        ),
        "validity": ("block_0001_0031", "2025 年 06 月 30 日", "text"),
        "status": (
            "block_0001_0031",
            "已过期（参考日期 2025-08-28 晚于有效期截止日）",
            "text",
        ),
        "name": ("block_0001_0031", "星澜智算科技（演示）有限公司", "text"),
        "credit_code": ("block_0001_0031", "SYNTHETIC-DEMO-910001（虚构）", "text"),
    },
    "syn_004": {
        "name": ("block_0001_0030", "星澜智算科技（演示）有限公司", "text"),
        "credit_code": ("block_0001_0030", "SYNTHETIC-DEMO-910001（虚构）", "text"),
        "project_name": (
            "block_0001_0030",
            "某省级媒体内容智能生成平台（虚构演示项目）",
            "text",
        ),
        "contract_date": ("block_0001_0030", "2024 年 08 月 15 日", "text"),
        "acceptance_date": ("block_0001_0030", "2025 年 03 月 20 日", "text"),
        "service": (
            "block_0001_0030",
            "算力调度平台与 AIGCS 工具软件交付、系统集成及配套实施服务",
            "text",
        ),
    },
    "syn_005": {
        "name": ("block_0001_0030", "星澜智算科技（演示）有限公司", "text"),
        "credit_code": ("block_0001_0030", "SYNTHETIC-DEMO-910001（虚构）", "text"),
        "project_name": (
            "block_0001_0030",
            "某市融媒体内容管理平台一期（虚构演示项目）",
            "text",
        ),
        "contract_date": ("block_0001_0030", "2021 年 11 月 20 日", "text"),
        "acceptance_date": ("block_0001_0030", "2022 年 06 月 10 日", "text"),
    },
    "syn_006": {
        "conflict_name": ("block_0001_0030", "星澜智算（演示）科技有限公司", "text"),
        "conflict_code": (
            "block_0001_0030",
            "SYNTHETIC-DEMO-910099（与营业执照登记编号不一致）",
            "text",
        ),
        "contract_date": ("block_0001_0030", "2024 年 08 月 21 日", "text"),
        "service": (
            "block_0001_0030",
            "算力调度平台与 AIGCS 工具软件交付、系统集成及配套实施服务",
            "text",
        ),
    },
    "syn_007": {
        "name": ("block_0001_0030", "星澜智算科技（演示）有限公司", "text"),
        "cert_name": (
            "block_0001_0030",
            "信息系统项目管理师（高级）（合成演示名称）",
            "text",
        ),
        "cert_no": ("block_0001_0030", "SYN-PM-2023-0087（虚构编号）", "text"),
    },
    "syn_008": {
        "name": ("block_0001_0028", "星澜智算科技（演示）有限公司", "text"),
        "credit_code": ("block_0001_0028", "SYNTHETIC-DEMO-910001（虚构）", "text"),
        "period": (
            "block_0001_0028",
            "2024 年 01 月 01 日至 2024 年 12 月 31 日",
            "text",
        ),
        "opinion": ("block_0001_0028", "标准无保留意见（虚构演示）", "text"),
        "summary_limitation": (
            "block_0001_0002",
            "仅摘要页 | 不含完整报表附注、签章页与注册会计师签字页",
            "text",
        ),
    },
    "syn_009": {
        "name": ("block_0001_0006", "星澜智算科技（演示）有限公司", "text"),
        "credit_code": ("block_0001_0006", "SYNTHETIC-DEMO-910001", "text"),
        "gpu_required": ("block_0001_0040", "显存带宽 | ≥4800 GB/s", "table_row"),
        "gpu_response": ("block_0001_0040", "1600 GB/s | 负偏离", "table_row"),
        "interconnect_required": (
            "block_0001_0040",
            "卡间互联带宽 | ≥900 GB/s",
            "table_row",
        ),
        "interconnect_response": ("block_0001_0040", "400 GB/s | 负偏离", "table_row"),
    },
}

NO_EVIDENCE_QUERIES: dict[str, str] = {
    "rq_tender001_r03": "9 份合成材料中没有纳税证明或免税证明，当前材料池未找到证据。",
    "rq_tender001_r04": "9 份合成材料中没有社保缴纳凭据或社保缴费清单，当前材料池未找到证据。",
    "rq_tender001_r06": "9 份合成材料中没有信用中国/中国政府采购网信用查询截图，当前材料池未找到证据。",
    "rq_tender001_r07": "9 份合成材料中没有针对本项目交货/完工时间的响应或承诺材料，当前材料池未找到证据。",
    "rq_tender001_r12": "9 份合成材料中没有处理器主频/核心数响应；syn_009 仅覆盖 GPU 参数，当前材料池未找到证据。",
    "rq_tender001_r13": "9 份合成材料中没有批量复制操作系统功能说明或第三方检测报告，当前材料池未找到证据。",
    "rq_tender001_r18_iso45001": "9 份合成材料中没有 ISO45001 职业健康安全管理体系认证证书，当前材料池未找到证据。",
    "rq_tender001_r21": "材料池中企业材料不包含电子投标文件上传凭证或平台回执，当前材料池未找到证据。",
}

# Query-specific positive/contextual labels. Each row:
# {"document_id", "grade", "polarity", "spans": [span_key...], "relation_type",
#  "joint_support", "group_id", "note", "negative_reason"}
POSITIVE_SPECS: dict[str, list[dict[str, Any]]] = {
    "rq_tender001_r01": [
        {
            "document_id": "syn_001",
            "grade": 3,
            "polarity": "supports",
            "spans": ["title", "name", "credit_code", "validity"],
            "note": "合成营业执照副本载有公司名称、统一社会信用代码及长期营业期限，可直接证明材料要求；材料为虚构演示证照。",
        }
    ],
    "rq_tender001_r02": [
        {
            "document_id": "syn_008",
            "grade": 2,
            "polarity": "supports",
            "spans": ["period", "opinion", "summary_limitation"],
            "note": "会计期间为 2024 年度且意见为标准无保留意见，但仅有摘要页，缺少完整报表附注、签章页与注册会计师签字页，不能单独证明是完整合格报告。",
        }
    ],
    "rq_tender001_r11": [
        {
            "document_id": "syn_009",
            "grade": 3,
            "polarity": "contradicts",
            "spans": [
                "gpu_required",
                "gpu_response",
                "interconnect_required",
                "interconnect_response",
            ],
            "note": "响应显存带宽 1600 GB/s 低于要求 ≥4800 GB/s，卡间互联带宽 400 GB/s 低于要求 ≥900 GB/s，直接证明负偏离。",
        }
    ],
    "rq_tender001_r17": [
        {
            "document_id": "syn_004",
            "grade": 3,
            "polarity": "supports",
            "spans": ["project_name", "contract_date", "service"],
            "note": "合同签订日期为 2024-08-15（晚于 2022-01-01），内容为算力调度平台与 AIGC 工具软件相关服务，可作为类似业绩正向证据。",
        },
        {
            "document_id": "syn_005",
            "grade": 3,
            "polarity": "contradicts",
            "spans": ["project_name", "contract_date", "acceptance_date"],
            "note": "合同签订日期为 2021-11-20，早于 2022-01-01 门槛；即使验收日期 2022-06-10，按“以合同签订日为准”仍不满足。",
        },
        {
            "document_id": "syn_006",
            "grade": 2,
            "polarity": "unknown",
            "spans": ["conflict_name", "conflict_code", "contract_date", "service"],
            "note": "合同签订日期和内容看似符合业绩要求，但供应商名称与统一社会信用代码均与营业执照不一致，项目业绩归属存疑，需主体核验后才能认定。",
        },
    ],
    "rq_tender001_r18_iso9001": [
        {
            "document_id": "syn_002",
            "grade": 3,
            "polarity": "supports",
            "spans": ["title", "standard", "cert_no", "scope", "validity", "status"],
            "note": "ISO 9001:2015 质量管理体系认证证书，认证范围为计算机软硬件系统集成与技术服务，有效期至 2027-05-31，覆盖 2025-08-28 基准日。",
        }
    ],
    "rq_tender001_r18_iso27001": [
        {
            "document_id": "syn_003",
            "grade": 3,
            "polarity": "contradicts",
            "spans": ["title", "standard", "cert_no", "scope", "validity", "status"],
            "note": "ISO/IEC 27001:2022 信息安全管理体系认证证书有效期至 2025-06-30，早于评审基准日 2025-08-28，已过期；该反向证据仍直接决定要求不满足。",
        }
    ],
}

CONTEXTUAL_SPECS: dict[str, list[dict[str, Any]]] = {
    "rq_tender001_cross_subject": [
        {
            "document_id": "syn_001",
            "grade": 3,
            "polarity": "supports",
            "spans": ["name", "credit_code"],
            "relation_type": "cross_document_conflict",
            "joint_support": True,
            "group_id": "eg_cross_subject_conflict",
            "note": "营业执照载明主体名称与统一社会信用代码，作为主体一致性基准证据。",
        },
        {
            "document_id": "syn_006",
            "grade": 3,
            "polarity": "contradicts",
            "spans": ["conflict_name", "conflict_code"],
            "relation_type": "cross_document_conflict",
            "joint_support": True,
            "group_id": "eg_cross_subject_conflict",
            "note": "业绩证明中的供应商名称与统一社会信用代码均与营业执照不一致，构成跨文档主体冲突证据；需与营业执照联合判断。",
        },
        {
            "document_id": "syn_002",
            "grade": 1,
            "polarity": "supports",
            "spans": ["name", "credit_code"],
            "relation_type": "same_entity_check",
            "note": "证书上的名称/代码与营业执照一致，可作为主体一致性背景参考，但没有改变冲突结论。",
        },
        {
            "document_id": "syn_003",
            "grade": 1,
            "polarity": "supports",
            "spans": ["name", "credit_code"],
            "relation_type": "same_entity_check",
            "note": "证书上的名称/代码与营业执照一致，可作为主体一致性背景参考，但没有改变冲突结论。",
        },
        {
            "document_id": "syn_004",
            "grade": 1,
            "polarity": "supports",
            "spans": ["name", "credit_code"],
            "relation_type": "same_entity_check",
            "note": "业绩证明上的名称/代码与营业执照一致，可作为主体一致性背景参考，但没有改变冲突结论。",
        },
        {
            "document_id": "syn_005",
            "grade": 1,
            "polarity": "supports",
            "spans": ["name", "credit_code"],
            "relation_type": "same_entity_check",
            "note": "业绩证明上的名称/代码与营业执照一致，可作为主体一致性背景参考，但没有改变冲突结论。",
        },
        {
            "document_id": "syn_007",
            "grade": 1,
            "polarity": "unknown",
            "spans": ["name"],
            "relation_type": "same_entity_check",
            "note": "仅出现相同公司名称，没有统一社会信用代码，无法完整核验主体一致性。",
        },
        {
            "document_id": "syn_008",
            "grade": 1,
            "polarity": "supports",
            "spans": ["name", "credit_code"],
            "relation_type": "same_entity_check",
            "note": "审计报告摘要上的名称/代码与营业执照一致，可作为主体一致性背景参考，但没有改变冲突结论。",
        },
        {
            "document_id": "syn_009",
            "grade": 1,
            "polarity": "supports",
            "spans": ["name", "credit_code"],
            "relation_type": "same_entity_check",
            "note": "技术响应表上的投标人名称/代码与营业执照一致，可作为主体一致性背景参考，但没有改变冲突结论。",
        },
    ]
}


def _default_negative_reason(
    query: dict[str, Any], doc: dict[str, Any], doc_id: str
) -> str:
    query_id = query["query_id"]
    is_cert_query = query_id.startswith("rq_tender001_r18_")
    if is_cert_query and doc_id in {"syn_002", "syn_003"}:
        return "wrong_certificate_scope"
    return "wrong_scope"


def _build_span(
    doc_id: str,
    span_key: str,
    blocks_by_id: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    block_id, quote, span_type = DOC_SPANS[doc_id][span_key]
    block = blocks_by_id.get(block_id)
    if block is None:
        raise ValueError(f"{doc_id}: block not found: {block_id}")
    if norm_ws(quote) not in norm_ws(block["text"]):
        raise ValueError(
            f"{doc_id}/{span_key}: quote not contiguous in {block_id}: {quote!r}"
        )
    return {
        "page_number": 1,
        "block_ids": [block_id],
        "quote": quote,
        "span_type": span_type,
        "table_coordinates": None,
        "quality_flags": [],
    }


def build_synthetic_gold(dataset_dir: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    manifest = load_json(dataset_dir / "manifest.json")
    queries = load_jsonl(dataset_dir / "queries.jsonl")
    documents = load_jsonl(dataset_dir / "documents.jsonl")
    docs_by_id = {row["document_id"]: row for row in documents}

    blocks_by_doc: dict[str, dict[str, dict[str, Any]]] = {}
    for doc_id in ALL_DOCS:
        record = docs_by_id[doc_id]
        parsed = load_parsed_document(record, default_blocks_dir(manifest["dataset_id"]))
        blocks_by_doc[doc_id] = {
            block.block_id: {"text": block.text, "block_type": block.block_type}
            for page in parsed.pages
            for block in page.blocks
        }

    judgment_rows: list[dict[str, Any]] = []
    updated_queries: list[dict[str, Any]] = []
    version = manifest.get("annotation_guide_version", "1.0.0")

    for query in queries:
        query = dict(query)
        query_id = query["query_id"]
        pool_ids = list(query["pool_document_ids"])
        if set(pool_ids) != set(ALL_DOCS):
            raise ValueError(f"{query_id}: unexpected pool {pool_ids}")
        overrides: dict[str, dict[str, Any]] = {}
        for row in POSITIVE_SPECS.get(query_id, []) + CONTEXTUAL_SPECS.get(query_id, []):
            overrides[row["document_id"]] = row
        if query_id in NO_EVIDENCE_QUERIES and overrides:
            raise ValueError(f"{query_id}: no-evidence query has positive overrides")

        for doc_id in pool_ids:
            doc = docs_by_id[doc_id]
            spec = overrides.get(doc_id)
            if spec is not None:
                grade = int(spec["grade"])
                polarity = spec["polarity"]
                relation_type = spec.get("relation_type", "none")
                joint_support = bool(spec.get("joint_support", False))
                group_id = spec.get("group_id") or f"eg_{query_id}_{doc_id}"
                spans = [
                    _build_span(doc_id, span_key, blocks_by_doc[doc_id])
                    for span_key in spec["spans"]
                ]
                negative_reason = None
                note = spec["note"]
            else:
                grade = 0
                polarity = "unknown"
                relation_type = "none"
                joint_support = False
                group_id = f"eg_{query_id}_{doc_id}"
                spans = []
                negative_reason = _default_negative_reason(query, doc, doc_id)
                note = (
                    "该材料与本条要求无实质关系，作为无关判例标注；"
                    "仅因关键词/材料类型存在于材料池中。"
                )
            judgment_rows.append(
                {
                    "query_id": query_id,
                    "evidence_group_id": group_id,
                    "document_id": doc_id,
                    "document_sha256": doc["sha256"],
                    "relevance_grade": grade,
                    "decision_polarity": polarity,
                    "relation_type": relation_type,
                    "joint_support": joint_support,
                    "spans": spans,
                    "negative_reason": negative_reason,
                    "judgment_status": "adjudicated",
                    "label_source": "synthetic_generator",
                    "annotation_note": note,
                    "annotator_ids": ["synthetic_generator"],
                    "reviewer_id": "synthetic_generator",
                    "annotation_version": version,
                }
            )

        query["annotation_status"] = "generated"
        query["annotator_ids"] = ["synthetic_generator"]
        query["reviewer_id"] = "synthetic_generator"
        query["annotation_version"] = version
        query["pool_document_ids"] = pool_ids
        query["pool_frozen_at"] = query.get("pool_frozen_at") or "2026-12-23"
        query["adjudicator_id"] = "synthetic_generator"
        if query_id in NO_EVIDENCE_QUERIES:
            query["pool_status"] = "no_relevant_evidence_in_pool"
            query["adjudication_note"] = NO_EVIDENCE_QUERIES[query_id]
        else:
            query["pool_status"] = "has_positive_evidence"
            query["adjudication_note"] = (
                "合成生成器自动金标：该 query 在当前材料池中存在等级 2/3 证据。"
            )
        updated_queries.append(query)

    evidence_groups = {(row["query_id"], row["evidence_group_id"]) for row in judgment_rows}
    manifest["label_provenance"] = "synthetic_generator"
    manifest["report_label"] = (
        "合成受控自动金标基线（tender_001 + 9 份合成材料；非人工双盲）"
    )
    manifest["counts"] = {
        "projects": len({query["project_id"] for query in updated_queries}),
        "queries": len(updated_queries),
        "documents": len(documents),
        "evidence_groups": len(evidence_groups),
        "judgments": len(judgment_rows),
    }
    manifest["notes"] = (
        "P0 试标数据集（自动金标版）：judgments 由合成材料生成器事实与 "
        "matching_cases/解析块自动构造（label_source=synthetic_generator），"
        "不是人工双盲标注；用于验证检索管线、指标与后续方案相对比较。"
    )
    return updated_queries, judgment_rows, manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DATASETS_DIR / "retrieval_pilot_v0")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args(argv)

    queries, judgments, manifest = build_synthetic_gold(args.dataset.resolve())
    summary = {
        "dataset_id": manifest["dataset_id"],
        "label_provenance": manifest["label_provenance"],
        "queries": len(queries),
        "judgments": len(judgments),
        "evidence_groups": manifest["counts"]["evidence_groups"],
        "grade_distribution": dict(
            Counter(row["relevance_grade"] for row in judgments)
        ),
        "polarity_distribution": dict(
            Counter(row["decision_polarity"] for row in judgments)
        ),
        "pool_status": dict(Counter(q["pool_status"] for q in queries)),
        "negative_reasons": dict(
            Counter(
                row["negative_reason"]
                for row in judgments
                if row["negative_reason"] is not None
            )
        ),
    }
    if args.write:
        write_jsonl(args.dataset / "queries.jsonl", queries)
        write_jsonl(args.dataset / "judgments.jsonl", judgments)
        write_json(args.dataset / "manifest.json", manifest)
        summary["written"] = True
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
