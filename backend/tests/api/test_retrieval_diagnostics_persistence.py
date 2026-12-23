"""Integration tests for production retrieval diagnostic persistence (Task H)."""

from __future__ import annotations

import logging
import re

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.config import Settings
from app.db.session import Database
from app.models.tables import RetrievalDiagnosticRow
from app.ports import AnalysisInput, AnalysisResult
from app.repositories import analysis as analysis_repo
from app.repositories import retrieval_diagnostics as diagnostic_repo
from app.schemas.enums import MatchStatus, RequirementCategory
from app.schemas.evidence import EvidenceRef
from app.schemas.matching import MatchResult
from app.schemas.provider import ProviderRunMeta
from app.schemas.requirement import Requirement
from app.schemas.retrieval_diagnostics import CitationDiagnostic, CitationRejection
from app.services.analysis.engine import AnalysisDiagnostics
from app.services.analysis.retrieval import (
    PRODUCTION_RETRIEVAL_CONFIG,
    EvidenceIndex,
    MaterialRecord,
)
from app.services.analysis.retrieval_diagnostics import (
    RequirementRetrievalDiagnostic,
    build_candidate_diagnostics,
    build_retrieval_config_identity,
)
from app.worker import Worker
from tests.api.helpers import create_project, create_project_with_documents

QUERY_ONLY_MARKER = "QUERY-ONLY-SECRET-73f"


class DiagnosticAnalyzer:
    """Deterministic analyzer that returns real RetrievalTrace diagnostics."""

    def __init__(self, *, top_k: int = 6) -> None:
        self.top_k = top_k
        self.last_diagnostics: AnalysisDiagnostics | None = None

    def analyze(self, request: AnalysisInput) -> AnalysisResult:
        raise AssertionError("worker should prefer analyze_with_diagnostics")

    def analyze_with_diagnostics(
        self, request: AnalysisInput
    ) -> tuple[AnalysisResult, AnalysisDiagnostics]:
        diagnostics = AnalysisDiagnostics()
        run = ProviderRunMeta(
            id=f"prun_diag_{request.project.id}",
            provider="test_provider",
            model="test_model",
            prompt_version="match_evidence_v1",
            input_hash="a" * 64,
            output_hash="b" * 64,
            call_count=1,
            latency_ms=3,
            success=True,
        )
        tender_block = request.tender.pages[0].blocks[0]
        material = request.enterprise_materials[0]
        material_page = material.pages[0]
        material_block = material_page.blocks[0]
        requirement_id = f"req_diag_{request.project.id}_1"
        submission_requirement_id = f"req_diag_{request.project.id}_submission"
        match_id = f"match_diag_{request.project.id}_1"
        submission_match_id = f"match_diag_{request.project.id}_submission"
        requirement = Requirement(
            id=requirement_id,
            project_id=request.project.id,
            category=RequirementCategory.qualification,
            name=f"营业执照 {QUERY_ONLY_MARKER}",
            description=f"提供营业执照 {QUERY_ONLY_MARKER}",
            mandatory=True,
            source=EvidenceRef(
                document_id=request.tender.document_id,
                page_number=tender_block.page_number,
                block_ids=[tender_block.block_id],
                source_text=tender_block.text,
            ),
        )
        submission_requirement = Requirement(
            id=submission_requirement_id,
            project_id=request.project.id,
            category=RequirementCategory.submission,
            name="单一方案投标",
            description="投标文件只能有一个方案投标",
            mandatory=True,
            source=EvidenceRef(
                document_id=request.tender.document_id,
                page_number=tender_block.page_number,
                block_ids=[tender_block.block_id],
                source_text=tender_block.text,
            ),
        )
        evidence = EvidenceRef(
            document_id=material.document_id,
            page_number=material_block.page_number,
            block_ids=[material_block.block_id],
            source_text=material_block.text,
        )
        match = MatchResult(
            id=match_id,
            requirement_id=requirement.id,
            status=MatchStatus.matched,
            reasoning="测试匹配",
            evidence=[evidence],
            rule_results=[],
            requires_human_review=False,
            provider=run.provider,
            model=run.model,
            prompt_version=run.prompt_version,
            provider_run_id=run.id,
        )
        submission_match = MatchResult(
            id=submission_match_id,
            requirement_id=submission_requirement.id,
            status=MatchStatus.pending_review,
            reasoning="转人工复核",
            evidence=[],
            rule_results=[],
            requires_human_review=True,
            provider=run.provider,
            model=run.model,
            prompt_version=run.prompt_version,
            provider_run_id=run.id,
        )
        identity = build_retrieval_config_identity(
            PRODUCTION_RETRIEVAL_CONFIG,
            top_k=self.top_k,
            min_score=0.05,
            facts_summary_enabled=True,
            facts_version="extract_material_facts_v2",
        )
        index = EvidenceIndex(
            [
                MaterialRecord(project_id=request.project.id, document=doc)
                for doc in request.enterprise_materials
            ],
            config=PRODUCTION_RETRIEVAL_CONFIG,
        )
        candidates, trace = index.search_with_trace(
            project_id=request.project.id,
            requirement=requirement,
            top_k=self.top_k,
            min_score=0.05,
        )
        assert candidates, "fixture retrieval should produce a candidate"
        citation = CitationDiagnostic(
            proposed_count=2,
            accepted_count=1,
            dropped_count=1,
            duplicate_ignored_count=0,
            reason_counts={
                "parse_verify_failed": 1,
                "out_of_project": 0,
                "not_in_candidates": 0,
                "source_text_mismatch": 0,
            },
            rejected=[
                CitationRejection(
                    document_id=material.document_id,
                    page_number=1,
                    block_ids=["ghost_block"],
                    reason_code="parse_verify_failed",
                )
            ],
        )
        diagnostics.retrieval_diagnostics.extend(
            [
                RequirementRetrievalDiagnostic(
                    requirement_id=requirement.id,
                    match_id=match.id,
                    requirement_category=requirement.category.value,
                    requirement_mandatory=True,
                    route="retrieved",
                    config=identity,
                    latency_ms=7,
                    trace=trace.to_dict(),
                    candidates=build_candidate_diagnostics(candidates),
                    citation=citation.model_dump(mode="json"),
                ),
                RequirementRetrievalDiagnostic(
                    requirement_id=submission_requirement.id,
                    match_id=submission_match.id,
                    requirement_category=submission_requirement.category.value,
                    requirement_mandatory=True,
                    route="submission_route",
                    config=identity,
                    latency_ms=0,
                    trace=None,
                    candidates=[],
                    citation=None,
                ),
            ]
        )
        self.last_diagnostics = diagnostics
        return (
            AnalysisResult(
                requirements=[requirement, submission_requirement],
                matches=[match, submission_match],
                risks=[],
                tasks=[],
                provider_runs=[run],
            ),
            diagnostics,
        )


