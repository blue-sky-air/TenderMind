#!/usr/bin/env python3
"""Lightweight standalone annotation app for P0 retrieval blind labeling.

Run locally:
    /path/to/tendermind/python evaluation/retrieval/annotation_app/server.py \
      --host 0.0.0.0 --port 8090

Routes:
- /                       浏览器前端（无构建步骤）
- /api/workspace          标注员 A/B 读取自己的数据与材料原文块
- /api/judgments          保存/修改当前标注员的一条材料判断
- /api/pool-review        保存当前 query 的材料池结论
- /api/review/workspace   仲裁者查看 A/B 对比与进度
- /api/review/accept*     仲裁者采用 A 或 B 的结果
- /api/review/export      仲裁者导出 adjudicated 数据集 JSON
"""

from __future__ import annotations

import argparse
import os
import secrets
import socket
import sys
from collections import defaultdict
from pathlib import Path
from typing import Annotated, Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from dataset_loader import (
    DEFAULT_DATASET_DIR,
    AnnotationError,
    dataset_public_payload,
    judgment_signature,
    load_annotation_dataset,
    role_label,
    validate_judgment_payload,
    validate_pool_review_payload,
)
from exporter import build_export_payload
from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from storage import AnnotationStore

REPO_ROOT = HERE.parents[2]
DEFAULT_DB_PATH = REPO_ROOT / "data" / "tmp" / "annotation_app" / "annotations.db"
DEFAULT_STATIC_DIR = HERE / "static"


def _env_tokens() -> dict[str, str]:
    return {
        "annotator_a": os.environ.get("ANNOTATION_TOKEN_A", "").strip(),
        "annotator_b": os.environ.get("ANNOTATION_TOKEN_B", "").strip(),
        "reviewer": os.environ.get("ANNOTATION_TOKEN_REVIEWER", "").strip(),
    }


def _annotator_progress(
    dataset: dict[str, Any],
    judgments: list[dict[str, Any]],
    pool_reviews: list[dict[str, Any]],
) -> dict[str, Any]:
    rows_by_query: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in judgments:
        rows_by_query[row["query_id"]].append(row)
    review_by_query = {row["query_id"]: row for row in pool_reviews}
    per_query: dict[str, Any] = {}
    completed = 0
    for query in dataset["queries"]:
        query_id = query["query_id"]
        rows = rows_by_query.get(query_id, [])
        grades_by_doc: dict[str, list[int]] = defaultdict(list)
        for row in rows:
            grades_by_doc[row["document_id"]].append(row["relevance_grade"])
        pool = list(query["pool_document_ids"])
        reviewed = [doc_id for doc_id in pool if doc_id in grades_by_doc]
        complete = len(reviewed) == len(pool)
        if complete:
            completed += 1
        per_query[query_id] = {
            "reviewed_document_ids": reviewed,
            "reviewed_count": len(reviewed),
            "total_documents": len(pool),
            "complete": complete,
            "max_grade_by_document": {
                doc_id: max(grades) for doc_id, grades in grades_by_doc.items()
            },
            "pool_review": review_by_query.get(query_id),
        }
    return {
        "total_queries": len(dataset["queries"]),
        "completed_queries": completed,
        "per_query": per_query,
    }


def _group_rows_by_role_doc(
    rows: list[dict[str, Any]],
) -> dict[str, dict[str, list[str]]]:
    signatures: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        signatures[row["query_id"]][row["document_id"]].append(judgment_signature(row))
    return signatures


