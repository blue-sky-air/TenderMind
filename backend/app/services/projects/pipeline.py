"""Project pipeline-config persistence, preview, and job resolution."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.time import utcnow
from app.models.tables import ProjectRow
from app.repositories import documents as document_repo
from app.schemas.api import PipelineConfigPreviewResponse
from app.schemas.pipeline import (
    ConsentConflictPolicy,
    PipelineConfig,
    default_pipeline_config,
    matching_preset_id,
)
from app.services.pipeline.availability import build_provider_availability
from app.services.pipeline.resolver import (
    PipelineResolution,
    consent_from_document,
    resolve_pipeline,
)
from app.services.projects.projects import require_project


def get_stored_pipeline_config(project_row: ProjectRow) -> PipelineConfig:
    raw = project_row.pipeline_config
    if not raw:
        return default_pipeline_config()
    return PipelineConfig.model_validate(raw)


def get_project_pipeline_config(session: Session, *, project_id: str) -> PipelineConfig:
    row = require_project(session, project_id)
    return get_stored_pipeline_config(row)


def update_project_pipeline_config(
    session: Session,
    *,
    project_id: str,
    config: PipelineConfig,
    now: datetime | None = None,
) -> PipelineConfig:
    row = require_project(session, project_id)
    row.pipeline_config = config.model_dump(mode="json")
    row.updated_at = now or utcnow()
    session.commit()
    session.refresh(row)
    return get_stored_pipeline_config(row)


def preview_project_pipeline_config(
    session: Session,
    *,
    project_id: str,
    settings: Settings,
    config: PipelineConfig | None = None,
) -> PipelineConfigPreviewResponse:
    row = require_project(session, project_id)
    selected = config or get_stored_pipeline_config(row)
    documents = document_repo.list_document_schemas(session, project_id)
    resolution = resolve_pipeline(
        selected,
        [consent_from_document(document) for document in documents],
        build_provider_availability(settings),
    )
    effective = resolution.effective
    return PipelineConfigPreviewResponse(
        project_id=project_id,
        selected=selected,
        effective=effective,
        preset_id=matching_preset_id(effective) if effective else None,
        customized=matching_preset_id(effective) is None if effective else False,
        effective_config_hash=effective.config_hash() if effective else None,
        outbound_targets=(resolution.snapshot.outbound_targets if resolution.snapshot else []),
        downgrades=resolution.downgrades,
        blockers=resolution.blockers,
    )


def resolve_pipeline_for_job(
    session: Session,
    *,
    project_row: ProjectRow,
    settings: Settings,
    policy_override: ConsentConflictPolicy | None = None,
) -> PipelineResolution:
    selected = get_stored_pipeline_config(project_row)
    documents = document_repo.list_document_schemas(session, project_row.id)
    return resolve_pipeline(
        selected,
        [consent_from_document(document) for document in documents],
        build_provider_availability(settings),
        policy_override=policy_override,
    )


def remember_consent_policy(
    session: Session,
    *,
    project_row: ProjectRow,
    policy: ConsentConflictPolicy,
    now: datetime | None = None,
) -> PipelineConfig:
    config = get_stored_pipeline_config(project_row)
    config.consent_conflict_policy = policy
    project_row.pipeline_config = config.model_dump(mode="json")
    project_row.updated_at = now or utcnow()
    session.flush()
    return config
