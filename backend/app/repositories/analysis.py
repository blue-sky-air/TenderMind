"""Analysis job, results, and provider-run persistence helpers."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from uuid import uuid4

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models.tables import (
    AnalysisJobRow,
    MatchRow,
    ProviderRunRow,
    RequirementRow,
    RetrievalDiagnosticRow,
    RiskRow,
    TaskRow,
)
from app.ports import AnalysisResult
from app.schemas.analysis_job import (
    ACTIVE_ANALYSIS_STATUSES,
    AnalysisJob,
    validate_analysis_transition,
)
from app.schemas.enums import (
    AnalysisJobStatus,
    MatchStatus,
    ParseStatus,
    RiskSeverity,
    TaskStatus,
)
from app.schemas.evidence import EvidenceRef
from app.schemas.matching import MatchResult, RuleResult
from app.schemas.provider import ProviderRun, ProviderRunMeta
from app.schemas.requirement import Requirement
from app.schemas.risk import Risk
from app.schemas.task import Task


def _step_map(raw: dict | None) -> dict:
    return dict(raw or {})


def analysis_job_to_schema(row: AnalysisJobRow) -> AnalysisJob:
    return AnalysisJob.model_validate(
        {
            "id": row.id,
            "project_id": row.project_id,
            "status": row.status,
            "current_step": row.current_step,
            "base_date": row.base_date,
            "attempt": row.attempt,
            "pause_requested": bool(row.pause_requested),
            "error_code": row.error_code,
            "error_message": row.error_message,
            "created_at": row.created_at,
            "started_at": row.started_at,
            "heartbeat_at": row.heartbeat_at,
            "completed_at": row.completed_at,
            "step_completed_at": _step_map(row.step_completed_at),
            "pipeline_snapshot": row.pipeline_snapshot,
            "pipeline_config_hash": row.pipeline_config_hash,
        }
    )


def requirement_to_schema(row: RequirementRow) -> Requirement:
    return Requirement.model_validate(
        {
            "id": row.id,
            "project_id": row.project_id,
            "category": row.category,
            "name": row.name,
            "description": row.description,
            "mandatory": row.mandatory,
            "condition": row.condition,
            "source": EvidenceRef.model_validate(row.source),
            "extraction_warnings": list(row.extraction_warnings or []),
        }
    )


def match_to_schema(row: MatchRow) -> MatchResult:
    return MatchResult.model_validate(
        {
            "id": row.id,
            "requirement_id": row.requirement_id,
            "status": row.status,
            "reasoning": row.reasoning,
            "evidence": [EvidenceRef.model_validate(item) for item in row.evidence or []],
            "rule_results": [RuleResult.model_validate(item) for item in row.rule_results or []],
            "requires_human_review": row.requires_human_review,
            "review_status": row.review_status,
            "review_note": row.review_note,
            "reviewed_at": row.reviewed_at,
            "provider": row.provider,
            "model": row.model,
            "prompt_version": row.prompt_version,
            "provider_run_id": row.provider_run_id,
        }
    )


def risk_to_schema(row: RiskRow) -> Risk:
    return Risk.model_validate(
        {
            "id": row.id,
            "project_id": row.project_id,
            "requirement_id": row.requirement_id,
            "match_id": row.match_id,
            "risk_type": row.risk_type,
            "severity": row.severity,
            "description": row.description,
            "evidence": [EvidenceRef.model_validate(item) for item in row.evidence or []],
            "suggestion": row.suggestion,
            "requires_human_review": row.requires_human_review,
            "status": row.status or "open",
            "status_note": row.status_note,
            "status_updated_at": row.status_updated_at,
        }
    )


def task_to_schema(row: TaskRow) -> Task:
    return Task.model_validate(
        {
            "id": row.id,
            "project_id": row.project_id,
            "requirement_id": row.requirement_id,
            "risk_id": row.risk_id,
            "title": row.title,
            "description": row.description,
            "priority": row.priority,
            "status": row.status,
        }
    )


def provider_run_to_schema(row: ProviderRunRow) -> ProviderRun:
    return ProviderRun.model_validate(
        {
            "id": row.id,
            "provider": row.provider,
            "model": row.model,
            "prompt_version": row.prompt_version,
            "input_hash": row.input_hash,
            "output_hash": row.output_hash,
            "call_count": row.call_count,
            "token_usage": row.token_usage,
            "latency_ms": row.latency_ms,
            "success": row.success,
            "error_code": row.error_code,
            "error_message": row.error_message,
            "project_id": row.project_id,
            "analysis_job_id": row.analysis_job_id,
            "created_at": row.created_at,
        }
    )


def get_job_row(session: Session, job_id: str) -> AnalysisJobRow | None:
    return session.get(AnalysisJobRow, job_id)


def get_latest_job_row(session: Session, project_id: str) -> AnalysisJobRow | None:
    stmt = (
        select(AnalysisJobRow)
        .where(AnalysisJobRow.project_id == project_id)
        .order_by(AnalysisJobRow.created_at.desc(), AnalysisJobRow.id.desc())
        .limit(1)
    )
    return session.scalar(stmt)


def get_active_job_row(session: Session, project_id: str) -> AnalysisJobRow | None:
    active_values = [
        status.value for status in (AnalysisJobStatus.queued, *ACTIVE_ANALYSIS_STATUSES)
    ]
    stmt = (
        select(AnalysisJobRow)
        .where(
            AnalysisJobRow.project_id == project_id,
            AnalysisJobRow.status.in_(active_values),
        )
        .order_by(AnalysisJobRow.created_at.desc())
        .limit(1)
    )
    return session.scalar(stmt)


def create_analysis_job_row(
    session: Session,
    *,
    project_id: str,
    base_date: date,
    now: datetime,
    pipeline_snapshot: dict | None = None,
    pipeline_config_hash: str | None = None,
) -> AnalysisJobRow:
    row = AnalysisJobRow(
        id=f"job_{uuid4().hex}",
        project_id=project_id,
        status=AnalysisJobStatus.queued.value,
        current_step=None,
        base_date=base_date,
        attempt=1,
        error_code=None,
        error_message=None,
        created_at=now,
        started_at=None,
        heartbeat_at=None,
        completed_at=None,
        step_completed_at={},
        pipeline_snapshot=pipeline_snapshot,
        pipeline_config_hash=pipeline_config_hash,
    )
    session.add(row)
    return row


def clear_project_analysis_results(session: Session, project_id: str) -> None:
    """Remove previous project results before creating a new analysis job.

    Provider runs remain as historical audit records linked to previous jobs.
    """

    for table in (TaskRow, RiskRow, MatchRow, RequirementRow):
        session.execute(delete(table).where(table.project_id == project_id))


def has_analysis_history(session: Session, project_id: str) -> bool:
    """Return True when the project has any analysis job record (any status)."""

    stmt = select(AnalysisJobRow.id).where(AnalysisJobRow.project_id == project_id).limit(1)
    return session.scalar(stmt) is not None


def clear_project_analysis_and_jobs(session: Session, project_id: str) -> None:
    """Clear results, provider runs, diagnostics and jobs so a project starts fresh."""

    for table in (
        TaskRow,
        RiskRow,
        MatchRow,
        RequirementRow,
        ProviderRunRow,
        RetrievalDiagnosticRow,
        AnalysisJobRow,
    ):
        session.execute(delete(table).where(table.project_id == project_id))
    session.flush()


def clear_job_outputs(session: Session, job_id: str) -> None:
    """Delete outputs for one job so retries never duplicate rows."""

    for table in (
        TaskRow,
        RiskRow,
        MatchRow,
        RequirementRow,
        ProviderRunRow,
        RetrievalDiagnosticRow,
    ):
        session.execute(delete(table).where(table.analysis_job_id == job_id))
    session.flush()


def claim_next_queued_job(session: Session, now: datetime) -> AnalysisJob | None:
    stmt = (
        select(AnalysisJobRow)
        .where(AnalysisJobRow.status == AnalysisJobStatus.queued.value)
        .order_by(AnalysisJobRow.created_at, AnalysisJobRow.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    row = session.scalar(stmt)
    if row is None:
        return None
    validate_analysis_transition(AnalysisJobStatus(row.status), AnalysisJobStatus.parsing)
    row.status = AnalysisJobStatus.parsing.value
    row.current_step = AnalysisJobStatus.parsing.value
    row.started_at = row.started_at or now
    row.heartbeat_at = now
    row.completed_at = None
    row.error_code = None
    row.error_message = None
    session.commit()
    return analysis_job_to_schema(row)


def list_stale_active_job_rows(
    session: Session,
    *,
    now: datetime,
    timeout_seconds: float,
) -> list[AnalysisJobRow]:
    cutoff = now - timedelta(seconds=timeout_seconds)
    active_values = [status.value for status in ACTIVE_ANALYSIS_STATUSES]
    heartbeat_or_fallback = func.coalesce(
        AnalysisJobRow.heartbeat_at, AnalysisJobRow.started_at, AnalysisJobRow.created_at
    )
    stmt = (
        select(AnalysisJobRow)
        .where(
            AnalysisJobRow.status.in_(active_values),
            heartbeat_or_fallback < cutoff,
        )
        .order_by(AnalysisJobRow.created_at, AnalysisJobRow.id)
        .with_for_update(skip_locked=True)
    )
    return list(session.scalars(stmt))


def requeue_stale_job_row(session: Session, row: AnalysisJobRow, now: datetime) -> AnalysisJob:
    current = AnalysisJobStatus(row.status)
    validate_analysis_transition(current, AnalysisJobStatus.queued)
    row.status = AnalysisJobStatus.queued.value
    row.current_step = None
    row.completed_at = None
    row.error_code = None
    row.error_message = None
    row.attempt += 1
    row.heartbeat_at = None
    row.step_completed_at = {}
    session.commit()
    return analysis_job_to_schema(row)


def fail_job_row(
    session: Session,
    row: AnalysisJobRow,
    *,
    code: str,
    message: str,
    now: datetime,
) -> AnalysisJob:
    validate_analysis_transition(AnalysisJobStatus(row.status), AnalysisJobStatus.failed)
    row.status = AnalysisJobStatus.failed.value
    row.current_step = None
    row.error_code = code
    row.error_message = message
    row.completed_at = now
    row.heartbeat_at = now
    session.commit()
    return analysis_job_to_schema(row)


def transition_job_row(
    session: Session,
    row: AnalysisJobRow,
    *,
    target: AnalysisJobStatus,
    now: datetime,
    completed_step: str | None = None,
) -> AnalysisJob:
    validate_analysis_transition(AnalysisJobStatus(row.status), target)
    if row.started_at is None:
        row.started_at = now
    row.status = target.value
    row.heartbeat_at = now
    if target in ACTIVE_ANALYSIS_STATUSES:
        row.current_step = target.value
        row.error_code = None
        row.error_message = None
        row.completed_at = None
    elif target == AnalysisJobStatus.completed:
        row.current_step = None
        row.completed_at = now
        row.error_code = None
        row.error_message = None
    steps = _step_map(row.step_completed_at)
    if completed_step is not None:
        steps[completed_step] = now.isoformat()
        row.step_completed_at = steps
    session.commit()
    return analysis_job_to_schema(row)


def touch_job_heartbeat(session: Session, row: AnalysisJobRow, now: datetime) -> None:
    row.heartbeat_at = now
    session.commit()


def persist_provider_runs(
    session: Session,
    *,
    job_id: str,
    project_id: str,
    runs: list[ProviderRunMeta],
    now: datetime,
) -> None:
    """Append provider-run rows for one stage (checkpoint-friendly)."""
    run_rows: list[ProviderRunRow] = []
    for meta in runs:
        run_schema = _provider_run_schema(meta, project_id=project_id, job_id=job_id, now=now)
        run_rows.append(
            ProviderRunRow(
                id=run_schema.id,
                project_id=run_schema.project_id,
                analysis_job_id=run_schema.analysis_job_id,
                provider=run_schema.provider,
                model=run_schema.model,
                prompt_version=run_schema.prompt_version,
                input_hash=run_schema.input_hash,
                output_hash=run_schema.output_hash,
                call_count=run_schema.call_count,
                token_usage=(
                    run_schema.token_usage.model_dump(mode="json")
                    if run_schema.token_usage is not None
                    else None
                ),
                latency_ms=run_schema.latency_ms,
                success=run_schema.success,
                error_code=run_schema.error_code,
                error_message=run_schema.error_message,
                created_at=now,
            )
        )
    session.add_all(run_rows)
    session.flush()


def _insert_requirements(
    session: Session,
    *,
    job_id: str,
    project_id: str,
    requirements: list[Requirement],
    now: datetime,
) -> None:
    for requirement in requirements:
        session.add(
            RequirementRow(
                id=requirement.id,
                project_id=project_id,
                analysis_job_id=job_id,
                category=requirement.category.value,
                name=requirement.name,
                description=requirement.description,
                mandatory=requirement.mandatory,
                condition=requirement.condition,
                source=requirement.source.model_dump(mode="json"),
                extraction_warnings=list(requirement.extraction_warnings),
                created_at=now,
            )
        )
    session.flush()


def persist_requirements(
    session: Session,
    *,
    job_id: str,
    project_id: str,
    requirements: list[Requirement],
    provider_runs: list[ProviderRunMeta],
    now: datetime,
) -> None:
    """Checkpoint-persist one stage's requirements (clears prior job outputs)."""
    clear_job_outputs(session, job_id)
    persist_provider_runs(
        session, job_id=job_id, project_id=project_id, runs=provider_runs, now=now
    )
    _insert_requirements(
        session, job_id=job_id, project_id=project_id, requirements=requirements, now=now
    )