def _review_workspace(dataset: dict[str, Any], store: AnnotationStore) -> dict[str, Any]:
    rows = {role: store.list_judgments(owner_role=role) for role in ("annotator_a", "annotator_b", "adjudicated")}
    reviews = {
        role: {row["query_id"]: row for row in store.list_pool_reviews(owner_role=role)}
        for role in ("annotator_a", "annotator_b", "adjudicated")
    }
    sig_a = _group_rows_by_role_doc(rows["annotator_a"])
    sig_b = _group_rows_by_role_doc(rows["annotator_b"])
    per_query: dict[str, Any] = {}
    a_complete = b_complete = final_complete = 0
    disagreement_queries: list[str] = []
    for query in dataset["queries"]:
        query_id = query["query_id"]
        pool = list(query["pool_document_ids"])
        docs_a = sig_a.get(query_id, {})
        docs_b = sig_b.get(query_id, {})
        docs_final = {
            row["document_id"]
            for row in rows["adjudicated"]
            if row["query_id"] == query_id
        }
        a_missing = [doc_id for doc_id in pool if doc_id not in docs_a]
        b_missing = [doc_id for doc_id in pool if doc_id not in docs_b]
        final_missing = [doc_id for doc_id in pool if doc_id not in docs_final]
        diffs = [
            doc_id
            for doc_id in pool
            if sorted(docs_a.get(doc_id, [])) != sorted(docs_b.get(doc_id, []))
        ]
        a_done = not a_missing
        b_done = not b_missing
        final_done = not final_missing
        if a_done:
            a_complete += 1
        if b_done:
            b_complete += 1
        if final_done:
            final_complete += 1
        if diffs:
            disagreement_queries.append(query_id)
        review_a = reviews["annotator_a"].get(query_id)
        review_b = reviews["annotator_b"].get(query_id)
        review_final = reviews["adjudicated"].get(query_id)
        per_query[query_id] = {
            "a_complete": a_done,
            "b_complete": b_done,
            "final_complete": final_done,
            "a_missing_document_ids": a_missing,
            "b_missing_document_ids": b_missing,
            "final_missing_document_ids": final_missing,
            "differing_document_ids": diffs,
            "all_documents_agreed": not diffs and not a_missing and not b_missing,
            "pool_review_a": review_a,
            "pool_review_b": review_b,
            "pool_review_final": review_final,
            "pool_review_agreed": (
                review_a is not None
                and review_b is not None
                and review_a["pool_status"] == review_b["pool_status"]
            ),
        }
    return {
        "role": "reviewer",
        "role_label": role_label("reviewer"),
        "dataset": dataset_public_payload(dataset),
        "judgments": rows,
        "pool_reviews": reviews,
        "progress": {
            "total_queries": len(dataset["queries"]),
            "a_complete_queries": a_complete,
            "b_complete_queries": b_complete,
            "final_complete_queries": final_complete,
            "queries_with_disagreements": disagreement_queries,
            "per_query": per_query,
        },
    }


