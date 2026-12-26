"""Worker failure handling, heartbeat recovery, retries, and idempotency tests."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.config import Settings
from app.core.policy import ExternalProcessingDenied
from app.db.session import Database
from app.models.tables import AnalysisJobRow, DocumentBlockRow
from app.ports import AnalysisResult
from app.providers.llm.provider import OpenAICompatibleProvider
from app.repositories import analysis as analysis_repo
from app.repositories import documents as document_repo
from app.schemas.document import DataPolicy
from app.worker import Worker
from app.worker.config import WorkerSettings
from app.worker.contract_stub import StubDocumentParser
from app.worker.providers import resolve_analysis_provider
from tests.analysis.helpers import TransportScript
from tests.api.helpers import (
    create_project,
    create_project_with_documents,
    make_settings,
    upload_document,
)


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


def test_worker_passes_saved_document_policies_to_default_analyzer(
    client: TestClient,
    settings: Settings,
    database: Database,
    monkeypatch,
) -> None:
    project_id, job_id = _create_job(client)
    captured = {}

    class EmptyAnalyzer:
        def analyze(self, request):
            return AnalysisResult()

    def resolver(_settings, *, document_policies=None):
        captured.update(document_policies or {})
        return EmptyAnalyzer()

    monkeypatch.setattr("app.worker.worker.resolve_analysis_provider", resolver)
    worker = Worker(
        settings=settings,
        database=database,
        parser_resolver=lambda _settings: StubDocumentParser(),
    )
    assert worker.run_once() == job_id

    documents = client.get(f"/api/v1/projects/{project_id}/documents").json()
    assert set(captured) == {document["id"] for document in documents}
    for document in documents:
        policy = captured[document["id"]]
        assert policy.data_origin.value == document["data_origin"]
        assert policy.external_processing_allowed == document["external_processing_allowed"]
        assert policy.external_processing_note == document["external_processing_note"]
    assert client.get(f"/api/v1/projects/{project_id}/analysis").json()["status"] == "completed"


def test_real_analysis_factory_receives_saved_policy_map(
    monkeypatch,
    test_database_url: str,
    upload_dir,
) -> None:
    captured = {}

    class EngineSpy:
        def __init__(self, provider, *, document_policies):
            captured["provider"] = provider
            captured["document_policies"] = document_policies

    monkeypatch.setattr("app.worker.providers.AnalysisEngine", EngineSpy)
    policy = DataPolicy(
        data_origin="synthetic",
        external_processing_allowed=True,
        external_processing_note="合成契约测试允许使用假 Provider 配置。",
    )
    settings = make_settings(
        test_database_url,
        upload_dir,
        demo_mode=False,
        llm_base_url="https://example.invalid/v1",
        llm_api_key="test-only-key",
        llm_model="test-model",
    )
    resolved = resolve_analysis_provider(settings, document_policies={"doc_test": policy})

    assert isinstance(resolved, EngineSpy)
    assert captured["document_policies"] == {"doc_test": policy}
    assert captured["provider"].provider_name == "openai_compatible"


def test_real_parser_and_analysis_engine_complete_through_worker(
    client: TestClient,
    database: Database,
    monkeypatch,
    test_database_url: str,
    upload_dir,
) -> None:
    """Real parser/engine wiring with an explicitly offline LLM transport."""

    project = create_project(client)
    fixture_path = (
        Path(__file__).resolve().parents[1] / "parsing" / "fixtures" / "synthetic_tender_clean.pdf"
    )
    uploaded = upload_document(
        client,
        project["id"],
        file_name="synthetic_tender_clean.pdf",
        content=fixture_path.read_bytes(),
        document_role="tender",
        external_processing_allowed=True,
        external_processing_note="合成 PDF，仅注入本地假 HTTP transport。",
    )
    assert uploaded.status_code == 201, uploaded.text
    response = client.post(
        f"/api/v1/projects/{project['id']}/analysis",
        json={"base_date": "2025-08-28"},
    )
    assert response.status_code == 201, response.text
    job_id = response.json()["id"]

    def select_requirements(payload: dict) -> dict:
        return {"block_ids": [block["block_id"] for block in payload["candidate_blocks"]]}

    def extract_requirements(payload: dict) -> dict:
        block = next(
            item for item in payload["selected_blocks"] if "独立承担民事责任" in item["text"]
        )
        return {
            "requirements": [
                {
                    "name": "独立承担民事责任",
                    "description": "投标人应具有独立承担民事责任的能力",
                    "category": "qualification",
                    "mandatory": True,
                    "document_id": uploaded.json()["id"],
                    "page_number": block["page_number"],
                    "block_ids": [block["block_id"]],
                    "source_text": block["text"],
                }
            ]
        }

    transport = TransportScript(
        {
            "select_requirement_candidates_v1": select_requirements,
            "extract_requirements_v2": extract_requirements,
        }
    )
    real_provider_class = OpenAICompatibleProvider

    def provider_with_offline_transport(provider_settings):
        return real_provider_class(
            provider_settings,
            transport=transport,
            sleep=lambda _seconds: None,
        )

    monkeypatch.setattr(
        "app.worker.providers.OpenAICompatibleProvider",
        provider_with_offline_transport,
    )
    settings = make_settings(
        test_database_url,
        upload_dir,
        demo_mode=False,
        llm_base_url="https://llm.test.invalid/v1",
        llm_api_key="test-only-key",
        llm_model="test-model",
    )
    worker = Worker(settings=settings, database=database)
    assert worker.run_once() == job_id

    job = client.get(f"/api/v1/projects/{project['id']}/analysis").json()
    assert job["status"] == "completed", job
    requirements = client.get(f"/api/v1/projects/{project['id']}/requirements").json()
    matches = client.get(f"/api/v1/projects/{project['id']}/matches").json()
    assert len(requirements) == 2  # 复合资格要求按既有契约拆成两个原子要求。
    assert all(
        requirement["source"]["document_id"] == uploaded.json()["id"]
        and requirement["source"]["page_number"] == 1
        for requirement in requirements
    )
    assert len(matches) == 2
    assert {match["status"] for match in matches} == {"missing"}
    assert transport.call_count == 2
    with database.session() as session:
        runs = analysis_repo.list_provider_run_rows(session, job_id)
        assert len(runs) == 4
        assert sum(row.call_count for row in runs) == 2
        assert all("test-only-key" not in str(row) for row in runs)


class StagedFakeAnalyzer:
    """Staged-interface fake: counts stage calls, can die during matching."""

    def __init__(
        self,
        *,
        fail_matching: bool = False,
        pause_on_match: bool = False,
        database: Database | None = None,
        job_id: str | None = None,
    ) -> None:
        self.fail_matching = fail_matching
        self.pause_on_match = pause_on_match
        self.database = database
        self.job_id = job_id
        self.calls = {"requirements": 0, "materials": 0, "matching": 0}
        self._progress_callback = None

    @staticmethod
    def _run(run_id: str):
        from types import SimpleNamespace

        from app.schemas.provider import ProviderRunMeta

        return ProviderRunMeta(
            id=run_id,
            provider="fake_staged",
            model="fake_staged_model",
            prompt_version="fake_staged_v1",
            input_hash="b" * 64,
            output_hash="c" * 64,
            call_count=1,
            token_usage=None,
            latency_ms=1,
            success=True,
            error_code=None,
            error_message=None,
        )

    def extract_requirements(self, request):
        from types import SimpleNamespace

        from app.schemas.enums import RequirementCategory
        from app.schemas.evidence import EvidenceRef
        from app.schemas.requirement import Requirement

        self.calls["requirements"] += 1
        block = request.tender.pages[0].blocks[0]
        requirement = Requirement(
            id="req_staged_1",
            project_id=request.project.id,
            category=RequirementCategory.qualification,
            name="测试要求",
            description="投标人应具备测试条件",
            mandatory=True,
            source=EvidenceRef(
                document_id=request.tender.document_id,
                page_number=block.page_number,
                block_ids=[block.block_id],
                source_text=block.text,
            ),
        )
        return [requirement], [self._run("prun_staged_req")], SimpleNamespace(
            retrieval_diagnostics=[]
        )

    def extract_materials(self, request):
        from types import SimpleNamespace

        from app.services.analysis.llm_schemas import MaterialExtractionResponse

        self.calls["materials"] += 1
        extractions = {
            doc.document_id: MaterialExtractionResponse(document_id=doc.document_id)
            for doc in request.enterprise_materials
        }
        return extractions, [self._run("prun_staged_mat")], SimpleNamespace(
            retrieval_diagnostics=[]
        )

    def match_requirements(self, request, requirements, extractions):
        from types import SimpleNamespace

        from app.schemas.enums import MatchStatus
        from app.schemas.matching import MatchResult

        self.calls["matching"] += 1
        if self.fail_matching:
            raise KeyboardInterrupt  # simulate worker being killed mid-stage
        if self.pause_on_match and self.database is not None and self.job_id:
            with self.database.session() as session:
                row = analysis_repo.get_job_row(session, self.job_id)
                row.pause_requested = True
                session.commit()
        matches = [
            MatchResult(
                id=f"match_{req.id}",
                requirement_id=req.id,
                status=MatchStatus.pending_review,
                reasoning="测试匹配：转人工复核",
                evidence=[],
                rule_results=[],
                requires_human_review=True,
                provider="fake_staged",
                model="fake_staged_model",
                prompt_version="fake_staged_v1",
                provider_run_id="prun_staged_match",
            )
            for req in requirements
        ]
        return matches, [self._run("prun_staged_match")], SimpleNamespace(
            retrieval_diagnostics=[]
        )

    def generate_risks_and_tasks(self, request, requirements, matches):
        return [], []


def test_staged_worker_resumes_after_interruption_without_redoing_stages(
    client: TestClient, settings: Settings, database: Database
) -> None:
    import pytest

    project_id, job_id = _create_job(client)
    failing = StagedFakeAnalyzer(fail_matching=True)
    worker1 = Worker(
        settings=settings,
        database=database,
        analyzer_resolver=lambda _settings: failing,
    )
    with pytest.raises(KeyboardInterrupt):
        worker1.run_once()
    assert failing.calls == {"requirements": 1, "materials": 1, "matching": 1}
    # Requirements checkpoint survived the interruption.
    assert len(client.get(f"/api/v1/projects/{project_id}/requirements").json()) == 1

    # Simulate worker restart after heartbeat timeout: stale recovery requeues.
    past = datetime.now(UTC) - timedelta(seconds=3600)
    with database.session() as session:
        row = analysis_repo.get_job_row(session, job_id)
        row.heartbeat_at = past
        session.commit()

    ok = StagedFakeAnalyzer()
    worker2 = Worker(
        settings=settings,
        database=database,
        analyzer_resolver=lambda _settings: ok,
    )
    assert worker2.run_once() == job_id
    # Completed stages were not redone; only matching ran.
    assert ok.calls == {"requirements": 0, "materials": 0, "matching": 1}
    job = client.get(f"/api/v1/projects/{project_id}/analysis").json()
    assert job["status"] == "completed"
    assert job["attempt"] == 2
    assert len(client.get(f"/api/v1/projects/{project_id}/requirements").json()) == 1
    assert len(client.get(f"/api/v1/projects/{project_id}/matches").json()) == 1


def test_pause_then_resume_skips_completed_matching(
    client: TestClient, settings: Settings, database: Database
) -> None:
    project_id, job_id = _create_job(client)
    pausing = StagedFakeAnalyzer(
        pause_on_match=True, database=database, job_id=job_id
    )
    worker1 = Worker(
        settings=settings,
        database=database,
        analyzer_resolver=lambda _settings: pausing,
    )
    assert worker1.run_once() == job_id
    job = client.get(f"/api/v1/projects/{project_id}/analysis").json()
    assert job["status"] == "paused", job
    assert job["pause_requested"] is True
    # Matching checkpoint for the finished batch was persisted before pausing.
    assert len(client.get(f"/api/v1/projects/{project_id}/matches").json()) == 1

    resumed = client.post(f"/api/v1/projects/{project_id}/analysis/resume")
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["status"] == "queued"
    assert resumed.json()["pause_requested"] is False

    ok = StagedFakeAnalyzer()
    worker2 = Worker(
        settings=settings,
        database=database,
        analyzer_resolver=lambda _settings: ok,
    )
    assert worker2.run_once() == job_id
    assert ok.calls == {"requirements": 0, "materials": 0, "matching": 0}
    job = client.get(f"/api/v1/projects/{project_id}/analysis").json()
    assert job["status"] == "completed"


def test_pause_resume_endpoint_conflicts(client: TestClient) -> None:
    project_id, job_id = _create_job(client)
    paused = client.post(f"/api/v1/projects/{project_id}/analysis/pause")
    assert paused.status_code == 200, paused.text
    assert paused.json()["pause_requested"] is True
    # Idempotent while still queued.
    again = client.post(f"/api/v1/projects/{project_id}/analysis/pause")
    assert again.status_code == 200
    # Cannot resume a job that has not actually paused yet.
    early_resume = client.post(f"/api/v1/projects/{project_id}/analysis/resume")
    assert early_resume.status_code == 409
    assert early_resume.json()["code"] == "analysis_not_paused"