def _run_with_analyzer(
    client: TestClient,
    settings: Settings,
    database: Database,
    *,
    top_k: int = 6,
):
    flow = create_project_with_documents(client)
    project_id = flow["project"]["id"]
    created = client.post(
        f"/api/v1/projects/{project_id}/analysis",
        json={"base_date": "2025-08-28"},
    )
    assert created.status_code == 201, created.text
    job_id = created.json()["id"]
    created_analyzers: list[DiagnosticAnalyzer] = []

    def resolver(_settings):
        analyzer = DiagnosticAnalyzer(top_k=top_k)
        created_analyzers.append(analyzer)
        return analyzer

    worker = Worker(
        settings=settings,
        database=database,
        analyzer_resolver=resolver,
    )
    assert worker.run_once() == job_id
    job = client.get(f"/api/v1/projects/{project_id}/analysis").json()
    assert job["status"] == "completed", job
    return project_id, job_id, created_analyzers[-1]


def test_worker_persists_and_api_reads_retrieval_diagnostics_without_raw_text(
    client: TestClient,
    settings: Settings,
    database: Database,
) -> None:
    project_id, job_id, _ = _run_with_analyzer(client, settings, database)

    response = client.get(f"/api/v1/projects/{project_id}/retrieval-diagnostics")
    assert response.status_code == 200, response.text
    diagnostics = response.json()
    assert len(diagnostics) == 2
    by_requirement = {item["requirement_id"]: item for item in diagnostics}
    retrieved_requirement_id = f"req_diag_{project_id}_1"
    submission_requirement_id = f"req_diag_{project_id}_submission"

    retrieved = by_requirement[retrieved_requirement_id]
    assert retrieved["project_id"] == project_id
    assert retrieved["analysis_job_id"] == job_id
    assert retrieved["job_attempt"] == 1
    assert retrieved["match_id"] == f"match_diag_{project_id}_1"
    assert retrieved["requirement_category"] == "qualification"
    assert retrieved["requirement_mandatory"] is True
    assert retrieved["route"] == "retrieved"
    assert retrieved["diagnostic_schema_version"] == "p2_retrieval_diagnostics_v1"
    assert retrieved["config_version"] == "scheme_a_v1"
    assert retrieved["retrieval_policy_hash"] == PRODUCTION_RETRIEVAL_CONFIG.config_hash
    assert retrieved["retrieval_config_hash"] != retrieved["retrieval_policy_hash"]
    assert len(retrieved["retrieval_config_hash"]) == 64
    assert retrieved["implementation_sha256"] is not None
    assert len(retrieved["implementation_sha256"]) == 64
    assert retrieved["release_version"] is None
    assert retrieved["config_missing_fields"]["release_version"] == (
        "release_version_not_configured"
    )
    assert retrieved["top_k"] == 6
    assert retrieved["min_score"] == 0.05
    assert retrieved["facts_summary_enabled"] is True
    assert retrieved["facts_version"] == "extract_material_facts_v2"
    assert retrieved["latency_ms"] == 7
    assert retrieved["trace"]["returned"] == len(retrieved["candidates"])
    assert retrieved["candidates"]
    candidate = retrieved["candidates"][0]
    assert candidate["rank"] == 1
    assert candidate["document_id"]
    assert candidate["page_number"] >= 1
    assert candidate["block_ids"]
    assert "score" in candidate
    assert "source_text" not in candidate
    assert retrieved["citation"]["proposed_count"] == 2
    assert retrieved["citation"]["accepted_count"] == 1
    assert retrieved["citation"]["dropped_count"] == 1
    assert retrieved["citation"]["reason_counts"]["parse_verify_failed"] == 1
    assert retrieved["citation"]["rejected"][0]["document_id"]
    assert "source_text" not in retrieved["citation"]["rejected"][0]

    submission = by_requirement[submission_requirement_id]
    assert submission["route"] == "submission_route"
    assert submission["match_id"] == f"match_diag_{project_id}_submission"
    assert submission["trace"] is None
    assert submission["candidates"] == []
    assert submission["citation"] is None

    # Filtering by job/requirement and project isolation.
    filtered_job = client.get(
        f"/api/v1/projects/{project_id}/retrieval-diagnostics",
        params={"analysis_job_id": job_id},
    ).json()
    assert len(filtered_job) == 2
    filtered_req = client.get(
        f"/api/v1/projects/{project_id}/retrieval-diagnostics",
        params={"requirement_id": retrieved_requirement_id},
    ).json()
    assert [item["requirement_id"] for item in filtered_req] == [retrieved_requirement_id]
    other_project = create_project(client, name="另一个项目")
    assert (
        client.get(
            f"/api/v1/projects/{other_project['id']}/retrieval-diagnostics"
        ).json()
        == []
    )
    missing_project = client.get("/api/v1/projects/proj_missing/retrieval-diagnostics")
    assert missing_project.status_code == 404

    serialized = response.text
    assert QUERY_ONLY_MARKER not in serialized
    assert "STUB00000000000000X" not in serialized
    assert '"source_text":' not in serialized
    assert "sk-" not in serialized

    with database.session() as session:
        count = session.scalar(
            select(func.count()).select_from(RetrievalDiagnosticRow)
        )
        assert count == 2