def create_app(
    dataset_dir: Path | None = None,
    *,
    db_path: Path | None = None,
    worksheet_dir: Path | None = None,
    blocks_dir: Path | None = None,
    tokens: dict[str, str] | None = None,
    static_dir: Path | None = None,
) -> FastAPI:
    resolved_dataset = Path(
        dataset_dir or os.environ.get("ANNOTATION_DATASET") or DEFAULT_DATASET_DIR
    )
    resolved_db = Path(
        db_path or os.environ.get("ANNOTATION_DB_PATH") or DEFAULT_DB_PATH
    )
    resolved_worksheet = worksheet_dir or (
        Path(os.environ["ANNOTATION_WORKSHEET_DIR"])
        if os.environ.get("ANNOTATION_WORKSHEET_DIR")
        else None
    )
    resolved_blocks = blocks_dir or (
        Path(os.environ["ANNOTATION_BLOCKS_DIR"])
        if os.environ.get("ANNOTATION_BLOCKS_DIR")
        else None
    )
    dataset = load_annotation_dataset(
        resolved_dataset,
        worksheet_dir=resolved_worksheet,
        blocks_dir=resolved_blocks,
    )
    store = AnnotationStore(resolved_db)
    token_map = store.resolve_tokens(tokens if tokens is not None else _env_tokens())
    version = dataset["manifest"].get("annotation_guide_version", "1.0.0")
    static_path = Path(static_dir or DEFAULT_STATIC_DIR)
    public_dataset = dataset_public_payload(dataset)

    app = FastAPI(title="TenderMind P0 标注台", version="1.0.0")
    app.state.dataset = dataset
    app.state.store = store
    app.state.tokens = token_map
    app.state.public_dataset = public_dataset

    def require_role(request: Request) -> str:
        token = request.headers.get("X-Annotation-Token") or request.query_params.get("token")
        if not token:
            raise HTTPException(status_code=401, detail="缺少访问 token，请使用标注链接")
        for role, expected in app.state.tokens.items():
            if secrets.compare_digest(token, expected):
                return role
        raise HTTPException(status_code=401, detail="访问 token 无效，请联系组织者获取新链接")

    def require_reviewer(request: Request) -> str:
        role = require_role(request)
        if role != "reviewer":
            raise HTTPException(status_code=403, detail="仅仲裁者链接可访问此页面")
        return role

    def owner_role_for(role: str) -> str:
        return "adjudicated" if role == "reviewer" else role

    @app.middleware("http")
    async def no_cache(request: Request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    if (static_path).is_dir():
        app.mount("/static", StaticFiles(directory=str(static_path)), name="static")

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(static_path / "index.html")

    @app.get("/favicon.svg")
    def favicon() -> FileResponse:
        return FileResponse(static_path / "favicon.svg")

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "dataset_id": dataset["dataset_id"]}

    @app.get("/api/session")
    def session(request: Request) -> dict[str, Any]:
        role = require_role(request)
        if role == "reviewer":
            review = _review_workspace(dataset, store)
            progress = {
                "total_queries": review["progress"]["total_queries"],
                "a_complete_queries": review["progress"]["a_complete_queries"],
                "b_complete_queries": review["progress"]["b_complete_queries"],
                "final_complete_queries": review["progress"]["final_complete_queries"],
                "queries_with_disagreements": len(
                    review["progress"]["queries_with_disagreements"]
                ),
            }
        else:
            judgments = store.list_judgments(owner_role=role)
            pool_reviews = store.list_pool_reviews(owner_role=role)
            progress = _annotator_progress(dataset, judgments, pool_reviews)
        return {
            "role": role,
            "role_label": role_label(role),
            "dataset_id": dataset["dataset_id"],
            "report_label": dataset["manifest"].get("report_label"),
            "dataset_status": dataset["manifest"].get("status"),
            "annotation_guide_version": version,
            "progress": progress,
        }

    @app.get("/api/workspace")
    def workspace(request: Request) -> dict[str, Any]:
        role = require_role(request)
        if role == "reviewer":
            raise HTTPException(
                status_code=403, detail="仲裁者请使用 /api/review/workspace"
            )
        judgments = store.list_judgments(owner_role=role)
        pool_reviews = store.list_pool_reviews(owner_role=role)
        return {
            "role": role,
            "role_label": role_label(role),
            "dataset": public_dataset,
            "judgments": judgments,
            "pool_reviews": pool_reviews,
            "progress": _annotator_progress(dataset, judgments, pool_reviews),
        }

    @app.put("/api/judgments")
    def save_judgment(
        request: Request, payload: Annotated[dict[str, Any], Body()]
    ) -> dict[str, Any]:
        role = require_role(request)
        owner_role = owner_role_for(role)
        query_id = payload.get("query_id")
        document_id = payload.get("document_id")
        if role == "reviewer":
            status = payload.get("judgment_status", "adjudicated")
            if status not in {"adjudicated", "uncertain"}:
                raise HTTPException(status_code=422, detail="仲裁结果状态只能是 adjudicated 或 uncertain")
        else:
            status = "draft"
        try:
            group_id = payload.get("evidence_group_id") or store.next_group_id(
                owner_role, str(query_id), str(document_id)
            )
            normalized = validate_judgment_payload(
                dataset, payload, evidence_group_id=group_id
            )
            saved = store.upsert_judgment(
                normalized,
                owner_role=owner_role,
                judgment_status=status,
                annotation_version=version,
            )
        except AnnotationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"judgment": saved}

    @app.delete("/api/judgments/{query_id}/{document_id}/{evidence_group_id}")
    def delete_judgment(
        query_id: str,
        document_id: str,
        evidence_group_id: str,
        request: Request,
    ) -> dict[str, Any]:
        role = require_role(request)
        owner_role = owner_role_for(role)
        deleted = store.delete_judgment(
            owner_role=owner_role,
            query_id=query_id,
            document_id=document_id,
            evidence_group_id=evidence_group_id,
        )
        return {"deleted": deleted}

    @app.put("/api/pool-review")
    def save_pool_review(
        request: Request, payload: Annotated[dict[str, Any], Body()]
    ) -> dict[str, Any]:
        role = require_role(request)
        owner_role = owner_role_for(role)
        try:
            own_judgments = store.list_judgments(owner_role=owner_role)
            normalized = validate_pool_review_payload(
                dataset,
                payload,
                owner_role=owner_role,
                judgments=own_judgments,
            )
            saved = store.upsert_pool_review(owner_role=owner_role, record=normalized)
        except AnnotationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        judgments = store.list_judgments(owner_role=owner_role)
        pool_reviews = store.list_pool_reviews(owner_role=owner_role)
        return {
            "pool_review": saved,
            "progress": _annotator_progress(dataset, judgments, pool_reviews),
        }

    @app.get("/api/review/workspace")
    def review_workspace(request: Request) -> dict[str, Any]:
        require_reviewer(request)
        return _review_workspace(dataset, store)

    @app.post("/api/review/accept")
    def review_accept(
        request: Request, payload: Annotated[dict[str, Any], Body()]
    ) -> dict[str, Any]:
        require_reviewer(request)
        query_id = payload.get("query_id")
        document_id = payload.get("document_id")
        source_role = payload.get("source_role")
        if source_role not in {"annotator_a", "annotator_b"}:
            raise HTTPException(status_code=422, detail="source_role 必须是 annotator_a 或 annotator_b")
        query = dataset["queries_by_id"].get(query_id)
        if query is None:
            raise HTTPException(status_code=404, detail="未知 query")
        if document_id not in query["pool_document_ids"]:
            raise HTTPException(status_code=422, detail="材料不在此 query 的冻结材料池中")
        rows = [
            row
            for row in store.list_judgments(owner_role=source_role, query_id=query_id)
            if row["document_id"] == document_id
        ]
        if not rows:
            raise HTTPException(status_code=404, detail=f"{role_label(source_role)}尚未标注这份材料")
        records = [
            {
                "query_id": row["query_id"],
                "document_id": row["document_id"],
                "evidence_group_id": row["evidence_group_id"],
                "relevance_grade": row["relevance_grade"],
                "decision_polarity": row["decision_polarity"],
                "relation_type": row["relation_type"],
                "joint_support": row["joint_support"],
                "spans": row["spans"],
                "negative_reason": row["negative_reason"],
                "annotation_note": row["annotation_note"],
            }
            for row in rows
        ]
        saved = store.replace_document_judgments(
            owner_role="adjudicated",
            query_id=query_id,
            document_id=document_id,
            records=records,
            judgment_status="adjudicated",
            annotation_version=version,
        )
        return {
            "adjudicated": [
                row for row in saved if row["document_id"] == document_id
            ]
        }

    @app.post("/api/review/accept-query")
    def review_accept_query(
        request: Request, payload: Annotated[dict[str, Any], Body()]
    ) -> dict[str, Any]:
        require_reviewer(request)
        query_id = payload.get("query_id")
        source_role = payload.get("source_role")
        only_agreed = bool(payload.get("only_agreed", False))
        if source_role not in {"annotator_a", "annotator_b"}:
            raise HTTPException(status_code=422, detail="source_role 必须是 annotator_a 或 annotator_b")
        query = dataset["queries_by_id"].get(query_id)
        if query is None:
            raise HTTPException(status_code=404, detail="未知 query")
        rows_all = store.list_judgments(query_id=query_id)
        a_sig = _group_rows_by_role_doc(
            [row for row in rows_all if row["owner_role"] == "annotator_a"]
        ).get(query_id, {})
        b_sig = _group_rows_by_role_doc(
            [row for row in rows_all if row["owner_role"] == "annotator_b"]
        ).get(query_id, {})
        copied: list[str] = []
        skipped: list[str] = []
        for doc_id in query["pool_document_ids"]:
            if only_agreed and sorted(a_sig.get(doc_id, [])) != sorted(b_sig.get(doc_id, [])):
                skipped.append(doc_id)
                continue
            rows = [
                row
                for row in rows_all
                if row["owner_role"] == source_role
                and row["query_id"] == query_id
                and row["document_id"] == doc_id
            ]
            if not rows:
                skipped.append(doc_id)
                continue
            records = [
                {
                    "query_id": row["query_id"],
                    "document_id": row["document_id"],
                    "evidence_group_id": row["evidence_group_id"],
                    "relevance_grade": row["relevance_grade"],
                    "decision_polarity": row["decision_polarity"],
                    "relation_type": row["relation_type"],
                    "joint_support": row["joint_support"],
                    "spans": row["spans"],
                    "negative_reason": row["negative_reason"],
                    "annotation_note": row["annotation_note"],
                }
                for row in rows
            ]
            store.replace_document_judgments(
                owner_role="adjudicated",
                query_id=query_id,
                document_id=doc_id,
                records=records,
                judgment_status="adjudicated",
                annotation_version=version,
            )
            copied.append(doc_id)
        return {"copied_document_ids": copied, "skipped_document_ids": skipped}

    @app.post("/api/review/accept-pool")
    def review_accept_pool(
        request: Request, payload: Annotated[dict[str, Any], Body()]
    ) -> dict[str, Any]:
        require_reviewer(request)
        query_id = payload.get("query_id")
        source_role = payload.get("source_role")
        if source_role not in {"annotator_a", "annotator_b"}:
            raise HTTPException(status_code=422, detail="source_role 必须是 annotator_a 或 annotator_b")
        source_reviews = store.list_pool_reviews(
            owner_role=source_role, query_id=query_id
        )
        if not source_reviews:
            raise HTTPException(status_code=404, detail=f"{role_label(source_role)}尚未提交材料池结论")
        source = source_reviews[0]
        try:
            normalized = validate_pool_review_payload(
                dataset,
                {
                    "query_id": query_id,
                    "pool_status": source["pool_status"],
                    "checked_all_documents": source["checked_all_documents"],
                    "note": source["note"] or f"采用{role_label(source_role)}的全池检查结论",
                },
                owner_role="adjudicated",
                judgments=store.list_judgments(owner_role="adjudicated"),
            )
        except AnnotationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        saved = store.upsert_pool_review(owner_role="adjudicated", record=normalized)
        return {"pool_review": saved}

    @app.get("/api/review/export")
    def review_export(request: Request) -> dict[str, Any]:
        require_reviewer(request)
        return build_export_payload(dataset, store)

    return app