def persist_requirements_and_provider_runs(
    session: Session,
    *,
    job_id: str,
    project_id: str,
    result: AnalysisResult,
    now: datetime,
) -> None:
    persist_requirements(
        session,
        job_id=job_id,
        project_id=project_id,
        requirements=result.requirements,
        provider_runs=list(result.provider_runs),
        now=now,
    )


def list_job_requirement_schemas(session: Session, job_id: str) -> list[Requirement]:
    stmt = (
        select(RequirementRow)
        .where(RequirementRow.analysis_job_id == job_id)
        .order_by(RequirementRow.created_at, RequirementRow.id)
    )
    return [requirement_to_schema(row) for row in session.scalars(stmt)]


def list_job_match_schemas(session: Session, job_id: str) -> list[MatchResult]:
    stmt = (
        select(MatchRow)
        .where(MatchRow.analysis_job_id == job_id)
        .order_by(MatchRow.created_at, MatchRow.id)
    )
    return [match_to_schema(row) for row in session.scalars(stmt)]


def _provider_run_schema(
    meta: ProviderRunMeta, *, project_id: str, job_id: str, now: datetime
) -> ProviderRun:
    return ProviderRun.model_validate(
        {
            **meta.model_dump(mode="json"),
            "project_id": project_id,
            "analysis_job_id": job_id,
            "created_at": now,
        }
    )