def test_duplicate_diagnostic_persistence_replaces_job_snapshot_idempotently(
    client: TestClient,
    settings: Settings,
    database: Database,
) -> None:
    project_id, job_id, analyzer = _run_with_analyzer(client, settings, database)
    assert analyzer.last_diagnostics is not None
    before = client.get(f"/api/v1/projects/{project_id}/retrieval-diagnostics").json()
    before_by_id = {item["id"]: item for item in before}

    with database.session() as session:
        job_row = analysis_repo.get_job_row(session, job_id)
        assert job_row is not None
        count = diagnostic_repo.replace_job_retrieval_diagnostics(
            session,
            job_id=job_id,
            project_id=project_id,
            job_attempt=job_row.attempt + 1,
            records=analyzer.last_diagnostics.retrieval_diagnostics,
            now=job_row.created_at,
        )
        session.commit()
        assert count == 2

    after = client.get(f"/api/v1/projects/{project_id}/retrieval-diagnostics").json()
    assert len(after) == 2
    assert {item["id"] for item in after} == set(before_by_id)
    assert all(item["job_attempt"] == 2 for item in after)
    # Re-persisting the same job must not duplicate rows.
    after_by_id = {item["id"]: item for item in after}
    for identifier in before_by_id:
        assert after_by_id[identifier]["requirement_id"] == before_by_id[identifier][
            "requirement_id"
        ]


