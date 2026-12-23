"""Requirement, match, risk, task, and human-review endpoints."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import DbSession
from app.schemas.api import MatchReviewRequest, RiskStatusUpdate, TaskStatusUpdate
from app.schemas.enums import MatchStatus, RiskSeverity, TaskStatus
from app.schemas.matching import MatchResult
from app.schemas.requirement import Requirement
from app.schemas.retrieval_diagnostics import RetrievalDiagnostic
from app.schemas.risk import Risk
from app.schemas.task import Task
from app.services.projects import analysis as analysis_service
from app.services.review import service as review_service

router = APIRouter(tags=["results"])


@router.get("/projects/{project_id}/requirements", response_model=list[Requirement])
def list_requirements(project_id: str, session: DbSession) -> list[Requirement]:
    return analysis_service.list_requirements(session, project_id)


@router.get("/projects/{project_id}/matches", response_model=list[MatchResult])
def list_matches(
    project_id: str,
    session: DbSession,
    status: MatchStatus | None = None,
    risk: RiskSeverity | None = None,
    severity: RiskSeverity | None = None,
) -> list[MatchResult]:
    severity_filter = analysis_service.resolve_severity_filter(risk, severity)
    return analysis_service.list_matches(
        session,
        project_id,
        status=status,
        severity=severity_filter,
    )


@router.get(
    "/projects/{project_id}/retrieval-diagnostics",
    response_model=list[RetrievalDiagnostic],
)
def list_retrieval_diagnostics(
    project_id: str,
    session: DbSession,
    analysis_job_id: str | None = None,
    requirement_id: str | None = None,
) -> list[RetrievalDiagnostic]:
    return analysis_service.list_retrieval_diagnostics(
        session,
        project_id,
        analysis_job_id=analysis_job_id,
        requirement_id=requirement_id,
    )


@router.get("/projects/{project_id}/risks", response_model=list[Risk])
def list_risks(
    project_id: str,
    session: DbSession,
    severity: RiskSeverity | None = None,
) -> list[Risk]:
    return analysis_service.list_risks(session, project_id, severity=severity)


@router.patch("/projects/{project_id}/risks/{risk_id}", response_model=Risk)
def update_risk_status(
    project_id: str,
    risk_id: str,
    payload: RiskStatusUpdate,
    session: DbSession,
) -> Risk:
    return analysis_service.update_risk_status(
        session,
        project_id=project_id,
        risk_id=risk_id,
        request=payload,
    )


@router.get("/projects/{project_id}/tasks", response_model=list[Task])
def list_tasks(
    project_id: str,
    session: DbSession,
    status: TaskStatus | None = None,
) -> list[Task]:
    return analysis_service.list_tasks(session, project_id, status=status)


@router.patch("/projects/{project_id}/tasks/{task_id}", response_model=Task)
def update_task_status(
    project_id: str,
    task_id: str,
    payload: TaskStatusUpdate,
    session: DbSession,
) -> Task:
    return analysis_service.update_task_status(
        session,
        project_id=project_id,
        task_id=task_id,
        request=payload,
    )


@router.post("/matches/{match_id}/review", response_model=MatchResult)
def review_match(
    match_id: str,
    payload: MatchReviewRequest,
    session: DbSession,
) -> MatchResult:
    return review_service.review_match(session, match_id=match_id, request=payload)