def persist_matches(
    session: Session,
    *,
    job_id: str,
    project_id: str,
    matches: list[MatchResult],
    now: datetime,
) -> None:
    session.add_all(
        [
            MatchRow(
                id=match.id,
                project_id=project_id,
                analysis_job_id=job_id,
                requirement_id=match.requirement_id,
                status=match.status.value,
                reasoning=match.reasoning,
                evidence=[item.model_dump(mode="json") for item in match.evidence],
                rule_results=[item.model_dump(mode="json") for item in match.rule_results],
                requires_human_review=match.requires_human_review,
                review_status=match.review_status.value,
                review_note=match.review_note,
                reviewed_at=match.reviewed_at,
                provider=match.provider,
                model=match.model,
                prompt_version=match.prompt_version,
                provider_run_id=match.provider_run_id,
                created_at=now,
            )
            for match in matches
        ]
    )
    session.flush()


def persist_risks_and_tasks(
    session: Session,
    *,
    job_id: str,
    project_id: str,
    risks: list[Risk],
    tasks: list[Task],
    now: datetime,
) -> None:
    session.add_all(
        [
            RiskRow(
                id=risk.id,
                project_id=project_id,
                analysis_job_id=job_id,
                requirement_id=risk.requirement_id,
                match_id=risk.match_id,
                risk_type=risk.risk_type,
                severity=risk.severity.value,
                description=risk.description,
                evidence=[item.model_dump(mode="json") for item in risk.evidence],
                suggestion=risk.suggestion,
                requires_human_review=risk.requires_human_review,
                status=risk.status.value,
                status_note=risk.status_note,
                status_updated_at=risk.status_updated_at,
                created_at=now,
            )
            for risk in risks
        ]
    )
    session.flush()
    session.add_all(
        [
            TaskRow(
                id=task.id,
                project_id=project_id,
                analysis_job_id=job_id,
                requirement_id=task.requirement_id,
                risk_id=task.risk_id,
                title=task.title,
                description=task.description,
                priority=task.priority.value,
                status=task.status.value,
                created_at=now,
            )
            for task in tasks
        ]
    )
    session.flush()


