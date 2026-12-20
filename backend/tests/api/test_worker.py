"""Worker failure handling, heartbeat recovery, retries, and idempotency tests."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.config import Settings
from app.core.policy import ExternalProcessingDenied
from app.db.session import Database
from app.models.tables import AnalysisJobRow, DocumentBlockRow
from app.repositories import analysis as analysis_repo
from app.repositories import documents as document_repo
from app.worker import Worker
from app.worker.config import WorkerSettings
from app.worker.contract_stub import StubDocumentParser
from tests.api.helpers import create_project_with_documents, make_settings


class FailingParser:
    def parse(self, request):
        raise RuntimeError("sk-parser-secret-do-not-leak")


class DeniedParser:
    def parse(self, request):
        raise ExternalProcessingDenied(request.document.id, "mineru")


class FailingAnalyzer:
    def analyze(self, request):
        raise RuntimeError("sk-analyzer-secret-do-not-leak")


class FailedProviderRunAnalyzer:
    """Returns a valid result that includes a safe failed ProviderRunMeta."""

    def analyze(self, request):
        from app.ports import AnalysisResult
        from app.schemas.provider import ProviderRunMeta

        return AnalysisResult(
            requirements=[],
            matches=[],
            risks=[],
            tasks=[],
            provider_runs=[
                ProviderRunMeta(
                    id="prun_failed_stub",
                    provider="contract_stub",
                    model="contract_stub_fixture",
                    prompt_version="phase1_contract_stub_v1",
                    input_hash="a" * 64,
                    output_hash=None,
                    call_count=1,
                    token_usage=None,
                    latency_ms=12,
                    success=False,
                    error_code="provider_timeout",
                    error_message="Provider 请求超时",
                )
            ],
        )


def _create_job(client: TestClient) -> tuple[str, str]:
    flow = create_project_with_documents(client)
    project_id = flow["project"]["id"]
    response = client.post(
        f"/api/v1/projects/{project_id}/analysis", json={"base_date": "2025-08-28"}
    )
    assert response.status_code == 201, response.text
    return project_id, response.json()["id"]


def _document_statuses(database: Database, project_id: str) -> list[str]:
    with database.session() as session:
        return [row.parse_status for row in document_repo.list_document_rows(session, project_id)]


def test_worker_parsing_failure_marks_document_failed_with_safe_error(
    client: TestClient,
    settings: Settings,
    database: Database,
) -> None:
    project_id, job_id = _create_job(client)
    worker = Worker(
        settings=settings,
        database=database,
        parser_resolver=lambda _settings: FailingParser(),
    )
    assert worker.run_once() == job_id

    job = client.get(f"/api/v1/projects/{project_id}/analysis").json()
    assert job["status"] == "failed"
    assert job["current_step"] is None
    assert job["completed_at"] is not None
    assert job["error_code"] == "parsing_failed"
    assert job["error_message"] == "文档解析失败"
    assert "sk-parser-secret" not in str(job)
    assert "Traceback" not in str(job)
    statuses = _document_statuses(database, project_id)
    assert statuses[0] == "failed"
    assert "parsed" not in statuses
    assert client.get(f"/api/v1/projects/{project_id}/requirements").json() == []

    # Failed jobs are terminal and are not retried infinitely.
    assert worker.run_once() is None
    assert client.get(f"/api/v1/projects/{project_id}/analysis").json()["status"] == "failed"


def test_worker_external_processing_denied_marks_manual_review(
    client: TestClient,
    settings: Settings,
    database: Database,
) -> None:
    project_id, job_id = _create_job(client)
    worker = Worker(
        settings=settings,
        database=database,
        parser_resolver=lambda _settings: DeniedParser(),
    )
    assert worker.run_once() == job_id

    job = client.get(f"/api/v1/projects/{project_id}/analysis").json()
    assert job["status"] == "failed"
    assert job["error_code"] == "external_processing_denied"
    assert "未授权外发" in job["error_message"]
    assert _document_statuses(database, project_id)[0] == "requires_manual_review"


def test_worker_analysis_failure_is_safe_and_not_retried(
    client: TestClient,
    settings: Settings,
    database: Database,
) -> None:
    project_id, job_id = _create_job(client)
    worker = Worker(
        settings=settings,
        database=database,
        analyzer_resolver=lambda _settings: FailingAnalyzer(),
    )
    assert worker.run_once() == job_id

    job = client.get(f"/api/v1/projects/{project_id}/analysis").json()
    assert job["status"] == "failed"
    assert job["error_code"] == "analysis_failed"
    assert job["error_message"] == "分析执行失败"
    assert "sk-analyzer-secret" not in str(job)
    assert "Traceback" not in str(job)
    assert set(_document_statuses(database, project_id)) == {"parsed"}
    assert client.get(f"/api/v1/projects/{project_id}/requirements").json() == []
    with database.session() as session:
        assert analysis_repo.list_provider_run_rows(session, job_id) == []
    assert worker.run_once() is None


def test_worker_real_mode_analysis_provider_not_configured(
    client: TestClient,
    test_database_url: str,
    upload_dir,
    database: Database,
) -> None:
    project_id, job_id = _create_job(client)
    real_settings = make_settings(test_database_url, upload_dir, demo_mode=False)
    worker = Worker(
        settings=real_settings,
        database=database,
        parser_resolver=lambda _settings: StubDocumentParser(),
    )
    assert worker.run_once() == job_id

    job = client.get(f"/api/v1/projects/{project_id}/analysis").json()
    assert job["status"] == "failed"
    assert job["error_code"] == "provider_not_configured"
    assert "分析 Provider 未配置" in job["error_message"]
    assert "DEMO_MODE=false" in job["error_message"]


def _make_active_stale(
    database: Database,
    job_id: str,
    *,
    attempt: int,
    heartbeat_at: datetime,
) -> None:
    with database.session() as session:
        row = session.get(AnalysisJobRow, job_id)
        assert row is not None
        row.status = "parsing"
        row.current_step = "parsing"
        row.attempt = attempt
        row.started_at = heartbeat_at
        row.heartbeat_at = heartbeat_at
        row.completed_at = None
        row.error_code = None
        row.error_message = None
        row.step_completed_at = {}
        session.commit()


def test_worker_recovers_stale_heartbeat_job_with_attempt_increment(
    client: TestClient,
    settings: Settings,
    database: Database,
    caplog,
) -> None:
    project_id, job_id = _create_job(client)
    now = datetime.now(UTC)
    stale_at = now - timedelta(minutes=5)
    _make_active_stale(database, job_id, attempt=1, heartbeat_at=stale_at)

    worker_settings = WorkerSettings(
        heartbeat_timeout_seconds=60,
        max_attempts=2,
        poll_interval_seconds=0.01,
    )
    worker = Worker(
        settings=settings,
        database=database,
        worker_settings=worker_settings,
        now=lambda: now,
        logger=logging.getLogger("test.worker.recovery"),
    )
    with caplog.at_level(logging.WARNING, logger="test.worker.recovery"):
        assert worker.run_once() == job_id

    job = client.get(f"/api/v1/projects/{project_id}/analysis").json()
    assert job["status"] == "completed"
    assert job["attempt"] == 2
    assert any("requeued" in message for message in caplog.messages)


def test_worker_stale_heartbeat_retries_are_finite(
    client: TestClient,
    settings: Settings,
    database: Database,
    caplog,
) -> None:
    project_id, job_id = _create_job(client)
    now = datetime.now(UTC)
    stale_at = now - timedelta(minutes=5)
    _make_active_stale(database, job_id, attempt=2, heartbeat_at=stale_at)

    worker_settings = WorkerSettings(
        heartbeat_timeout_seconds=60,
        max_attempts=2,
        poll_interval_seconds=0.01,
    )
    worker = Worker(
        settings=settings,
        database=database,
        worker_settings=worker_settings,
        now=lambda: now,
        logger=logging.getLogger("test.worker.exhausted"),
    )
    with caplog.at_level(logging.ERROR, logger="test.worker.exhausted"):
        assert worker.run_once() is None

    job = client.get(f"/api/v1/projects/{project_id}/analysis").json()
    assert job["status"] == "failed"
    assert job["attempt"] == 2
    assert job["error_code"] == "heartbeat_timeout"
    assert job["completed_at"] is not None
    assert job["current_step"] is None
    assert any("attempts exhausted" in message for message in caplog.messages)
    assert worker.run_once() is None


def test_worker_rerun_same_job_does_not_duplicate_outputs(
    client: TestClient,
    settings: Settings,
    database: Database,
) -> None:
    project_id, job_id = _create_job(client)
    worker = Worker(settings=settings, database=database)
    assert worker.run_once() == job_id

    with database.session() as session:
        first_counts = analysis_repo.count_project_results(session, project_id)
        first_blocks = session.scalar(select(func.count()).select_from(DocumentBlockRow))
        assert first_counts == {
            "requirements": 2,
            "matches": 2,
            "risks": 1,
            "tasks": 1,
            "provider_runs": 1,
        }
        assert first_blocks == 3

    # Simulate a crash/retry of the same active job while its old outputs exist.
    now = datetime.now(UTC)
    _make_active_stale(database, job_id, attempt=1, heartbeat_at=now - timedelta(minutes=5))
    retry_worker = Worker(
        settings=settings,
        database=database,
        worker_settings=WorkerSettings(
            heartbeat_timeout_seconds=60,
            max_attempts=2,
            poll_interval_seconds=0.01,
        ),
    )
    assert retry_worker.run_once() == job_id

    job = client.get(f"/api/v1/projects/{project_id}/analysis").json()
    assert job["status"] == "completed"
    assert job["attempt"] == 2
    assert job["error_code"] is None
    with database.session() as session:
        assert analysis_repo.count_project_results(session, project_id) == first_counts
        assert session.scalar(select(func.count()).select_from(DocumentBlockRow)) == first_blocks
        runs = analysis_repo.list_provider_run_rows(session, job_id)
        assert len(runs) == 1
        assert all(row.analysis_job_id == job_id for row in runs)
        requirements = analysis_repo.list_requirement_schemas(session, project_id)
        matches = analysis_repo.list_match_schemas(session, project_id)
        assert len(requirements) == 2
        assert len(matches) == 2
        assert {match.status.value for match in matches} == {"matched", "missing"}


def test_worker_persists_failed_provider_run_metadata_safely(
    client: TestClient,
    settings: Settings,
    database: Database,
) -> None:
    project_id, job_id = _create_job(client)
    worker = Worker(
        settings=settings,
        database=database,
        analyzer_resolver=lambda _settings: FailedProviderRunAnalyzer(),
    )
    assert worker.run_once() == job_id
    job = client.get(f"/api/v1/projects/{project_id}/analysis").json()
    assert job["status"] == "completed"
    with database.session() as session:
        runs = analysis_repo.list_provider_run_rows(session, job_id)
        assert len(runs) == 1
        assert runs[0].success is False
        assert runs[0].error_code == "provider_timeout"
        assert runs[0].error_message == "Provider 请求超时"
        assert runs[0].token_usage is None
