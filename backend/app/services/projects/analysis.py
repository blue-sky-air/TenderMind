"""Analysis job creation and query services."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import ConflictError, NotFoundError, UnprocessableError
from app.core.time import utcnow
from app.repositories import analysis as analysis_repo
from app.repositories import documents as document_repo
from app.repositories import retrieval_diagnostics as diagnostic_repo
from app.schemas.analysis_job import AnalysisJob, validate_analysis_transition
from app.schemas.api import AnalysisCreateRequest, RiskStatusUpdate, TaskStatusUpdate
from app.schemas.enums import (
    AnalysisJobStatus,
    DocumentRole,
    MatchStatus,
    RiskSeverity,
    TaskStatus,
)
from app.schemas.matching import MatchResult
from app.schemas.pipeline import ConsentConflictPolicy, PipelineSnapshot
from app.schemas.requirement import Requirement
from app.schemas.retrieval_diagnostics import RetrievalDiagnostic
from app.schemas.risk import Risk
from app.schemas.task import Task
from app.services.projects import pipeline as pipeline_service
from app.services.projects.projects import require_project


def create_analysis_job(
    session: Session,
    *,
    project_id: str,
    request: AnalysisCreateRequest,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> AnalysisJob:
    project_row = require_project(session, project_id)
    timestamp = now or utcnow()

    active = analysis_repo.get_active_job_row(session, project_id)
    if active is not None:
        raise ConflictError(
            "analysis_already_active",
            "项目已有进行中的分析任务",
            details={"analysis_job_id": active.id, "status": active.status},
        )
    latest_before = analysis_repo.get_latest_job_row(session, project_id)
    if latest_before is not None and latest_before.status == AnalysisJobStatus.paused.value:
        raise ConflictError(
            "analysis_paused",
            "项目存在已暂停的分析任务，请先继续该任务或等待其结束",
            details={"analysis_job_id": latest_before.id, "status": latest_before.status},
        )

    documents = document_repo.list_document_rows(session, project_id)
    tenders = [doc for doc in documents if doc.document_role == DocumentRole.tender.value]
    if not tenders:
        raise UnprocessableError(
            "tender_document_required",
            "创建分析任务前至少需要上传一份招标文件",
        )
    if len(tenders) > 1:
        raise UnprocessableError(
            "multiple_tender_documents_unsupported",
            "当前阶段每个项目仅支持一份招标文件",
        )

    base_date = request.base_date or timestamp.date()

    snapshot: PipelineSnapshot | None = None
    if settings is not None and not settings.demo_mode:
        override = (
            ConsentConflictPolicy(request.consent_resolution)
            if request.consent_resolution
            else None
        )
        resolution = pipeline_service.resolve_pipeline_for_job(
            session,
            project_row=project_row,
            settings=settings,
            policy_override=override,
        )
        if resolution.blockers or resolution.snapshot is None:
            raise ConflictError(
                "pipeline_consent_conflict",
                "流水线配置与文档外发许可或提供方可用性冲突，未启动分析",
                details={
                    "blockers": [item.model_dump(mode="json") for item in resolution.blockers],
                    "downgrades": [item.model_dump(mode="json") for item in resolution.downgrades],
                },
            )
        snapshot = resolution.snapshot
        if override is ConsentConflictPolicy.auto_downgrade and (
            request.remember_consent_resolution
        ):
            pipeline_service.remember_consent_policy(
                session, project_row=project_row, policy=override, now=timestamp
            )

    analysis_repo.clear_project_analysis_results(session, project_id)
    analysis_repo.create_analysis_job_row(
        session,
        project_id=project_id,
        base_date=base_date,
        now=timestamp,
        pipeline_snapshot=snapshot.model_dump(mode="json") if snapshot else None,
        pipeline_config_hash=snapshot.effective_config_hash if snapshot else None,
    )
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError(
            "analysis_already_active",
            "项目已有进行中的分析任务",
        ) from exc

    latest = analysis_repo.get_latest_job_row(session, project_id)
    if latest is None:
        raise NotFoundError("analysis_job_not_found", "未找到分析任务")
    return analysis_repo.analysis_job_to_schema(latest)


def pause_analysis_job(
    session: Session, *, project_id: str, now: datetime | None = None
) -> AnalysisJob:
    """Request a cooperative pause; the worker honors it at the next stage/batch boundary."""
    require_project(session, project_id)
    row = analysis_repo.get_latest_job_row(session, project_id)
    if row is None:
        raise NotFoundError("analysis_job_not_found", "项目尚未创建分析任务")
    if row.status == AnalysisJobStatus.paused.value:
        return analysis_repo.analysis_job_to_schema(row)  # idempotent
    if row.status in (
        AnalysisJobStatus.completed.value,
        AnalysisJobStatus.failed.value,
    ):
        raise ConflictError(
            "analysis_not_active", "分析任务已结束，无法暂停", details={"status": row.status}
        )
    # NOTE: do not touch heartbeat_at here - it is the worker's liveness
    # signal; refreshing it from the API would delay stale-job recovery.
    row.pause_requested = True
    session.commit()
    session.refresh(row)
    return analysis_repo.analysis_job_to_schema(row)


def resume_analysis_job(
    session: Session, *, project_id: str, now: datetime | None = None
) -> AnalysisJob:
    """Requeue a paused job; staged checkpoints make it continue, not restart."""
    require_project(session, project_id)
    row = analysis_repo.get_latest_job_row(session, project_id)
    if row is None:
        raise NotFoundError("analysis_job_not_found", "项目尚未创建分析任务")
    if row.status != AnalysisJobStatus.paused.value:
        raise ConflictError(
            "analysis_not_paused",
            "分析任务未处于暂停状态，无法继续",
            details={"status": row.status},
        )
    validate_analysis_transition(AnalysisJobStatus(row.status), AnalysisJobStatus.queued)
    row.pause_requested = False
    row.status = AnalysisJobStatus.queued.value
    row.current_step = None
    row.completed_at = None
    row.error_code = None
    row.error_message = None
    row.heartbeat_at = now or utcnow()
    session.commit()
    session.refresh(row)
    return analysis_repo.analysis_job_to_schema(row)


def get_current_analysis_job(session: Session, project_id: str) -> AnalysisJob:
    require_project(session, project_id)
    row = analysis_repo.get_latest_job_row(session, project_id)
    if row is None:
        raise NotFoundError("analysis_job_not_found", "项目尚未创建分析任务")
    return analysis_repo.analysis_job_to_schema(row)


def list_requirements(session: Session, project_id: str) -> list[Requirement]:
    require_project(session, project_id)
    return analysis_repo.list_requirement_schemas(session, project_id)


def list_matches(
    session: Session,
    project_id: str,
    *,
    status: MatchStatus | None = None,
    severity: RiskSeverity | None = None,
) -> list[MatchResult]:
    require_project(session, project_id)
    return analysis_repo.list_match_schemas(session, project_id, status=status, severity=severity)


def list_retrieval_diagnostics(
    session: Session,
    project_id: str,
    *,
    analysis_job_id: str | None = None,
    requirement_id: str | None = None,
) -> list[RetrievalDiagnostic]:
    require_project(session, project_id)
    return diagnostic_repo.list_retrieval_diagnostic_schemas(
        session,
        project_id,
        analysis_job_id=analysis_job_id,
        requirement_id=requirement_id,
    )


def list_risks(
    session: Session,
    project_id: str,
    *,
    severity: RiskSeverity | None = None,
) -> list[Risk]:
    require_project(session, project_id)
    return analysis_repo.list_risk_schemas(session, project_id, severity=severity)


def list_tasks(
    session: Session,
    project_id: str,
    *,
    status: TaskStatus | None = None,
) -> list[Task]:
    require_project(session, project_id)
    return analysis_repo.list_task_schemas(session, project_id, status=status)


def update_task_status(
    session: Session,
    *,
    project_id: str,
    task_id: str,
    request: TaskStatusUpdate,
) -> Task:
    require_project(session, project_id)
    row = analysis_repo.get_task_row(session, task_id, project_id=project_id)
    if row is None:
        raise NotFoundError("task_not_found", "未找到指定待办任务")
    row.status = request.status.value
    session.commit()
    return analysis_repo.task_to_schema(row)


def update_risk_status(
    session: Session,
    *,
    project_id: str,
    risk_id: str,
    request: RiskStatusUpdate,
    now: datetime | None = None,
) -> Risk:
    require_project(session, project_id)
    row = analysis_repo.get_risk_row(session, risk_id, project_id=project_id)
    if row is None:
        raise NotFoundError("risk_not_found", "未找到指定风险记录")
    row.status = request.status.value
    note = (request.status_note or "").strip()
    row.status_note = note or None
    row.status_updated_at = now or utcnow()
    session.commit()
    return analysis_repo.risk_to_schema(row)


def resolve_severity_filter(
    risk: RiskSeverity | None,
    severity: RiskSeverity | None,
) -> RiskSeverity | None:
    if risk is not None and severity is not None and risk != severity:
        raise UnprocessableError(
            "conflicting_severity_filters",
            "risk 与 severity 筛选条件冲突，请只提交一个",
        )
    return risk or severity
