from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

from fastapi.testclient import TestClient

APP_DIR = (
    Path(__file__).resolve().parents[3]
    / "evaluation"
    / "retrieval"
    / "annotation_app"
)
TOOLS_DIR = APP_DIR.parent / "tools"
for _path in (APP_DIR, TOOLS_DIR):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import exporter  # noqa: E402
import validate_dataset  # noqa: E402

from tests.evaluation.test_retrieval_evaluation import make_fixture_dataset  # noqa: E402


def _load_app_module():
    path = APP_DIR / "server.py"
    spec = importlib.util.spec_from_file_location("p0_annotation_app", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


TOKENS = {"annotator_a": "token-a", "annotator_b": "token-b", "reviewer": "token-r"}


def _make_client(tmp_path: Path):
    dataset_dir = make_fixture_dataset(tmp_path)
    module = _load_app_module()
    app = module.create_app(
        dataset_dir,
        db_path=tmp_path / "annotations.db",
        worksheet_dir=tmp_path / "missing-worksheets",
        blocks_dir=tmp_path / "blocks",
        tokens=TOKENS,
    )
    return TestClient(app), dataset_dir


def _payload(
    *,
    document_id: str = "mat_a",
    grade: int = 3,
    negative_reason: str | None = None,
    quote: str = "营业执照 副本",
    block_ids: list[str] | None = None,
    note: str = "测试备注",
) -> dict:
    if grade == 0:
        return {
            "query_id": "rq_t_001",
            "document_id": document_id,
            "relevance_grade": 0,
            "decision_polarity": "unknown",
            "relation_type": "none",
            "joint_support": False,
            "spans": [],
            "negative_reason": negative_reason or "wrong_scope",
            "annotation_note": note,
        }
    return {
        "query_id": "rq_t_001",
        "document_id": document_id,
        "relevance_grade": grade,
        "decision_polarity": "supports",
        "relation_type": "none",
        "joint_support": False,
        "spans": [
            {
                "page_number": 1,
                "block_ids": block_ids or ["block_0001_0001"],
                "quote": quote,
                "span_type": "text",
                "table_coordinates": None,
                "quality_flags": [],
            }
        ],
        "negative_reason": None,
        "annotation_note": note,
    }


def _headers(token: str) -> dict[str, str]:
    return {"X-Annotation-Token": token}


def test_auth_workspace_and_blind_isolation(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    assert client.get("/").status_code == 200
    assert "证据盲标台" in client.get("/").text
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/api/session").status_code == 401
    assert client.get("/api/session", headers=_headers("bad-token")).status_code == 401

    session_a = client.get("/api/session", headers=_headers(TOKENS["annotator_a"]))
    assert session_a.status_code == 200
    assert session_a.json()["role"] == "annotator_a"

    workspace_a = client.get(
        "/api/workspace", headers=_headers(TOKENS["annotator_a"])
    ).json()
    assert workspace_a["dataset"]["queries"][0]["query_id"] == "rq_t_001"
    assert "mat_a" in {doc["document_id"] for doc in workspace_a["dataset"]["documents"]}
    assert workspace_a["judgments"] == []

    saved = client.put(
        "/api/judgments",
        headers=_headers(TOKENS["annotator_a"]),
        json=_payload(),
    )
    assert saved.status_code == 200, saved.text
    judgment = saved.json()["judgment"]
    assert judgment["owner_role"] == "annotator_a"
    assert judgment["annotation_note"] == "测试备注"

    workspace_a = client.get(
        "/api/workspace", headers=_headers(TOKENS["annotator_a"])
    ).json()
    assert len(workspace_a["judgments"]) == 1
    workspace_b = client.get(
        "/api/workspace", headers=_headers(TOKENS["annotator_b"])
    ).json()
    assert workspace_b["judgments"] == []
    assert (
        client.get("/api/review/workspace", headers=_headers(TOKENS["annotator_a"])).status_code
        == 403
    )


def test_judgment_validation_and_delete(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    headers = _headers(TOKENS["annotator_a"])

    response = client.put(
        "/api/judgments",
        headers=headers,
        json=_payload(grade=0, negative_reason="wrong_scope", note="x")
        | {"negative_reason": None},
    )
    assert response.status_code == 422
    assert "不相关原因" in response.json()["detail"]

    response = client.put(
        "/api/judgments",
        headers=headers,
        json=_payload(quote="完全不存在的引文"),
    )
    assert response.status_code == 422
    assert "引用原文" in response.json()["detail"]

    response = client.put(
        "/api/judgments",
        headers=headers,
        json=_payload(block_ids=["block_missing"]),
    )
    assert response.status_code == 422
    assert "不存在" in response.json()["detail"]

    response = client.put(
        "/api/judgments",
        headers=headers,
        json=_payload(document_id="mat_b", quote="质量管理体系认证证书", grade=2),
    )
    assert response.status_code == 200
    saved = response.json()["judgment"]
    assert saved["relevance_grade"] == 2

    deleted = client.delete(
        f"/api/judgments/rq_t_001/mat_b/{saved['evidence_group_id']}", headers=headers
    )
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True
    workspace = client.get("/api/workspace", headers=headers).json()
    assert workspace["judgments"] == []


def test_pool_review_closure_and_no_evidence_rules(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    headers = _headers(TOKENS["annotator_a"])

    response = client.put(
        "/api/pool-review",
        headers=headers,
        json={
            "query_id": "rq_t_001",
            "pool_status": "no_relevant_evidence_in_pool",
            "checked_all_documents": True,
            "note": "检查完了",
        },
    )
    assert response.status_code == 422
    assert "还有材料未标注" in response.json()["detail"]

    # Mark mat_a grade 1 (contextual) and mat_b grade 0: no grade 2/3 -> allowed.
    client.put(
        "/api/judgments", headers=headers, json=_payload(grade=1, note="背景")
    )
    client.put(
        "/api/judgments",
        headers=headers,
        json=_payload(document_id="mat_b", grade=0, negative_reason="wrong_scope"),
    )
    response = client.put(
        "/api/pool-review",
        headers=headers,
        json={
            "query_id": "rq_t_001",
            "pool_status": "no_relevant_evidence_in_pool",
            "checked_all_documents": False,
            "note": "",
        },
    )
    assert response.status_code == 422
    response = client.put(
        "/api/pool-review",
        headers=headers,
        json={
            "query_id": "rq_t_001",
            "pool_status": "no_relevant_evidence_in_pool",
            "checked_all_documents": True,
            "note": "",
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["pool_review"]["pool_status"] == ("no_relevant_evidence_in_pool")

    # Upgrade mat_a to grade 3; no-evidence claim is now rejected, positive accepted.
    workspace = client.get("/api/workspace", headers=headers).json()
    mat_a_row = next(
        row for row in workspace["judgments"] if row["document_id"] == "mat_a"
    )
    upgrade = _payload(grade=3)
    upgrade["evidence_group_id"] = mat_a_row["evidence_group_id"]
    assert client.put("/api/judgments", headers=headers, json=upgrade).status_code == 200
    response = client.put(
        "/api/pool-review",
        headers=headers,
        json={
            "query_id": "rq_t_001",
            "pool_status": "no_relevant_evidence_in_pool",
            "checked_all_documents": True,
            "note": "x",
        },
    )
    assert response.status_code == 422
    assert "等级 2/3" in response.json()["detail"]
    response = client.put(
        "/api/pool-review",
        headers=headers,
        json={
            "query_id": "rq_t_001",
            "pool_status": "has_positive_evidence",
            "checked_all_documents": True,
            "note": "有证据",
        },
    )
    assert response.status_code == 200
    assert response.json()["pool_review"]["pool_status"] == "has_positive_evidence"


def test_reviewer_compare_accept_edit_and_export(tmp_path: Path) -> None:
    client, dataset_dir = _make_client(tmp_path)
    a_headers = _headers(TOKENS["annotator_a"])
    b_headers = _headers(TOKENS["annotator_b"])
    r_headers = _headers(TOKENS["reviewer"])

    for headers in (a_headers, b_headers):
        assert (
            client.put("/api/judgments", headers=headers, json=_payload(grade=3)).status_code
            == 200
        )
        assert (
            client.put(
                "/api/judgments",
                headers=headers,
                json=_payload(
                    document_id="mat_b",
                    grade=0,
                    negative_reason="wrong_scope",
                ),
            ).status_code
            == 200
        )

    review = client.get("/api/review/workspace", headers=r_headers)
    assert review.status_code == 200
    review_json = review.json()
    progress = review_json["progress"]
    assert progress["a_complete_queries"] == 1
    assert progress["b_complete_queries"] == 1
    assert progress["final_complete_queries"] == 0
    assert progress["queries_with_disagreements"] == []

    accepted = client.post(
        "/api/review/accept-query",
        headers=r_headers,
        json={
            "query_id": "rq_t_001",
            "source_role": "annotator_a",
            "only_agreed": True,
        },
    )
    assert accepted.status_code == 200, accepted.text
    assert set(accepted.json()["copied_document_ids"]) == {"mat_a", "mat_b"}

    review_json = client.get("/api/review/workspace", headers=r_headers).json()
    assert review_json["progress"]["final_complete_queries"] == 1
    final_rows = review_json["judgments"]["adjudicated"]
    assert len(final_rows) == 2

    # Reviewer manually edits the final judgment for mat_a.
    final_mat_a = next(row for row in final_rows if row["document_id"] == "mat_a")
    edited = _payload(note="仲裁：证书有效")
    edited["evidence_group_id"] = final_mat_a["evidence_group_id"]
    response = client.put("/api/judgments", headers=r_headers, json=edited)
    assert response.status_code == 200
    assert response.json()["judgment"]["annotation_note"] == "仲裁：证书有效"

    response = client.put(
        "/api/pool-review",
        headers=r_headers,
        json={
            "query_id": "rq_t_001",
            "pool_status": "has_positive_evidence",
            "checked_all_documents": True,
            "note": "存在关键证据",
        },
    )
    assert response.status_code == 200, response.text

    export_payload = client.get("/api/review/export", headers=r_headers)
    assert export_payload.status_code == 200
    payload = export_payload.json()
    assert payload["stats"]["complete_queries"] == 1
    assert payload["incomplete_queries"] == []
    assert len(payload["judgments"]) == 2
    assert payload["manifest"]["counts"]["judgments"] == 2
    assert payload["queries"][0]["annotation_status"] == "adjudicated"
    assert payload["queries"][0]["reviewer_id"] == "reviewer"

    # Write export and verify the dataset passes the official validator.
    exporter.write_export_payload(dataset_dir, payload)
    validation = validate_dataset.validate_dataset(
        dataset_dir, blocks_dir=tmp_path / "blocks"
    )
    assert validation.ok, validation.errors


def test_reviewer_only_agreed_skips_disagreements(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    a_headers = _headers(TOKENS["annotator_a"])
    b_headers = _headers(TOKENS["annotator_b"])
    r_headers = _headers(TOKENS["reviewer"])

    client.put("/api/judgments", headers=a_headers, json=_payload(grade=3))
    client.put(
        "/api/judgments",
        headers=b_headers,
        json=_payload(grade=3),
    )
    client.put(
        "/api/judgments",
        headers=a_headers,
        json=_payload(document_id="mat_b", grade=0, negative_reason="wrong_scope"),
    )
    client.put(
        "/api/judgments",
        headers=b_headers,
        json=_payload(document_id="mat_b", grade=1, quote="质量管理体系认证证书"),
    )
    review_json = client.get("/api/review/workspace", headers=r_headers).json()
    assert review_json["progress"]["queries_with_disagreements"] == ["rq_t_001"]
    info = review_json["progress"]["per_query"]["rq_t_001"]
    assert info["differing_document_ids"] == ["mat_b"]

    accepted = client.post(
        "/api/review/accept-query",
        headers=r_headers,
        json={
            "query_id": "rq_t_001",
            "source_role": "annotator_a",
            "only_agreed": True,
        },
    )
    assert accepted.status_code == 200
    assert accepted.json()["copied_document_ids"] == ["mat_a"]
    assert accepted.json()["skipped_document_ids"] == ["mat_b"]

    review_json = client.get("/api/review/workspace", headers=r_headers).json()
    info = review_json["progress"]["per_query"]["rq_t_001"]
    assert info["final_missing_document_ids"] == ["mat_b"]

    accepted_doc = client.post(
        "/api/review/accept",
        headers=r_headers,
        json={
            "query_id": "rq_t_001",
            "document_id": "mat_b",
            "source_role": "annotator_b",
        },
    )
    assert accepted_doc.status_code == 200
    adjudicated = accepted_doc.json()["adjudicated"]
    assert len(adjudicated) == 1
    assert adjudicated[0]["relevance_grade"] == 1