def list_requirement_schemas(session: Session, project_id: str) -> list[Requirement]:
    stmt = (
        select(RequirementRow)
        .where(RequirementRow.project_id == project_id)
        .order_by(RequirementRow.created_at, RequirementRow.id)
    )
    return [requirement_to_schema(row) for row in session.scalars(stmt)]


def list_match_schemas(
    session: Session,
    project_id: str,
    *,
    status: MatchStatus | None = None,
    severity: RiskSeverity | None = None,
) -> list[MatchResult]:
    stmt = select(MatchRow).where(MatchRow.project_id == project_id)
    if status is not None:
        stmt = stmt.where(MatchRow.status == status.value)
    if severity is not None:
        severity_match_ids = select(RiskRow.match_id).where(
            RiskRow.project_id == project_id,
            RiskRow.severity == severity.value,
        )
        stmt = stmt.where(MatchRow.id.in_(severity_match_ids))
    stmt = stmt.order_by(MatchRow.created_at, MatchRow.id)
    return [match_to_schema(row) for row in session.scalars(stmt)]


def list_risk_schemas(
    session: Session,
    project_id: str,
    *,
    severity: RiskSeverity | None = None,
) -> list[Risk]:
    stmt = select(RiskRow).where(RiskRow.project_id == project_id)
    if severity is not None:
        stmt = stmt.where(RiskRow.severity == severity.value)
    stmt = stmt.order_by(RiskRow.created_at, RiskRow.id)
    return [risk_to_schema(row) for row in session.scalars(stmt)]


