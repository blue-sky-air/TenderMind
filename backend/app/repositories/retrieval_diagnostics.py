"""Persistence and read helpers for production retrieval diagnostics."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.tables import RetrievalDiagnosticRow
from app.schemas.retrieval_diagnostics import (
    RETRIEVAL_DIAGNOSTIC_SCHEMA_VERSION,
    RetrievalDiagnostic,
)

if TYPE_CHECKING:
    from app.services.analysis.retrieval_diagnostics import RequirementRetrievalDiagnostic


def retrieval_diagnostic_id(analysis_job_id: str, requirement_id: str) -> str:
    """Deterministic ID makes repeated persistence of the same job replaceable."""

    payload = f"tendermind:retrieval_diagnostic:{analysis_job_id}:{requirement_id}"
    return f"rdiag_{uuid5(NAMESPACE_URL, payload).hex}"


def replace_job_retrieval_diagnostics(
    session: Session,
    *,
    job_id: str,
    project_id: str,
    job_attempt: int,
    records: list[RequirementRetrievalDiagnostic],
    now: datetime,
) -> int:
    """Replace one job's diagnostic snapshot inside the caller's transaction.

    The caller must commit; on failure the transaction is rolled back so an
    incomplete or failed write never appears as a successful diagnostic row.
    """

    session.execute(
        delete(RetrievalDiagnosticRow).where(
            RetrievalDiagnosticRow.analysis_job_id == job_id
        )
    )
    rows: list[RetrievalDiagnosticRow] = []
    for record in records:
        identity = record.config
        rows.append(
            RetrievalDiagnosticRow(
                id=retrieval_diagnostic_id(job_id, record.requirement_id),
                project_id=project_id,
                analysis_job_id=job_id,
                job_attempt=job_attempt,
                requirement_id=record.requirement_id,
                match_id=record.match_id,
                requirement_category=record.requirement_category,
                requirement_mandatory=record.requirement_mandatory,
                route=record.route,
                diagnostic_schema_version=RETRIEVAL_DIAGNOSTIC_SCHEMA_VERSION,
                created_at=now,
                config_version=identity.config_version,
                retrieval_policy_hash=identity.retrieval_policy_hash,
                retrieval_config_hash=identity.retrieval_config_hash,
                implementation_sha256=identity.implementation_sha256,
                release_version=identity.release_version,
                top_k=identity.top_k,
                min_score=identity.min_score,
                facts_summary_enabled=identity.facts_summary_enabled,
                facts_version=identity.facts_version,
                config_missing_fields=dict(identity.missing_fields),
                latency_ms=record.latency_ms,
                trace=record.trace,
                candidates=list(record.candidates),
                citation=record.citation,
            )
        )
    session.add_all(rows)
    session.flush()
    return len(rows)


def retrieval_diagnostic_to_schema(row: RetrievalDiagnosticRow) -> RetrievalDiagnostic:
    return RetrievalDiagnostic.model_validate(
        {
            "id": row.id,
            "project_id": row.project_id,
            "analysis_job_id": row.analysis_job_id,
            "job_attempt": row.job_attempt,
            "requirement_id": row.requirement_id,
            "match_id": row.match_id,
            "requirement_category": row.requirement_category,
            "requirement_mandatory": row.requirement_mandatory,
            "route": row.route,
            "diagnostic_schema_version": row.diagnostic_schema_version,
            "created_at": row.created_at,
            "config_version": row.config_version,
            "retrieval_policy_hash": row.retrieval_policy_hash,
            "retrieval_config_hash": row.retrieval_config_hash,
            "implementation_sha256": row.implementation_sha256,
            "release_version": row.release_version,
            "top_k": row.top_k,
            "min_score": row.min_score,
            "facts_summary_enabled": row.facts_summary_enabled,
            "facts_version": row.facts_version,
            "config_missing_fields": dict(row.config_missing_fields or {}),
            "latency_ms": row.latency_ms,
            "trace": row.trace,
            "candidates": row.candidates or [],
            "citation": row.citation,
        }
    )


def list_retrieval_diagnostic_rows(
    session: Session,
    project_id: str,
    *,
    analysis_job_id: str | None = None,
    requirement_id: str | None = None,
) -> list[RetrievalDiagnosticRow]:
    stmt = select(RetrievalDiagnosticRow).where(
        RetrievalDiagnosticRow.project_id == project_id
    )
    if analysis_job_id is not None:
        stmt = stmt.where(RetrievalDiagnosticRow.analysis_job_id == analysis_job_id)
    if requirement_id is not None:
        stmt = stmt.where(RetrievalDiagnosticRow.requirement_id == requirement_id)
    stmt = stmt.order_by(
        RetrievalDiagnosticRow.created_at,
        RetrievalDiagnosticRow.analysis_job_id,
        RetrievalDiagnosticRow.requirement_id,
    )
    return list(session.scalars(stmt))


def list_retrieval_diagnostic_schemas(
    session: Session,
    project_id: str,
    *,
    analysis_job_id: str | None = None,
    requirement_id: str | None = None,
) -> list[RetrievalDiagnostic]:
    return [
        retrieval_diagnostic_to_schema(row)
        for row in list_retrieval_diagnostic_rows(
            session,
            project_id,
            analysis_job_id=analysis_job_id,
            requirement_id=requirement_id,
        )
    ]
