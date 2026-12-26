"""SQLAlchemy ORM tables for the Phase 1 minimal schema.

The ORM table names and constraints must stay in sync with the Alembic
migration in `backend/migrations/versions/0001_initial_schema.py`.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

ANALYSIS_ACTIVE_STATUSES_SQL = (
    "'queued','parsing','extracting_requirements','extracting_materials',"
    "'retrieving_evidence','matching','checking_rules'"
)

JSON_OBJECT = dict[str, Any]
JSON_LIST = list[Any]


class ProjectRow(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    project_code: Mapped[str | None] = mapped_column(String(128))
    purchaser: Mapped[str | None] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text)
    pipeline_config: Mapped[JSON_OBJECT | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        Index("ix_projects_created_at", "created_at"),
        CheckConstraint("length(btrim(name)) > 0", name="name_not_blank"),
    )


class DocumentRow(Base):
    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    file_name: Mapped[str] = mapped_column(Text, nullable=False)
    file_type: Mapped[str] = mapped_column(String(16), nullable=False, default="pdf")
    document_role: Mapped[str] = mapped_column(String(32), nullable=False)
    material_type: Mapped[str | None] = mapped_column(String(64))
    material_type_confidence: Mapped[float | None] = mapped_column(Float)
    classification_status: Mapped[str | None] = mapped_column(String(32))
    classification_signals: Mapped[JSON_LIST] = mapped_column(JSONB, nullable=False, default=list)
    data_origin: Mapped[str] = mapped_column(String(32), nullable=False)
    external_processing_allowed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    external_processing_note: Mapped[str | None] = mapped_column(Text)
    external_mineru_allowed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    external_llm_allowed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    external_embedding_allowed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    external_reranker_allowed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    storage_path: Mapped[str] = mapped_column(Text, nullable=False)
    page_count: Mapped[int | None] = mapped_column(Integer)
    parse_status: Mapped[str] = mapped_column(String(32), nullable=False, default="uploaded")
    parsed_document: Mapped[JSON_OBJECT | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        UniqueConstraint("project_id", "sha256", name="uq_documents_project_sha256"),
        CheckConstraint("file_type = 'pdf'", name="file_type_pdf"),
        CheckConstraint("size_bytes >= 0", name="size_non_negative"),
        CheckConstraint(
            "parse_status IN ('uploaded','parsing','parsed','failed','requires_manual_review')",
            name="parse_status_valid",
        ),
        CheckConstraint(
            "document_role IN ('tender','enterprise_material')",
            name="document_role_valid",
        ),
        CheckConstraint(
            "data_origin IN ('public_real','synthetic','user_upload')",
            name="data_origin_valid",
        ),
        CheckConstraint(
            "(document_role = 'enterprise_material' AND material_type IS NOT NULL) OR "
            "(document_role = 'tender' AND material_type IS NULL)",
            name="role_material_type_consistent",
        ),
        CheckConstraint(
            "NOT external_processing_allowed OR "
            "(external_processing_note IS NOT NULL AND "
            "length(btrim(external_processing_note)) > 0)",
            name="external_note_required",
        ),
        Index("ix_documents_project_created", "project_id", "created_at"),
    )


class DocumentBlockRow(Base):
    __tablename__ = "document_blocks"

    document_id: Mapped[str] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True
    )
    block_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    order_index: Mapped[int] = mapped_column(Integer, nullable=False)
    block_type: Mapped[str] = mapped_column(String(32), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    bbox: Mapped[JSON_OBJECT | None] = mapped_column(JSONB)
    lines: Mapped[JSON_LIST] = mapped_column(JSONB, nullable=False, default=list)
    table: Mapped[JSON_OBJECT | None] = mapped_column(JSONB)
    warnings: Mapped[JSON_LIST] = mapped_column(JSONB, nullable=False, default=list)

    __table_args__ = (
        CheckConstraint("page_number >= 1", name="page_number_positive"),
        Index("ix_document_blocks_doc_page", "document_id", "page_number"),
        Index("ix_document_blocks_project", "project_id"),
    )


class AnalysisJobRow(Base):
    __tablename__ = "analysis_jobs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="queued")
    current_step: Mapped[str | None] = mapped_column(String(32))
    base_date: Mapped[date | None] = mapped_column(Date)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    pause_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    step_completed_at: Mapped[JSON_OBJECT] = mapped_column(JSONB, nullable=False, default=dict)
    # Checkpoint: material extraction responses keyed by document_id, stored
    # as soon as the extracting_materials stage finishes so a resumed job
    # does not repeat those LLM calls. Null until that stage completes.
    material_extractions: Mapped[JSON_OBJECT | None] = mapped_column(JSONB)
    pipeline_snapshot: Mapped[JSON_OBJECT | None] = mapped_column(JSONB)
    pipeline_config_hash: Mapped[str | None] = mapped_column(String(64))

    __table_args__ = (
        CheckConstraint(
            "status IN ('queued','parsing','extracting_requirements',"
            "'extracting_materials','retrieving_evidence','matching','checking_rules',"
            "'paused','completed','failed')",
            name="status_valid",
        ),
        CheckConstraint("attempt >= 0", name="attempt_non_negative"),
        CheckConstraint(
            "(status NOT IN ('parsing','extracting_requirements','extracting_materials',"
            "'retrieving_evidence','matching','checking_rules') OR current_step = status) OR "
            "(status = 'queued' AND current_step IS NULL) OR "
            "(status = 'paused' AND current_step IN ('parsing','extracting_requirements',"
            "'extracting_materials','retrieving_evidence','matching','checking_rules'))",
            name="active_step_consistent",
        ),
        CheckConstraint(
            "status NOT IN ('completed','failed') OR completed_at IS NOT NULL",
            name="terminal_completed_at",
        ),
        CheckConstraint(
            "status <> 'completed' OR current_step IS NULL",
            name="completed_no_step",
        ),
        CheckConstraint(
            "status <> 'failed' OR (error_code IS NOT NULL AND length(btrim(error_code)) > 0 "
            "AND error_message IS NOT NULL AND length(btrim(error_message)) > 0)",
            name="failed_error_required",
        ),
        Index("ix_analysis_jobs_project_created", "project_id", "created_at"),
        Index("ix_analysis_jobs_status", "status"),
        Index(
            "uq_analysis_jobs_active_project",
            "project_id",
            unique=True,
            postgresql_where=text(f"status IN ({ANALYSIS_ACTIVE_STATUSES_SQL})"),
        ),
    )


class ProviderRunRow(Base):
    __tablename__ = "provider_runs"

    id: Mapped[str] = mapped_column(String(96), primary_key=True)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    analysis_job_id: Mapped[str | None] = mapped_column(
        ForeignKey("analysis_jobs.id", ondelete="CASCADE")
    )
    provider: Mapped[str] = mapped_column(String(128), nullable=False)
    model: Mapped[str] = mapped_column(String(255), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(128), nullable=False)
    input_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    output_hash: Mapped[str | None] = mapped_column(String(64))
    call_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    token_usage: Mapped[JSON_OBJECT | None] = mapped_column(JSONB)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    success: Mapped[bool] = mapped_column(Boolean, nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        CheckConstraint("call_count >= 0", name="call_count_non_negative"),
        CheckConstraint("latency_ms IS NULL OR latency_ms >= 0", name="latency_non_negative"),
        CheckConstraint(
            "success OR (error_code IS NOT NULL AND length(btrim(error_code)) > 0 "
            "AND error_message IS NOT NULL AND length(btrim(error_message)) > 0)",
            name="failed_run_error_required",
        ),
        Index("ix_provider_runs_project", "project_id"),
        Index("ix_provider_runs_job", "analysis_job_id"),
    )


class RetrievalDiagnosticRow(Base):
    __tablename__ = "retrieval_diagnostics"

    id: Mapped[str] = mapped_column(String(96), primary_key=True)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    analysis_job_id: Mapped[str] = mapped_column(
        ForeignKey("analysis_jobs.id", ondelete="CASCADE"), nullable=False
    )
    job_attempt: Mapped[int] = mapped_column(Integer, nullable=False)
    requirement_id: Mapped[str] = mapped_column(String(96), nullable=False)
    match_id: Mapped[str | None] = mapped_column(String(96))
    requirement_category: Mapped[str] = mapped_column(String(32), nullable=False)
    requirement_mandatory: Mapped[bool] = mapped_column(Boolean, nullable=False)
    route: Mapped[str] = mapped_column(String(24), nullable=False)
    diagnostic_schema_version: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    config_version: Mapped[str] = mapped_column(String(64), nullable=False)
    retrieval_policy_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    retrieval_config_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    implementation_sha256: Mapped[str | None] = mapped_column(String(64))
    release_version: Mapped[str | None] = mapped_column(String(128))
    top_k: Mapped[int] = mapped_column(Integer, nullable=False)
    min_score: Mapped[float] = mapped_column(Float, nullable=False)
    facts_summary_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)
    facts_version: Mapped[str | None] = mapped_column(String(128))
    config_missing_fields: Mapped[JSON_OBJECT] = mapped_column(JSONB, nullable=False, default=dict)

    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    trace: Mapped[JSON_OBJECT | None] = mapped_column(JSONB(none_as_null=True))
    candidates: Mapped[JSON_LIST] = mapped_column(JSONB, nullable=False, default=list)
    citation: Mapped[JSON_OBJECT | None] = mapped_column(JSONB(none_as_null=True))

    __table_args__ = (
        UniqueConstraint(
            "analysis_job_id",
            "requirement_id",
            name="uq_retrieval_diagnostics_job_requirement",
        ),
        CheckConstraint(
            "requirement_category IN "
            "('qualification','business','technical','scoring','submission')",
            name="category_valid",
        ),
        CheckConstraint(
            "route IN ('retrieved','submission_route')",
            name="route_valid",
        ),
        CheckConstraint(
            "(route = 'retrieved' AND trace IS NOT NULL) OR "
            "(route = 'submission_route' AND trace IS NULL)",
            name="route_trace_consistent",
        ),
        CheckConstraint("job_attempt >= 1", name="job_attempt_positive"),
        CheckConstraint("top_k >= 0", name="top_k_non_negative"),
        CheckConstraint("latency_ms >= 0", name="latency_non_negative"),
        Index("ix_retrieval_diagnostics_project_created", "project_id", "created_at"),
        Index("ix_retrieval_diagnostics_job", "analysis_job_id"),
        Index("ix_retrieval_diagnostics_requirement", "requirement_id"),
        Index("ix_retrieval_diagnostics_config", "retrieval_config_hash"),
    )


class RequirementRow(Base):
    __tablename__ = "requirements"

    id: Mapped[str] = mapped_column(String(96), primary_key=True)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    analysis_job_id: Mapped[str] = mapped_column(
        ForeignKey("analysis_jobs.id", ondelete="CASCADE"), nullable=False
    )
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    mandatory: Mapped[bool] = mapped_column(Boolean, nullable=False)
    condition: Mapped[JSON_OBJECT | None] = mapped_column(JSONB)
    source: Mapped[JSON_OBJECT] = mapped_column(JSONB, nullable=False)
    extraction_warnings: Mapped[JSON_LIST] = mapped_column(JSONB, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "category IN ('qualification','business','technical','scoring','submission')",
            name="category_valid",
        ),
        Index("ix_requirements_project", "project_id"),
        Index("ix_requirements_job", "analysis_job_id"),
    )


class MatchRow(Base):
    __tablename__ = "matches"

    id: Mapped[str] = mapped_column(String(96), primary_key=True)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    analysis_job_id: Mapped[str] = mapped_column(
        ForeignKey("analysis_jobs.id", ondelete="CASCADE"), nullable=False
    )
    requirement_id: Mapped[str] = mapped_column(
        ForeignKey("requirements.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    reasoning: Mapped[str] = mapped_column(Text, nullable=False)
    evidence: Mapped[JSON_LIST] = mapped_column(JSONB, nullable=False, default=list)
    rule_results: Mapped[JSON_LIST] = mapped_column(JSONB, nullable=False, default=list)
    requires_human_review: Mapped[bool] = mapped_column(Boolean, nullable=False)
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="unreviewed")
    review_note: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    provider: Mapped[str] = mapped_column(String(128), nullable=False)
    model: Mapped[str] = mapped_column(String(255), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(128), nullable=False)
    provider_run_id: Mapped[str] = mapped_column(ForeignKey("provider_runs.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "status IN ('matched','missing','partially_matched','mismatch','expired',"
            "'pending_review')",
            name="status_valid",
        ),
        CheckConstraint(
            "review_status IN ('unreviewed','confirmed','needs_followup')",
            name="review_status_valid",
        ),
        Index("ix_matches_project", "project_id"),
        Index("ix_matches_project_status", "project_id", "status"),
        Index("ix_matches_job", "analysis_job_id"),
        Index("ix_matches_requirement", "requirement_id"),
        Index("ix_matches_provider_run", "provider_run_id"),
    )


class RiskRow(Base):
    __tablename__ = "risks"

    id: Mapped[str] = mapped_column(String(96), primary_key=True)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    analysis_job_id: Mapped[str] = mapped_column(
        ForeignKey("analysis_jobs.id", ondelete="CASCADE"), nullable=False
    )
    requirement_id: Mapped[str] = mapped_column(
        ForeignKey("requirements.id", ondelete="CASCADE"), nullable=False
    )
    match_id: Mapped[str] = mapped_column(
        ForeignKey("matches.id", ondelete="CASCADE"), nullable=False
    )
    risk_type: Mapped[str] = mapped_column(String(128), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    evidence: Mapped[JSON_LIST] = mapped_column(JSONB, nullable=False, default=list)
    suggestion: Mapped[str] = mapped_column(Text, nullable=False)
    requires_human_review: Mapped[bool] = mapped_column(Boolean, nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="open", server_default="open"
    )
    status_note: Mapped[str | None] = mapped_column(Text)
    status_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "severity IN ('critical','high','medium','low','info')",
            name="severity_valid",
        ),
        CheckConstraint(
            "status IN ('open','acknowledged','dismissed')",
            name="status_valid",
        ),
        Index("ix_risks_project", "project_id"),
        Index("ix_risks_project_severity", "project_id", "severity"),
        Index("ix_risks_job", "analysis_job_id"),
        Index("ix_risks_requirement", "requirement_id"),
        Index("ix_risks_match", "match_id"),
    )


class TaskRow(Base):
    __tablename__ = "tasks"

    id: Mapped[str] = mapped_column(String(96), primary_key=True)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    analysis_job_id: Mapped[str] = mapped_column(
        ForeignKey("analysis_jobs.id", ondelete="CASCADE"), nullable=False
    )
    requirement_id: Mapped[str | None] = mapped_column(
        ForeignKey("requirements.id", ondelete="CASCADE")
    )
    risk_id: Mapped[str | None] = mapped_column(ForeignKey("risks.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="todo")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        CheckConstraint("priority IN ('high','medium','low')", name="priority_valid"),
        CheckConstraint("status IN ('todo','in_progress','completed')", name="status_valid"),
        CheckConstraint(
            "requirement_id IS NOT NULL OR risk_id IS NOT NULL",
            name="reference_required",
        ),
        Index("ix_tasks_project", "project_id"),
        Index("ix_tasks_project_status", "project_id", "status"),
        Index("ix_tasks_job", "analysis_job_id"),
        Index("ix_tasks_requirement", "requirement_id"),
        Index("ix_tasks_risk", "risk_id"),
    )