def list_task_schemas(
    session: Session,
    project_id: str,
    *,
    status: TaskStatus | None = None,
) -> list[Task]:
    stmt = select(TaskRow).where(TaskRow.project_id == project_id)
    if status is not None:
        stmt = stmt.where(TaskRow.status == status.value)
    stmt = stmt.order_by(TaskRow.created_at, TaskRow.id)
    return [task_to_schema(row) for row in session.scalars(stmt)]


def get_match_row(session: Session, match_id: str) -> MatchRow | None:
    return session.get(MatchRow, match_id)


def get_risk_row(session: Session, risk_id: str, *, project_id: str) -> RiskRow | None:
    stmt = select(RiskRow).where(
        RiskRow.id == risk_id,
        RiskRow.project_id == project_id,
    )
    return session.scalar(stmt)


def get_task_row(session: Session, task_id: str, *, project_id: str) -> TaskRow | None:
    stmt = select(TaskRow).where(
        TaskRow.id == task_id,
        TaskRow.project_id == project_id,
    )
    return session.scalar(stmt)


def list_provider_run_rows(session: Session, job_id: str) -> list[ProviderRunRow]:
    stmt = (
        select(ProviderRunRow)
        .where(ProviderRunRow.analysis_job_id == job_id)
        .order_by(ProviderRunRow.created_at, ProviderRunRow.id)
    )
    return list(session.scalars(stmt))


def count_project_results(session: Session, project_id: str) -> dict[str, int]:
    """Count persisted results for project (used by integration tests)."""

    return {
        "requirements": session.scalar(
            select(func.count())
            .select_from(RequirementRow)
            .where(RequirementRow.project_id == project_id)
        )
        or 0,
        "matches": session.scalar(
            select(func.count()).select_from(MatchRow).where(MatchRow.project_id == project_id)
        )
        or 0,
        "risks": session.scalar(
            select(func.count()).select_from(RiskRow).where(RiskRow.project_id == project_id)
        )
        or 0,
        "tasks": session.scalar(
            select(func.count()).select_from(TaskRow).where(TaskRow.project_id == project_id)
        )
        or 0,
        "provider_runs": session.scalar(
            select(func.count())
            .select_from(ProviderRunRow)
            .where(ProviderRunRow.project_id == project_id)
        )
        or 0,
    }


def parsed_document_statuses(session: Session, project_id: str) -> list[ParseStatus]:
    from app.models.tables import DocumentRow

    stmt = select(DocumentRow.parse_status).where(DocumentRow.project_id == project_id)
    return [ParseStatus(value) for value in session.scalars(stmt)]
