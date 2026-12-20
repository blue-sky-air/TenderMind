"""Project lifecycle services."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.core.time import utcnow
from app.models.tables import ProjectRow
from app.repositories import documents as document_repo
from app.repositories import projects as project_repo
from app.schemas.api import ProjectCreate, ProjectDetail
from app.schemas.project import Project


def require_project(session: Session, project_id: str) -> ProjectRow:
    row = project_repo.get_project_row(session, project_id)
    if row is None:
        raise NotFoundError("project_not_found", "未找到指定项目")
    return row


def create_project(
    session: Session,
    request: ProjectCreate,
    *,
    now: datetime | None = None,
) -> Project:
    timestamp = now or utcnow()
    row = project_repo.create_project_row(
        session,
        name=request.name,
        project_code=request.project_code,
        purchaser=request.purchaser,
        description=request.description,
        now=timestamp,
    )
    session.commit()
    return project_repo.project_to_schema(row)


def list_projects(session: Session) -> list[Project]:
    return [project_repo.project_to_schema(row) for row in project_repo.list_project_rows(session)]


def get_project_detail(session: Session, project_id: str) -> ProjectDetail:
    row = require_project(session, project_id)
    return ProjectDetail(
        project=project_repo.project_to_schema(row),
        documents=document_repo.list_document_schemas(session, project_id),
    )
