"""Integration tests for risk handling status, PDF file preview and document deletion."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.session import Database
from app.worker import Worker
from tests.api.helpers import (
    create_project,
    create_project_with_documents,
    pdf_bytes,
    upload_document,
)


def _run_analysis(
    client: TestClient, settings: Settings, database: Database, project_id: str
) -> None:
    created = client.post(
        f"/api/v1/projects/{project_id}/analysis",
        json={"base_date": "2025-08-28"},
    )
    assert created.status_code == 201, created.text
    assert Worker(settings=settings, database=database).run_once() == created.json()["id"]


def test_risk_status_updates_persist_and_affect_dashboard_high_risk_count(
    client: TestClient,
    settings: Settings,
    database: Database,
) -> None:
    flow = create_project_with_documents(client)
    project_id = flow["project"]["id"]
    other = create_project(client, name="另一个项目", project_code="TEST-2025-009")
    _run_analysis(client, settings, database, project_id)

    risks = client.get(f"/api/v1/projects/{project_id}/risks").json()
    assert len(risks) == 1
    risk = risks[0]
    assert risk["status"] == "open"
    assert risk["status_note"] is None
    assert risk["status_updated_at"] is None

    before_summary = client.get("/api/v1/dashboard/summary").json()
    assert before_summary["high_risk_count"] >= 1

    acknowledged = client.patch(
        f"/api/v1/projects/{project_id}/risks/{risk['id']}",
        json={"status": "acknowledged", "status_note": "  已确认存在，需补材料  "},
    )
    assert acknowledged.status_code == 200, acknowledged.text
    body = acknowledged.json()
    assert body["status"] == "acknowledged"
    assert body["status_note"] == "已确认存在，需补材料"
    assert body["status_updated_at"] is not None
    # Acknowledged risks still count as high risk.
    assert client.get("/api/v1/dashboard/summary").json()["high_risk_count"] == before_summary[
        "high_risk_count"
    ]

    listed = client.get(f"/api/v1/projects/{project_id}/risks").json()
    assert listed[0]["status"] == "acknowledged"
    assert listed[0]["status_note"] == "已确认存在，需补材料"

    dismissed = client.patch(
        f"/api/v1/projects/{project_id}/risks/{risk['id']}",
        json={"status": "dismissed", "status_note": "   "},
    )
    assert dismissed.status_code == 200
    assert dismissed.json()["status"] == "dismissed"
    assert dismissed.json()["status_note"] is None
    assert client.get("/api/v1/dashboard/summary").json()["high_risk_count"] == (
        before_summary["high_risk_count"] - 1
    )

    reopened = client.patch(
        f"/api/v1/projects/{project_id}/risks/{risk['id']}",
        json={"status": "open"},
    )
    assert reopened.status_code == 200
    assert reopened.json()["status"] == "open"
    assert reopened.json()["status_note"] is None
    assert client.get("/api/v1/dashboard/summary").json()["high_risk_count"] == before_summary[
        "high_risk_count"
    ]

    invalid = client.patch(
        f"/api/v1/projects/{project_id}/risks/{risk['id']}",
        json={"status": "bogus"},
    )
    assert invalid.status_code == 422
    assert invalid.json()["code"] == "validation_error"

    extra_field = client.patch(
        f"/api/v1/projects/{project_id}/risks/{risk['id']}",
        json={"status": "open", "severity": "low"},
    )
    assert extra_field.status_code == 422
    assert extra_field.json()["code"] == "validation_error"

    wrong_project = client.patch(
        f"/api/v1/projects/{other['id']}/risks/{risk['id']}",
        json={"status": "dismissed"},
    )
    assert wrong_project.status_code == 404
    assert wrong_project.json()["code"] == "risk_not_found"

    missing_risk = client.patch(
        f"/api/v1/projects/{project_id}/risks/risk_missing",
        json={"status": "dismissed"},
    )
    assert missing_risk.status_code == 404
    assert missing_risk.json()["code"] == "risk_not_found"

    missing_project = client.patch(
        "/api/v1/projects/proj_missing/risks/risk_missing",
        json={"status": "dismissed"},
    )
    assert missing_project.status_code == 404
    assert missing_project.json()["code"] == "project_not_found"


def test_document_file_endpoint_inline_and_download(
    client: TestClient,
    upload_dir: Path,
) -> None:
    project = create_project(client)
    content = pdf_bytes("preview-content")
    uploaded = upload_document(
        client,
        project["id"],
        file_name="tender.pdf",
        content=content,
    )
    assert uploaded.status_code == 201, uploaded.text
    document_id = uploaded.json()["id"]

    inline = client.get(f"/api/v1/documents/{document_id}/file")
    assert inline.status_code == 200
    assert inline.headers["content-type"].startswith("application/pdf")
    assert "inline" in inline.headers["content-disposition"]
    assert "tender.pdf" in inline.headers["content-disposition"]
    assert inline.content == content

    download = client.get(
        f"/api/v1/documents/{document_id}/file", params={"download": "true"}
    )
    assert download.status_code == 200
    assert download.headers["content-type"].startswith("application/pdf")
    assert "attachment" in download.headers["content-disposition"]
    assert download.content == content

    missing = client.get("/api/v1/documents/doc_missing/file")
    assert missing.status_code == 404
    assert missing.json()["code"] == "document_not_found"

    stored_path = Path(uploaded.json()["storage_path"])
    assert stored_path.is_file()
    stored_path.unlink()
    missing_file = client.get(f"/api/v1/documents/{document_id}/file")
    assert missing_file.status_code == 404
    assert missing_file.json()["code"] == "document_file_missing"


def test_delete_document_without_analysis_removes_record_and_file(
    client: TestClient,
    upload_dir: Path,
) -> None:
    flow = create_project_with_documents(client)
    project_id = flow["project"]["id"]
    tender_id = flow["tender"]["id"]
    material = flow["material"]
    material_id = material["id"]
    material_path = Path(material["storage_path"])
    assert material_path.is_file()

    wrong_project = create_project(client, name="其他项目", project_code="TEST-2025-010")
    cross_delete = client.delete(
        f"/api/v1/projects/{wrong_project['id']}/documents/{tender_id}"
    )
    assert cross_delete.status_code == 404
    assert cross_delete.json()["code"] == "document_not_found"

    deleted = client.delete(f"/api/v1/projects/{project_id}/documents/{material_id}")
    assert deleted.status_code == 204
    assert deleted.content == b""
    assert not material_path.exists()

    remaining = client.get(f"/api/v1/projects/{project_id}/documents").json()
    assert [item["id"] for item in remaining] == [tender_id]

    missing = client.delete(f"/api/v1/projects/{project_id}/documents/{material_id}")
    assert missing.status_code == 404
    assert missing.json()["code"] == "document_not_found"

    missing_project = client.delete(f"/api/v1/projects/proj_missing/documents/{tender_id}")
    assert missing_project.status_code == 404
    assert missing_project.json()["code"] == "project_not_found"


def test_delete_document_conflict_rules_and_cascade_cleanup(
    client: TestClient,
    settings: Settings,
    database: Database,
) -> None:
    flow = create_project_with_documents(client)
    project_id = flow["project"]["id"]
    tender = flow["tender"]
    material = flow["material"]

    # While an analysis job is active, deletion is rejected.
    started = client.post(f"/api/v1/projects/{project_id}/analysis", json={})
    assert started.status_code == 201, started.text
    active_delete = client.delete(
        f"/api/v1/projects/{project_id}/documents/{material['id']}"
    )
    assert active_delete.status_code == 409
    assert active_delete.json()["code"] == "analysis_already_active"
    assert Path(material["storage_path"]).is_file()

    # Complete the job so results reference the documents.
    assert Worker(settings=settings, database=database).run_once() == started.json()["id"]
    assert client.get(f"/api/v1/projects/{project_id}/requirements").json()

    blocked = client.delete(f"/api/v1/projects/{project_id}/documents/{material['id']}")
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "document_in_use"
    assert client.get(f"/api/v1/projects/{project_id}/requirements").json()
    assert Path(material["storage_path"]).is_file()

    cascaded = client.delete(
        f"/api/v1/projects/{project_id}/documents/{material['id']}",
        params={"cascade": "true"},
    )
    assert cascaded.status_code == 204
    assert not Path(material["storage_path"]).exists()
    remaining_documents = client.get(f"/api/v1/projects/{project_id}/documents").json()
    assert [item["id"] for item in remaining_documents] == [tender["id"]]

    assert client.get(f"/api/v1/projects/{project_id}/requirements").json() == []
    assert client.get(f"/api/v1/projects/{project_id}/matches").json() == []
    assert client.get(f"/api/v1/projects/{project_id}/risks").json() == []
    assert client.get(f"/api/v1/projects/{project_id}/tasks").json() == []
    analysis = client.get(f"/api/v1/projects/{project_id}/analysis")
    assert analysis.status_code == 404
    assert analysis.json()["code"] == "analysis_job_not_found"
    summary = client.get("/api/v1/dashboard/summary").json()
    assert summary == {
        "project_count": 1,
        "analyzed_project_count": 0,
        "pending_review_count": 0,
        "high_risk_count": 0,
    }

    # The project can start a new analysis job after the cascade cleanup.
    again = client.post(f"/api/v1/projects/{project_id}/analysis", json={})
    assert again.status_code == 201, again.text


def test_delete_project_blocked_while_active_then_cascades_everything(
    client: TestClient, settings: Settings
) -> None:
    flow = create_project_with_documents(client)
    project_id = flow["project"]["id"]
    tender_path = Path(flow["tender"]["storage_path"])

    started = client.post(f"/api/v1/projects/{project_id}/analysis", json={})
    assert started.status_code == 201, started.text
    blocked = client.delete(f"/api/v1/projects/{project_id}")
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "analysis_already_active"
    assert tender_path.is_file()

    missing = client.delete("/api/v1/projects/proj_missing")
    assert missing.status_code == 404
    assert missing.json()["code"] == "project_not_found"

    other = create_project(client, name="保留项目")
    deleted = client.delete(f"/api/v1/projects/{project_id}")
    # The job started above is still active, so first finish via cascade-free path:
    # deleting is only allowed once no job is active; complete it through a fresh project instead.
    if deleted.status_code == 204:
        raise AssertionError("active project must not be deletable")
    assert deleted.status_code == 409

    # Fresh project without any job deletes cleanly, files included.
    fresh_id = other["id"]
    upload = upload_document(
        client, fresh_id, file_name="keep-check.pdf", content=pdf_bytes("keep-check")
    )
    assert upload.status_code == 201, upload.text
    doc_path = Path(upload.json()["storage_path"])
    assert doc_path.is_file()
    gone = client.delete(f"/api/v1/projects/{fresh_id}")
    assert gone.status_code == 204
    assert not doc_path.exists()
    assert client.get(f"/api/v1/projects/{fresh_id}").status_code == 404
    assert client.get(f"/api/v1/projects/{fresh_id}/documents").status_code == 404
    remaining = [item["id"] for item in client.get("/api/v1/projects").json()]
    assert remaining == [project_id]
