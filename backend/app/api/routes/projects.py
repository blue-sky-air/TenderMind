"""Project endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Response

from app.api.deps import AppSettings, DbSession
from app.schemas.api import (
    PipelineConfigPreviewRequest,
    PipelineConfigPreviewResponse,
    ProjectCreate,
    ProjectDetail,
    ProjectUpdate,
)
from app.schemas.pipeline import PipelineConfig
from app.schemas.project import Project
from app.services.projects import pipeline as pipeline_service
from app.services.projects import projects as project_service

router = APIRouter(tags=["projects"])


@router.post("/projects", response_model=Project, status_code=201)
def create_project(payload: ProjectCreate, session: DbSession) -> Project:
    return project_service.create_project(session, payload)


@router.get("/projects", response_model=list[Project])
def list_projects(session: DbSession) -> list[Project]:
    return project_service.list_projects(session)


@router.patch("/projects/{project_id}", response_model=Project)
def update_project(project_id: str, payload: ProjectUpdate, session: DbSession) -> Project:
    return project_service.update_project(session, project_id=project_id, request=payload)


@router.delete("/projects/{project_id}", status_code=204)
def delete_project(project_id: str, session: DbSession, settings: AppSettings) -> Response:
    project_service.delete_project(session, settings=settings, project_id=project_id)
    return Response(status_code=204)


@router.get("/projects/{project_id}", response_model=ProjectDetail)
def get_project(project_id: str, session: DbSession) -> ProjectDetail:
    return project_service.get_project_detail(session, project_id)


@router.get("/projects/{project_id}/pipeline-config", response_model=PipelineConfig)
def get_pipeline_config(project_id: str, session: DbSession) -> PipelineConfig:
    return pipeline_service.get_project_pipeline_config(session, project_id=project_id)


@router.put("/projects/{project_id}/pipeline-config", response_model=PipelineConfig)
def update_pipeline_config(
    project_id: str, payload: PipelineConfig, session: DbSession
) -> PipelineConfig:
    return pipeline_service.update_project_pipeline_config(
        session, project_id=project_id, config=payload
    )


@router.post(
    "/projects/{project_id}/pipeline-config/preview",
    response_model=PipelineConfigPreviewResponse,
)
def preview_pipeline_config(
    project_id: str,
    payload: PipelineConfigPreviewRequest,
    session: DbSession,
    settings: AppSettings,
) -> PipelineConfigPreviewResponse:
    return pipeline_service.preview_project_pipeline_config(
        session, project_id=project_id, settings=settings, config=payload.config
    )
