"""Project lifecycle services."""

from __future__ import annotations

import logging
import shutil
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import ConflictError, NotFoundError
from app.core.time import utcnow
from app.models.tables import AnalysisJobRow, MatchRow, ProjectRow, RiskRow
from app.repositories import analysis as analysis_repo
from app.repositories import documents as document_repo
from app.repositories import projects as project_repo
from app.schemas.api import DashboardSummary, ProjectCreate, ProjectDetail, ProjectUpdate
from app.schemas.project import Project

logger = logging.getLogger("tendermind.projects")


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


def update_project(session: Session, *, project_id: str, request: ProjectUpdate) -> Project:
    row = require_project(session, project_id)
    for field_name in request.model_fields_set:
        setattr(row, field_name, getattr(request, field_name))
    row.updated_at = utcnow()
    session.commit()
    session.refresh(row)
    return project_repo.project_to_schema(row)


def delete_project(session: Session, *, settings: Settings, project_id: str) -> None:
    """Delete a project with all its documents, files and analysis results.

    Database rows cascade via FK ``ondelete=CASCADE``; uploaded files under
    ``<upload_dir>/<project_id>/`` are removed after the row commits.
    Blocked while an analysis job is active.
    """
    row = require_project(session, project_id)
    active_job = analysis_repo.get_active_job_row(session, project_id)
    if active_job is not None:
        raise ConflictError(
            "analysis_already_active",
            "项目已有进行中的分析任务，暂不能删除项目",
            details={"analysis_job_id": active_job.id, "status": active_job.status},
        )
    session.delete(row)
    session.commit()

    try:
        upload_root = settings.resolved_upload_dir.resolve()
        project_dir = (upload_root / project_id).resolve()
        if project_dir.is_relative_to(upload_root) and project_dir.exists():
            shutil.rmtree(project_dir, ignore_errors=True)
    except OSError:
        logger.warning("failed to remove deleted project files from disk")


def get_project_detail(session: Session, project_id: str) -> ProjectDetail:
    row = require_project(session, project_id)
    return ProjectDetail(
        project=project_repo.project_to_schema(row),
        documents=document_repo.list_document_schemas(session, project_id),
    )


def get_dashboard_summary(session: Session) -> DashboardSummary:
    """Aggregate cross-project metrics for the home dashboard."""

    project_count = session.scalar(select(func.count()).select_from(ProjectRow)) or 0

    # A project counts as analyzed only when its latest analysis job is completed,
    # so stale historical jobs never make a cleared/failed project look analyzed.
    latest_status_by_project: dict[str, str] = {}
    jobs = session.scalars(
        select(AnalysisJobRow).order_by(
            AnalysisJobRow.created_at.desc(),
            AnalysisJobRow.id.desc(),
        )
    )
    for job in jobs:
        if job.project_id not in latest_status_by_project:
            latest_status_by_project[job.project_id] = job.status
    analyzed_project_count = sum(
        1 for status in latest_status_by_project.values() if status == "completed"
    )

    pending_review_count = (
        session.scalar(
            select(func.count())
            .select_from(MatchRow)
            .where(MatchRow.review_status == "unreviewed")
        )
        or 0
    )
    high_risk_count = (
        session.scalar(
            select(func.count())
            .select_from(RiskRow)
            .where(
                RiskRow.severity.in_(("critical", "high")),
                RiskRow.status != "dismissed",
            )
        )
        or 0
    )
    return DashboardSummary(
        project_count=project_count,
        analyzed_project_count=analyzed_project_count,
        pending_review_count=pending_review_count,
        high_risk_count=high_risk_count,
    )
