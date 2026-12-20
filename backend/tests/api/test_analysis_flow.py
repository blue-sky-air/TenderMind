"""End-to-end API + worker flow tests with PostgreSQL persistence."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.session import Database
from app.main import create_app
from app.repositories import analysis as analysis_repo
from app.schemas.evidence import EvidenceRef
from app.schemas.matching import MatchResult
from app.schemas.parsing import ParsedDocument
from app.schemas.validation import verify_evidence_ref, verify_match_evidence
from app.worker import Worker
from tests.api.helpers import (
    create_project,
    create_project_with_documents,
    make_settings,
    pdf_bytes,
    upload_document,
)


def _worker(settings: Settings, database: Database, **kwargs) -> Worker:
    return Worker(settings=settings, database=database, **kwargs)


def test_analysis_requires_configured_provider_when_demo_mode_false(
    client: TestClient,
    test_database_url: str,
    upload_dir,
) -> None:
    project = create_project(client)
    uploaded = upload_document(client, project["id"], content=pdf_bytes("real-mode"))
    assert uploaded.status_code == 201

    real_settings = make_settings(test_database_url, upload_dir, demo_mode=False)
    real_app = create_app(settings=real_settings)
    with TestClient(real_app) as real_client:
        response = real_client.post(f"/api/v1/projects/{project['id']}/analysis", json={})
    assert response.status_code == 503
    body = response.json()
    assert body["code"] == "analysis_provider_not_configured"
    assert "分析 Provider 未配置" in body["message"]
    assert "DEMO_MODE=false" in body["message"]


def test_analysis_requires_tender_and_conflicts_on_active_job(client: TestClient) -> None:
    project_without_tender = create_project(client, name="无招标文件项目")
    material = upload_document(
        client,
        project_without_tender["id"],
        file_name="license.pdf",
        document_role="enterprise_material",
        material_type="business_license",
    )
    assert material.status_code == 201
    missing_tender = client.post(
        f"/api/v1/projects/{project_without_tender['id']}/analysis", json={}
    )
    assert missing_tender.status_code == 422
    assert missing_tender.json()["code"] == "tender_document_required"

    flow = create_project_with_documents(client)
    project_id = flow["project"]["id"]
    created = client.post(
        f"/api/v1/projects/{project_id}/analysis",
        json={"base_date": "2025-08-28"},
    )
    assert created.status_code == 201, created.text
    job = created.json()
    assert job["status"] == "queued"
    assert job["current_step"] is None
    assert job["base_date"] == "2025-08-28"
    assert job["attempt"] == 1

    conflict = client.post(f"/api/v1/projects/{project_id}/analysis", json={})
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "analysis_already_active"
    assert conflict.json()["details"]["analysis_job_id"] == job["id"]

    current = client.get(f"/api/v1/projects/{project_id}/analysis")
    assert current.status_code == 200
    assert current.json()["id"] == job["id"]


def test_analysis_full_flow_persistence_filters_and_review(
    client: TestClient,
    settings: Settings,
    database: Database,
    upload_dir,
) -> None:
    flow = create_project_with_documents(client)
    project_id = flow["project"]["id"]

    created = client.post(
        f"/api/v1/projects/{project_id}/analysis",
        json={"base_date": "2025-08-28"},
    )
    assert created.status_code == 201
    job_id = created.json()["id"]

    processed = _worker(settings, database).run_once()
    assert processed == job_id

    job_response = client.get(f"/api/v1/projects/{project_id}/analysis")
    assert job_response.status_code == 200
    job = job_response.json()
    assert job["status"] == "completed"
    assert job["current_step"] is None
    assert job["completed_at"] is not None
    assert job["error_code"] is None
    assert set(job["step_completed_at"]) == {
        "parsing",
        "extracting_requirements",
        "extracting_materials",
        "retrieving_evidence",
        "matching",
        "checking_rules",
    }

    requirements_response = client.get(f"/api/v1/projects/{project_id}/requirements")
    assert requirements_response.status_code == 200
    requirements = requirements_response.json()
    assert len(requirements) == 2
    assert all(item["project_id"] == project_id for item in requirements)

    matches_response = client.get(f"/api/v1/projects/{project_id}/matches")
    assert matches_response.status_code == 200
    matches = matches_response.json()
    assert len(matches) == 2
    statuses = {item["status"] for item in matches}
    assert statuses == {"matched", "missing"}
    assert all(item["provider"] == "contract_stub" for item in matches)

    matched = next(item for item in matches if item["status"] == "matched")
    missing = next(item for item in matches if item["status"] == "missing")
    assert matched["evidence"]
    assert missing["evidence"] == []

    filtered_status = client.get(
        f"/api/v1/projects/{project_id}/matches", params={"status": "missing"}
    )
    assert filtered_status.status_code == 200
    assert [item["id"] for item in filtered_status.json()] == [missing["id"]]

    risks_response = client.get(f"/api/v1/projects/{project_id}/risks")
    assert risks_response.status_code == 200
    risks = risks_response.json()
    assert len(risks) == 1
    assert risks[0]["severity"] == "high"
    assert risks[0]["match_id"] == missing["id"]

    matches_by_risk = client.get(f"/api/v1/projects/{project_id}/matches", params={"risk": "high"})
    assert matches_by_risk.status_code == 200
    assert [item["id"] for item in matches_by_risk.json()] == [missing["id"]]
    matches_by_severity = client.get(
        f"/api/v1/projects/{project_id}/matches", params={"severity": "high"}
    )
    assert [item["id"] for item in matches_by_severity.json()] == [missing["id"]]

    tasks_response = client.get(f"/api/v1/projects/{project_id}/tasks")
    assert tasks_response.status_code == 200
    tasks = tasks_response.json()
    assert len(tasks) == 1
    assert tasks[0]["risk_id"] == risks[0]["id"]

    # Persisted parsed blocks/documents allow strict evidence re-verification.
    with database.session() as session:
        from app.repositories import documents as document_repo

        parsed_docs: dict[str, ParsedDocument] = {}
        for row in document_repo.list_document_rows(session, project_id):
            assert row.parse_status == "parsed"
            parsed = ParsedDocument.model_validate(row.parsed_document)
            parsed_docs[parsed.document_id] = parsed
        assert len(parsed_docs) == 2
        for requirement in requirements:
            verify_evidence_ref(EvidenceRef.model_validate(requirement["source"]), parsed_docs)
        for match in matches:
            verify_match_evidence(MatchResult.model_validate(match), parsed_docs)
        runs = analysis_repo.list_provider_run_rows(session, job_id)
        assert len(runs) == 1
        assert runs[0].provider == "contract_stub"
        assert runs[0].call_count == 0
        assert runs[0].success is True
        assert runs[0].input_hash and len(runs[0].input_hash) == 64
        assert analysis_repo.count_project_results(session, project_id) == {
            "requirements": 2,
            "matches": 2,
            "risks": 1,
            "tasks": 1,
            "provider_runs": 1,
        }

    # Human review is persisted and visible after a fresh app/session.
    review = client.post(
        f"/api/v1/matches/{matched['id']}/review",
        json={"review_status": "confirmed", "review_note": "人工复核确认合成示例通过。"},
    )
    assert review.status_code == 200, review.text
    reviewed = review.json()
    assert reviewed["review_status"] == "confirmed"
    assert reviewed["review_note"] == "人工复核确认合成示例通过。"
    assert reviewed["reviewed_at"] is not None

    fresh_app = create_app(settings=settings, database=database)
    with TestClient(fresh_app) as fresh_client:
        refreshed = fresh_client.get(f"/api/v1/projects/{project_id}/matches")
        assert refreshed.status_code == 200
        refreshed_match = next(item for item in refreshed.json() if item["id"] == matched["id"])
        assert refreshed_match["review_status"] == "confirmed"
        assert refreshed_match["review_note"] == "人工复核确认合成示例通过。"
        refreshed_job = fresh_client.get(f"/api/v1/projects/{project_id}/analysis")
        assert refreshed_job.json()["id"] == job_id
        assert refreshed_job.json()["status"] == "completed"

    invalid_review = client.post(
        f"/api/v1/matches/{matched['id']}/review",
        json={"review_status": "bogus"},
    )
    assert invalid_review.status_code == 422
    assert invalid_review.json()["code"] == "validation_error"

    missing_match = client.post(
        "/api/v1/matches/match_missing/review",
        json={"review_status": "needs_followup"},
    )
    assert missing_match.status_code == 404
    assert missing_match.json()["code"] == "match_not_found"


def test_analysis_without_materials_marks_all_missing(
    client: TestClient,
    settings: Settings,
    database: Database,
) -> None:
    flow = create_project_with_documents(client, include_material=False)
    project_id = flow["project"]["id"]
    created = client.post(f"/api/v1/projects/{project_id}/analysis", json={})
    assert created.status_code == 201
    assert _worker(settings, database).run_once() == created.json()["id"]

    matches = client.get(f"/api/v1/projects/{project_id}/matches").json()
    assert len(matches) == 2
    assert {item["status"] for item in matches} == {"missing"}
    job = client.get(f"/api/v1/projects/{project_id}/analysis").json()
    assert job["status"] == "completed"


def test_query_validation_errors_are_safe(client: TestClient) -> None:
    project = create_project(client)
    response = client.get(
        f"/api/v1/projects/{project['id']}/matches", params={"status": "not-a-status"}
    )
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "validation_error"
    assert "input" not in body["details"]["errors"][0]