def _lan_address() -> str | None:
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect(("8.8.8.8", 80))
            return sock.getsockname()[0]
        finally:
            sock.close()
    except OSError:
        return None


def _banner(
    tokens: dict[str, str], host: str, port: int, public_url: str | None
) -> str:
    lan = _lan_address() if host in {"0.0.0.0", "::"} else None
    if public_url:
        base = public_url.rstrip("/")
        lines = [f"访问地址：{base}"]
    else:
        base = f"http://{lan}:{port}" if lan else f"http://127.0.0.1:{port}"
        lines = [f"本机地址：http://127.0.0.1:{port}"]
        if lan:
            lines.append(f"局域网/远程地址：http://{lan}:{port}")
    lines.append("可用链接：")
    for role in ("annotator_a", "annotator_b", "reviewer"):
        lines.append(f"  {role_label(role):<4}  {base}/?token={tokens[role]}")
    lines.append("")
    lines.append("提示：标注员 A/B 只能看到自己的答案；仲裁者链接可查看对比与导出，请仅发给负责人。")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default=os.environ.get("ANNOTATION_HOST", "0.0.0.0"))
    parser.add_argument(
        "--port", type=int, default=int(os.environ.get("ANNOTATION_PORT", "8090"))
    )
    parser.add_argument("--dataset", type=Path, default=None)
    parser.add_argument("--db", type=Path, default=None)
    parser.add_argument("--worksheet-dir", type=Path, default=None)
    parser.add_argument("--blocks-dir", type=Path, default=None)
    parser.add_argument("--public-url", default=os.environ.get("ANNOTATION_PUBLIC_URL", ""))
    args = parser.parse_args(argv)

    app = create_app(
        args.dataset,
        db_path=args.db,
        worksheet_dir=args.worksheet_dir,
        blocks_dir=args.blocks_dir,
    )
    print(_banner(app.state.tokens, args.host, args.port, args.public_url or None), flush=True)
    print(flush=True)
    import uvicorn

    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
