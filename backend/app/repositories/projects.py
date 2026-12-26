"""Project persistence helpers."""

from __future__ import annotations

from datetime import datetime
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.tables import ProjectRow
from app.schemas.pipeline import default_pipeline_config
from app.schemas.project import Project


def project_to_schema(row: ProjectRow) -> Project:
    return Project.model_validate(
        {
            "id": row.id,
            "name": row.name,
            "project_code": row.project_code,
            "purchaser": row.purchaser,
            "description": row.description,
            "created_at": row.created_at,
            "updated_at": row.updated_at,
        }
    )


def create_project_row(
    session: Session,
    *,
    name: str,
    project_code: str | None,
    purchaser: str | None,
    description: str | None,
    now: datetime,
) -> ProjectRow:
    row = ProjectRow(
        id=f"proj_{uuid4().hex}",
        name=name,
        project_code=project_code,
        purchaser=purchaser,
        description=description,
        pipeline_config=default_pipeline_config().model_dump(mode="json"),
        created_at=now,
        updated_at=now,
    )
    session.add(row)
    return row


def get_project_row(session: Session, project_id: str) -> ProjectRow | None:
    return session.get(ProjectRow, project_id)


def list_project_rows(session: Session) -> list[ProjectRow]:
    stmt = select(ProjectRow).order_by(ProjectRow.created_at.desc(), ProjectRow.id)
    return list(session.scalars(stmt))
