"""Analysis job creation and status endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Body

from app.api.deps import (
    AnalyzerResolverDep,
    AppSettings,
    DbSession,
    ParserResolverDep,
)
from app.schemas.analysis_job import AnalysisJob
from app.schemas.api import AnalysisCreateRequest
from app.services.projects import analysis as analysis_service
from app.worker.providers import ensure_analysis_providers_available

router = APIRouter(tags=["analysis"])


@router.post("/projects/{project_id}/analysis", response_model=AnalysisJob, status_code=201)
def create_analysis_job(
    project_id: str,
    session: DbSession,
    settings: AppSettings,
    parser_resolver: ParserResolverDep,
    analyzer_resolver: AnalyzerResolverDep,
    payload: Annotated[AnalysisCreateRequest | None, Body()] = None,
) -> AnalysisJob:
    ensure_analysis_providers_available(
        settings,
        parser_resolver=parser_resolver,
        analyzer_resolver=analyzer_resolver,
    )
    return analysis_service.create_analysis_job(
        session,
        project_id=project_id,
        request=payload or AnalysisCreateRequest(),
        settings=settings,
    )


@router.post("/projects/{project_id}/analysis/pause", response_model=AnalysisJob)
def pause_analysis_job(project_id: str, session: DbSession) -> AnalysisJob:
    return analysis_service.pause_analysis_job(session, project_id=project_id)


@router.post("/projects/{project_id}/analysis/resume", response_model=AnalysisJob)
def resume_analysis_job(project_id: str, session: DbSession) -> AnalysisJob:
    return analysis_service.resume_analysis_job(session, project_id=project_id)


@router.get("/projects/{project_id}/analysis", response_model=AnalysisJob)
def get_current_analysis_job(project_id: str, session: DbSession) -> AnalysisJob:
    return analysis_service.get_current_analysis_job(session, project_id)
