"""Load retrieval dataset + frozen material blocks for the annotation app.

The app is intentionally lightweight: it reads dataset JSON/JSONL and either
the worksheet ``materials_blocks.json`` snapshot or local ParsedDocument cache
files, without importing the main backend or pdfplumber.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATASET_DIR = (
    REPO_ROOT / "evaluation" / "retrieval" / "datasets" / "retrieval_pilot_v0"
)

ROLE_LABELS = {
    "annotator_a": "标注员 A",
    "annotator_b": "标注员 B",
    "reviewer": "仲裁者",
}
ALLOWED_OWNER_ROLES = {"annotator_a", "annotator_b", "adjudicated"}
POLARITIES = {"supports", "contradicts", "mixed", "unknown"}
RELATION_TYPES = {
    "none",
    "joint_support",
    "same_entity_check",
    "cross_document_conflict",
    "corroboration",
    "temporal_update",
}
NEGATIVE_REASONS = {
    "wrong_entity",
    "wrong_scope",
    "expired",
    "wrong_time_period",
    "wrong_value_or_unit",
    "wrong_certificate_scope",
    "similar_project",
    "template_only",
    "keyword_overlap_only",
    "other",
}
SPAN_TYPES = {
    "text",
    "table_row",
    "table_cells",
    "multi_block",
    "cross_page",
    "cross_document",
}
QUALITY_FLAGS = {
    "ocr_suspected",
    "table_warning",
    "split_line",
    "bbox_missing",
    "low_text_quality",
}
POOL_STATUSES = {
    "pending_review",
    "has_positive_evidence",
    "no_relevant_evidence_in_pool",
}
GROUP_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")


class AnnotationError(ValueError):
    """User-facing validation error for the annotation app."""


def normalize_text(text: str) -> str:
    return re.sub(r"[\s\u3000]+", "", text)


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def _blocks_from_snapshot(doc_id: str, snapshot_docs: dict[str, Any]) -> list[dict[str, Any]] | None:
    entry = snapshot_docs.get(doc_id)
    if not entry:
        return None
    pages = []
    for page in entry.get("pages", []):
        blocks = []
        for block in page.get("blocks", []):
            blocks.append(
                {
                    "block_id": block["block_id"],
                    "block_type": block.get("block_type", "text"),
                    "text": block["text"],
                    "warning_codes": list(block.get("warning_codes", [])),
                }
            )
        pages.append({"page_number": int(page["page_number"]), "blocks": blocks})
    return pages


def _blocks_from_parsed_cache(path: Path) -> list[dict[str, Any]]:
    payload = read_json(path)
    pages = []
    for page in payload.get("pages", []):
        page_warning_codes: dict[str, set[str]] = {}
        for warning in page.get("warnings", []):
            for block_id in warning.get("block_ids", []):
                page_warning_codes.setdefault(block_id, set()).add(warning["code"])
        blocks = []
        for block in page.get("blocks", []):
            codes = {
                warning["code"] for warning in block.get("warnings", [])
            } | page_warning_codes.get(block["block_id"], set())
            blocks.append(
                {
                    "block_id": block["block_id"],
                    "block_type": block.get("block_type", "text"),
                    "text": block["text"],
                    "warning_codes": sorted(codes),
                }
            )
        pages.append({"page_number": int(page["page_number"]), "blocks": blocks})
    return pages


def load_annotation_dataset(
    dataset_dir: Path | None = None,
    *,
    worksheet_dir: Path | None = None,
    blocks_dir: Path | None = None,
) -> dict[str, Any]:
    dataset_path = Path(dataset_dir or DEFAULT_DATASET_DIR).resolve()
    if not dataset_path.is_dir():
        raise AnnotationError(f"数据集目录不存在：{dataset_path}")
    manifest = read_json(dataset_path / "manifest.json")
    queries = read_jsonl(dataset_path / "queries.jsonl")
    documents = read_jsonl(dataset_path / "documents.jsonl")
    dataset_id = manifest["dataset_id"]

    worksheet_path = Path(
        worksheet_dir
        or REPO_ROOT / "evaluation" / "retrieval" / "worksheets" / dataset_id
    ).resolve()
    snapshot_docs: dict[str, Any] = {}
    snapshot_path = worksheet_path / "materials_blocks.json"
    if snapshot_path.is_file():
        snapshot = read_json(snapshot_path)
        snapshot_docs = {
            entry["document_id"]: entry for entry in snapshot.get("documents", [])
        }
    cache_dir = Path(
        blocks_dir or REPO_ROOT / "data" / "tmp" / "retrieval" / dataset_id / "blocks"
    ).resolve()

    material_docs: dict[str, dict[str, Any]] = {}
    material_ids: list[str] = []
    for record in documents:
        if record.get("document_role") != "enterprise_material":
            continue
        doc_id = record["document_id"]
        pages = _blocks_from_snapshot(doc_id, snapshot_docs)
        if pages is None:
            cache_path = cache_dir / f"{doc_id}.json"
            if cache_path.is_file():
                pages = _blocks_from_parsed_cache(cache_path)
        if pages is None:
            raise AnnotationError(
                f"缺少材料 {doc_id} 的冻结解析块：请先运行 make_blind_worksheet.py "
                f"生成 {snapshot_path}，或运行 export_parser_blocks.py 生成本地 blocks 缓存。"
            )
        material_docs[doc_id] = {
            "document_id": doc_id,
            "project_id": record["project_id"],
            "title": record.get("title", doc_id),
            "material_type": record.get("material_type"),
            "file_name": record.get("file_name", ""),
            "sha256": record["sha256"],
            "data_origin": record.get("data_origin"),
            "synthetic": bool(record.get("synthetic")),
            "license_note": record.get("license_note", ""),
            "pages": pages,
        }
        material_ids.append(doc_id)

    docs_by_project: dict[str, list[str]] = {}
    for doc in material_docs.values():
        docs_by_project.setdefault(doc["project_id"], []).append(doc["document_id"])

    normalized_queries: list[dict[str, Any]] = []
    for query in queries:
        query = dict(query)
        pool_ids = query.get("pool_document_ids")
        if not pool_ids:
            pool_ids = sorted(docs_by_project.get(query["project_id"], []))
        missing = [doc_id for doc_id in pool_ids if doc_id not in material_docs]
        if missing:
            raise AnnotationError(
                f"query {query['query_id']} 的材料池包含未知材料：{missing}"
            )
        query["pool_document_ids"] = list(pool_ids)
        normalized_queries.append(query)

    return {
        "dataset_dir": str(dataset_path),
        "worksheet_dir": str(worksheet_path),
        "dataset_id": dataset_id,
        "manifest": manifest,
        "queries": normalized_queries,
        "queries_by_id": {query["query_id"]: query for query in normalized_queries},
        "documents": material_docs,
        "material_ids": material_ids,
    }


def dataset_public_payload(dataset: dict[str, Any]) -> dict[str, Any]:
    manifest = dataset["manifest"]
    return {
        "dataset_id": dataset["dataset_id"],
        "report_label": manifest.get("report_label"),
        "status": manifest.get("status"),
        "annotation_guide_version": manifest.get("annotation_guide_version"),
        "evaluation_reference_date": manifest.get("evaluation_reference_date"),
        "evaluation_reference_date_basis": manifest.get(
            "evaluation_reference_date_basis"
        ),
        "source_revision": manifest.get("source_revision"),
        "counts": manifest.get("counts", {}),
        "queries": [
            {
                "query_id": query["query_id"],
                "query_group_id": query.get("query_group_id"),
                "requirement_name": query.get("requirement_name"),
                "requirement_text": query["requirement_text"],
                "source_text": query.get("source_text"),
                "source_page_number": query.get("source_page_number"),
                "category": query.get("category"),
                "mandatory": bool(query.get("mandatory")),
                "package_scope": query.get("package_scope"),
                "expected_material_types": query.get("expected_material_types", []),
                "pool_document_ids": query["pool_document_ids"],
                "atomicity_note": query.get("atomicity_note"),
                "derivation_note": query.get("derivation_note"),
            }
            for query in dataset["queries"]
        ],
        "documents": list(dataset["documents"].values()),
    }


def _blocks_by_page(document: dict[str, Any]) -> dict[int, list[dict[str, Any]]]:
    return {int(page["page_number"]): page["blocks"] for page in document["pages"]}


def validate_spans(
    spans: Any, *, document: dict[str, Any], label: str = "证据片段"
) -> list[dict[str, Any]]:
    if not isinstance(spans, list):
        raise AnnotationError(f"{label}必须是数组")
    pages = _blocks_by_page(document)
    normalized: list[dict[str, Any]] = []
    for index, span in enumerate(spans, start=1):
        prefix = f"{label} #{index}"
        if not isinstance(span, dict):
            raise AnnotationError(f"{prefix} 格式不正确")
        page_number = span.get("page_number")
        if not isinstance(page_number, int) or isinstance(page_number, bool):
            raise AnnotationError(f"{prefix} 缺少有效页码")
        blocks = pages.get(page_number)
        if blocks is None:
            raise AnnotationError(f"{prefix} 页码 {page_number} 不存在")
        block_ids = span.get("block_ids")
        if (
            not isinstance(block_ids, list)
            or not block_ids
            or any(not isinstance(block_id, str) or not block_id for block_id in block_ids)
        ):
            raise AnnotationError(f"{prefix} 需要至少一个原文块")
        if len(set(block_ids)) != len(block_ids):
            raise AnnotationError(f"{prefix} 的原文块不能重复")
        index_by_id = {block["block_id"]: idx for idx, block in enumerate(blocks)}
        missing = [block_id for block_id in block_ids if block_id not in index_by_id]
        if missing:
            raise AnnotationError(f"{prefix} 引用了第 {page_number} 页不存在的块：{missing}")
        positions = [index_by_id[block_id] for block_id in block_ids]
        if positions != sorted(positions):
            raise AnnotationError(f"{prefix} 的原文块需要按阅读顺序排列")
        if positions != list(range(positions[0], positions[-1] + 1)):
            raise AnnotationError(f"{prefix} 的原文块需要是连续块，不能跳块")
        quote = span.get("quote")
        if not isinstance(quote, str) or not normalize_text(quote):
            raise AnnotationError(f"{prefix} 的引用原文不能为空")
        referenced = "".join(
            blocks[idx]["text"] for idx in range(positions[0], positions[-1] + 1)
        )
        if normalize_text(quote) not in normalize_text(referenced):
            raise AnnotationError(
                f"{prefix} 的引用原文与所选块不一致，请直接从原文块点选，不要改写原文"
            )
        span_type = span.get("span_type", "text")
        if span_type not in SPAN_TYPES:
            raise AnnotationError(f"{prefix} 的 span_type 不合法")
        quality_flags = span.get("quality_flags", [])
        if not isinstance(quality_flags, list) or any(
            flag not in QUALITY_FLAGS for flag in quality_flags
        ):
            raise AnnotationError(f"{prefix} 的 quality_flags 不合法")
        table_coordinates = span.get("table_coordinates")
        if table_coordinates is not None and not isinstance(table_coordinates, dict):
            raise AnnotationError(f"{prefix} 的 table_coordinates 必须是对象或 null")
        normalized_span: dict[str, Any] = {
            "page_number": page_number,
            "block_ids": list(block_ids),
            "quote": quote,
            "span_type": span_type,
            "table_coordinates": table_coordinates,
            "quality_flags": list(quality_flags),
        }
        if span.get("normalized_for_search") is not None:
            normalized_span["normalized_for_search"] = span["normalized_for_search"]
        normalized.append(normalized_span)
    return normalized


def validate_judgment_payload(
    dataset: dict[str, Any],
    payload: dict[str, Any],
    *,
    evidence_group_id: str | None = None,
) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise AnnotationError("提交内容必须是 JSON 对象")
    query_id = payload.get("query_id")
    document_id = payload.get("document_id")
    query = dataset["queries_by_id"].get(query_id)
    if query is None:
        raise AnnotationError(f"未知 query_id：{query_id}")
    document = dataset["documents"].get(document_id)
    if document is None:
        raise AnnotationError(f"未知 document_id：{document_id}")
    if document_id not in query["pool_document_ids"]:
        raise AnnotationError("该材料不在此 query 的冻结材料池中")

    grade = payload.get("relevance_grade")
    if not isinstance(grade, int) or isinstance(grade, bool) or grade not in {0, 1, 2, 3}:
        raise AnnotationError("relevance_grade 必须是 0、1、2、3 之一")
    polarity = payload.get("decision_polarity", "unknown")
    if polarity not in POLARITIES:
        raise AnnotationError("decision_polarity 不合法")
    relation_type = payload.get("relation_type", "none")
    if relation_type not in RELATION_TYPES:
        raise AnnotationError("relation_type 不合法")
    joint_support = bool(payload.get("joint_support", False))
    negative_reason = payload.get("negative_reason")
    if negative_reason in {"", None}:
        negative_reason = None
    if negative_reason is not None and negative_reason not in NEGATIVE_REASONS:
        raise AnnotationError("negative_reason 不合法")

    spans = payload.get("spans", [])
    if grade == 0:
        if not negative_reason:
            raise AnnotationError("标为 0（不相关）时，请选择一条不相关原因")
        if spans:
            spans = validate_spans(spans, document=document)
    else:
        if not spans:
            raise AnnotationError("等级 1/2/3 至少需要引用一段原文证据")
        spans = validate_spans(spans, document=document)

    group_id = evidence_group_id or payload.get("evidence_group_id")
    if group_id is None or (isinstance(group_id, str) and not group_id.strip()):
        raise AnnotationError("缺少 evidence_group_id")
    if not isinstance(group_id, str) or not GROUP_ID_RE.match(group_id.strip()):
        raise AnnotationError("evidence_group_id 只能使用字母、数字、下划线、点和短横线")
    group_id = group_id.strip()

    note = payload.get("annotation_note")
    if note is None:
        note = ""
    if not isinstance(note, str):
        raise AnnotationError("annotation_note 必须是文本")
    note = note.strip()
    if not note:
        note = "（未填写补充说明）"

    return {
        "query_id": query_id,
        "document_id": document_id,
        "evidence_group_id": group_id,
        "relevance_grade": grade,
        "decision_polarity": polarity,
        "relation_type": relation_type,
        "joint_support": joint_support,
        "spans": spans,
        "negative_reason": negative_reason,
        "annotation_note": note,
    }


def validate_pool_review_payload(
    dataset: dict[str, Any],
    payload: dict[str, Any],
    *,
    owner_role: str,
    judgments: list[dict[str, Any]],
) -> dict[str, Any]:
    query_id = payload.get("query_id")
    query = dataset["queries_by_id"].get(query_id)
    if query is None:
        raise AnnotationError(f"未知 query_id：{query_id}")
    pool_status = payload.get("pool_status")
    if pool_status not in POOL_STATUSES:
        raise AnnotationError("pool_status 不合法")
    checked = bool(payload.get("checked_all_documents", False))
    note = payload.get("note")
    if note is None:
        note = ""
    if not isinstance(note, str):
        raise AnnotationError("说明必须是文本")
    note = note.strip()

    own_rows = [row for row in judgments if row["query_id"] == query_id]
    grades_by_doc: dict[str, list[int]] = {}
    for row in own_rows:
        grades_by_doc.setdefault(row["document_id"], []).append(row["relevance_grade"])
    pool_ids = set(query["pool_document_ids"])
    max_grade = max((max(grades) for grades in grades_by_doc.values()), default=0)

    if pool_status == "no_relevant_evidence_in_pool":
        if not checked:
            raise AnnotationError("请先确认已逐份检查完整材料池")
        missing_docs = sorted(pool_ids - set(grades_by_doc))
        if missing_docs:
            raise AnnotationError(
                f"还有材料未标注，不能确认无有效证据：{', '.join(missing_docs)}"
            )
        if max_grade >= 2:
            raise AnnotationError("已存在等级 2/3 的证据，不能标记为“材料池中无有效证据”")
        if owner_role == "adjudicated" and not note:
            raise AnnotationError("仲裁确认“无有效证据”时请填写仲裁说明")
    elif pool_status == "has_positive_evidence" and max_grade < 2:
        raise AnnotationError("至少需要一条等级 2/3 的证据，才能确认“存在有效证据”")

    return {
        "query_id": query_id,
        "pool_status": pool_status,
        "checked_all_documents": checked,
        "note": note,
    }


def judgment_signature(row: dict[str, Any]) -> str:
    """Canonical signature ignoring group id/role for A/B agreement preview."""

    spans = sorted(
        (
            span["page_number"],
            tuple(span["block_ids"]),
            normalize_text(span["quote"]),
            span.get("span_type", "text"),
        )
        for span in row.get("spans", [])
    )
    payload = {
        "grade": row["relevance_grade"],
        "polarity": row.get("decision_polarity", "unknown"),
        "relation": row.get("relation_type", "none"),
        "joint": bool(row.get("joint_support", False)),
        "negative_reason": row.get("negative_reason"),
        "spans": spans,
    }
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)


def role_label(role: str) -> str:
    return ROLE_LABELS.get(role, role)