def test_diagnostic_write_failure_is_isolated_from_analysis_result(
    client: TestClient,
    settings: Settings,
    database: Database,
    monkeypatch,
    caplog,
) -> None:
    flow = create_project_with_documents(client)
    project_id = flow["project"]["id"]
    created = client.post(
        f"/api/v1/projects/{project_id}/analysis",
        json={"base_date": "2025-08-28"},
    )
    assert created.status_code == 201, created.text
    job_id = created.json()["id"]

    def fail_replace(*_args, **_kwargs):
        raise RuntimeError("sk-secret-write-failure")

    monkeypatch.setattr(
        "app.repositories.retrieval_diagnostics.replace_job_retrieval_diagnostics",
        fail_replace,
    )
    worker = Worker(
        settings=settings,
        database=database,
        analyzer_resolver=lambda _settings: DiagnosticAnalyzer(),
        logger=logging.getLogger("test.worker.diagnostics"),
    )
    with caplog.at_level(logging.WARNING, logger="test.worker.diagnostics"):
        assert worker.run_once() == job_id

    job = client.get(f"/api/v1/projects/{project_id}/analysis").json()
    assert job["status"] == "completed"
    assert client.get(f"/api/v1/projects/{project_id}/requirements").json()
    assert client.get(f"/api/v1/projects/{project_id}/matches").json()
    assert (
        client.get(f"/api/v1/projects/{project_id}/retrieval-diagnostics").json() == []
    )
    assert any(
        "retrieval_diagnostics_persist_failed" in message for message in caplog.messages
    )
    assert all("sk-secret-write-failure" not in message for message in caplog.messages)
    with database.session() as session:
        assert (
            session.scalar(select(func.count()).select_from(RetrievalDiagnosticRow))
            == 0
        )
    # No unbounded retry: the completed job is not picked up again.
    assert worker.run_once() is None


def test_config_change_creates_distinct_diagnostic_cohort(
    client: TestClient,
    settings: Settings,
    database: Database,
) -> None:
    project_a, job_a, _ = _run_with_analyzer(client, settings, database, top_k=4)
    project_b, job_b, _ = _run_with_analyzer(client, settings, database, top_k=6)
    rows_a = client.get(f"/api/v1/projects/{project_a}/retrieval-diagnostics").json()
    rows_b = client.get(f"/api/v1/projects/{project_b}/retrieval-diagnostics").json()
    assert rows_a and rows_b
    retrieved_a = next(item for item in rows_a if item["route"] == "retrieved")
    retrieved_b = next(item for item in rows_b if item["route"] == "retrieved")
    assert retrieved_a["analysis_job_id"] == job_a
    assert retrieved_b["analysis_job_id"] == job_b
    assert retrieved_a["retrieval_policy_hash"] == retrieved_b["retrieval_policy_hash"]
    assert retrieved_a["retrieval_config_hash"] != retrieved_b["retrieval_config_hash"]
    assert retrieved_a["top_k"] == 4
    assert retrieved_b["top_k"] == 6
    assert re.fullmatch(r"[0-9a-f]{64}", retrieved_a["retrieval_config_hash"])
    assert re.fullmatch(r"[0-9a-f]{64}", retrieved_b["retrieval_config_hash"])
