"""Project isolation, refresh recovery, and PostgreSQL schema/migration checks."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, inspect, text
from sqlalchemy.exc import IntegrityError

from app.core.config import Settings
from app.db.session import Database
from app.main import create_app
from app.worker import Worker
from tests.api.helpers import (
    create_project,
    create_project_with_documents,
    pdf_bytes,
    upload_document,
)


def _complete_analysis(
    client: TestClient,
    settings: Settings,
    database: Database,
    project_id: str,
) -> str:
    response = client.post(
        f"/api/v1/projects/{project_id}/analysis",
        json={"base_date": "2025-08-28"},
    )
    assert response.status_code == 201, response.text
    job_id = response.json()["id"]
    assert Worker(settings=settings, database=database).run_once() == job_id
    return job_id


def test_project_isolation_and_refresh_restore(
    client: TestClient,
    settings: Settings,
    database: Database,
) -> None:
    project_a = create_project_with_documents(client, tender_marker="project-a")
    project_a_id = project_a["project"]["id"]
    job_a = _complete_analysis(client, settings, database, project_a_id)

    project_b = create_project(client, name="项目 B")
    project_b_id = project_b["id"]
    doc_b = upload_document(
        client,
        project_b_id,
        file_name="b-only.pdf",
        content=pdf_bytes("project-b-only"),
    )
    assert doc_b.status_code == 201

    # Project B can never read Project A's requirements/matches/risks/tasks/job.
    assert client.get(f"/api/v1/projects/{project_b_id}/requirements").json() == []
    assert client.get(f"/api/v1/projects/{project_b_id}/matches").json() == []
    assert (
        client.get(f"/api/v1/projects/{project_b_id}/matches", params={"status": "matched"}).json()
        == []
    )
    assert client.get(f"/api/v1/projects/{project_b_id}/risks").json() == []
    assert client.get(f"/api/v1/projects/{project_b_id}/tasks").json() == []
    analysis_b = client.get(f"/api/v1/projects/{project_b_id}/analysis")
    assert analysis_b.status_code == 404
    assert analysis_b.json()["code"] == "analysis_job_not_found"

    docs_b = client.get(f"/api/v1/projects/{project_b_id}/documents").json()
    assert [item["id"] for item in docs_b] == [doc_b.json()["id"]]

    requirements_a = client.get(f"/api/v1/projects/{project_a_id}/requirements").json()
    matches_a = client.get(f"/api/v1/projects/{project_a_id}/matches").json()
    assert len(requirements_a) == 2
    assert len(matches_a) == 2
    assert all(item["project_id"] == project_a_id for item in requirements_a)

    # Review in project A must not leak into project B filters.
    matched_a = next(item for item in matches_a if item["status"] == "matched")
    assert (
        client.post(
            f"/api/v1/matches/{matched_a['id']}/review",
            json={"review_status": "confirmed", "review_note": "隔离测试复核"},
        ).status_code
        == 200
    )
    assert client.get(f"/api/v1/projects/{project_b_id}/matches").json() == []

    # Refresh simulation: new app + new sessions restore DB/files.
    fresh_database = Database(settings.database_url, engine=database.engine)
    fresh_app = create_app(settings=settings, database=fresh_database)
    with TestClient(fresh_app) as fresh_client:
        detail = fresh_client.get(f"/api/v1/projects/{project_a_id}")
        assert detail.status_code == 200
        body = detail.json()
        assert {doc["parse_status"] for doc in body["documents"]} == {"parsed"}
        assert {doc["page_count"] for doc in body["documents"]} == {1}
        job = fresh_client.get(f"/api/v1/projects/{project_a_id}/analysis").json()
        assert job["id"] == job_a
        assert job["status"] == "completed"
        refreshed_matches = fresh_client.get(f"/api/v1/projects/{project_a_id}/matches").json()
        refreshed_matched = next(
            item for item in refreshed_matches if item["id"] == matched_a["id"]
        )
        assert refreshed_matched["review_status"] == "confirmed"
        assert refreshed_matched["review_note"] == "隔离测试复核"
        assert len(fresh_client.get(f"/api/v1/projects/{project_a_id}/risks").json()) == 1
        assert len(fresh_client.get(f"/api/v1/projects/{project_a_id}/tasks").json()) == 1


def test_postgres_schema_tables_constraints_and_active_job_index(
    engine: Engine,
    client: TestClient,
) -> None:
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    required = {
        "projects",
        "documents",
        "document_blocks",
        "requirements",
        "matches",
        "risks",
        "tasks",
        "analysis_jobs",
        "provider_runs",
        "retrieval_diagnostics",
    }
    assert required <= tables
    assert "alembic_version" in tables

    with engine.connect() as connection:
        version = connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
        assert version == "0003_retrieval_diagnostics"

    risk_columns = {column["name"] for column in inspector.get_columns("risks")}
    assert {"status", "status_note", "status_updated_at"} <= risk_columns

    job_indexes = {index["name"] for index in inspector.get_indexes("analysis_jobs")}
    assert "uq_analysis_jobs_active_project" in job_indexes

    document_fks = {fk["referred_table"] for fk in inspector.get_foreign_keys("documents")}
    assert "projects" in document_fks
    match_fks = {fk["referred_table"] for fk in inspector.get_foreign_keys("matches")}
    assert {"projects", "analysis_jobs", "requirements", "provider_runs"} <= match_fks

    project = create_project(client)
    no_tender = client.post(f"/api/v1/projects/{project['id']}/analysis", json={})
    assert no_tender.status_code == 422

    flow = create_project_with_documents(client)
    project_id = flow["project"]["id"]
    response = client.post(f"/api/v1/projects/{project_id}/analysis", json={})
    assert response.status_code == 201

    # DB-level partial unique index guards one active job per project.
    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            with pytest.raises(IntegrityError):
                connection.execute(
                    text(
                        "INSERT INTO analysis_jobs (id, project_id, status, attempt, "
                        "created_at, step_completed_at) VALUES "
                        "('job_duplicate', :project_id, 'queued', 1, now(), '{}'::jsonb)"
                    ),
                    {"project_id": project_id},
                )
        finally:
            transaction.rollback()
