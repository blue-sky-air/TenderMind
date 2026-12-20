"""Phase 1 initial schema (P1-03).

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-20
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_schema"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONB = postgresql.JSONB(astext_type=sa.Text())
ACTIVE_STATUSES = (
    "status IN ('queued','parsing','extracting_requirements','extracting_materials',"
    "'retrieving_evidence','matching','checking_rules')"
)


def upgrade() -> None:
    op.create_table(
        "projects",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("project_code", sa.String(length=128), nullable=True),
        sa.Column("purchaser", sa.String(length=255), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_projects"),
        sa.CheckConstraint("length(btrim(name)) > 0", name="name_not_blank"),
    )
    op.create_index("ix_projects_created_at", "projects", ["created_at"])

    op.create_table(
        "documents",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("project_id", sa.String(length=64), nullable=False),
        sa.Column("file_name", sa.Text(), nullable=False),
        sa.Column("file_type", sa.String(length=16), nullable=False),
        sa.Column("document_role", sa.String(length=32), nullable=False),
        sa.Column("material_type", sa.String(length=64), nullable=True),
        sa.Column("data_origin", sa.String(length=32), nullable=False),
        sa.Column("external_processing_allowed", sa.Boolean(), nullable=False),
        sa.Column("external_processing_note", sa.Text(), nullable=True),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("storage_path", sa.Text(), nullable=False),
        sa.Column("page_count", sa.Integer(), nullable=True),
        sa.Column("parse_status", sa.String(length=32), nullable=False),
        sa.Column("parsed_document", JSONB, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_documents"),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_documents_project_id_projects",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("project_id", "sha256", name="uq_documents_project_sha256"),
        sa.CheckConstraint("file_type = 'pdf'", name="file_type_pdf"),
        sa.CheckConstraint("size_bytes >= 0", name="size_non_negative"),
        sa.CheckConstraint(
            "parse_status IN ('uploaded','parsing','parsed','failed','requires_manual_review')",
            name="parse_status_valid",
        ),
        sa.CheckConstraint(
            "document_role IN ('tender','enterprise_material')",
            name="document_role_valid",
        ),
        sa.CheckConstraint(
            "data_origin IN ('public_real','synthetic','user_upload')",
            name="data_origin_valid",
        ),
        sa.CheckConstraint(
            "(document_role = 'enterprise_material' AND material_type IS NOT NULL) OR "
            "(document_role = 'tender' AND material_type IS NULL)",
            name="role_material_type_consistent",
        ),
        sa.CheckConstraint(
            "NOT external_processing_allowed OR "
            "(external_processing_note IS NOT NULL AND "
            "length(btrim(external_processing_note)) > 0)",
            name="external_note_required",
        ),
    )
    op.create_index("ix_documents_project_created", "documents", ["project_id", "created_at"])

    op.create_table(
        "document_blocks",
        sa.Column("document_id", sa.String(length=64), nullable=False),
        sa.Column("block_id", sa.String(length=128), nullable=False),
        sa.Column("project_id", sa.String(length=64), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("order_index", sa.Integer(), nullable=False),
        sa.Column("block_type", sa.String(length=32), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("bbox", JSONB, nullable=True),
        sa.Column("lines", JSONB, nullable=False),
        sa.Column("table", JSONB, nullable=True),
        sa.Column("warnings", JSONB, nullable=False),
        sa.PrimaryKeyConstraint("document_id", "block_id", name="pk_document_blocks"),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name="fk_document_blocks_document_id_documents",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_document_blocks_project_id_projects",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("page_number >= 1", name="page_number_positive"),
    )
    op.create_index(
        "ix_document_blocks_doc_page", "document_blocks", ["document_id", "page_number"]
    )
    op.create_index("ix_document_blocks_project", "document_blocks", ["project_id"])

    op.create_table(
        "analysis_jobs",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("project_id", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("current_step", sa.String(length=32), nullable=True),
        sa.Column("base_date", sa.Date(), nullable=True),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("step_completed_at", JSONB, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_analysis_jobs"),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_analysis_jobs_project_id_projects",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "status IN ('queued','parsing','extracting_requirements',"
            "'extracting_materials','retrieving_evidence','matching','checking_rules',"
            "'completed','failed')",
            name="status_valid",
        ),
        sa.CheckConstraint("attempt >= 0", name="attempt_non_negative"),
        sa.CheckConstraint(
            "(status NOT IN ('parsing','extracting_requirements','extracting_materials',"
            "'retrieving_evidence','matching','checking_rules') OR current_step = status) OR "
            "(status = 'queued' AND current_step IS NULL)",
            name="active_step_consistent",
        ),
        sa.CheckConstraint(
            "status NOT IN ('completed','failed') OR completed_at IS NOT NULL",
            name="terminal_completed_at",
        ),
        sa.CheckConstraint(
            "status <> 'completed' OR current_step IS NULL",
            name="completed_no_step",
        ),
        sa.CheckConstraint(
            "status <> 'failed' OR (error_code IS NOT NULL AND "
            "length(btrim(error_code)) > 0 AND error_message IS NOT NULL AND "
            "length(btrim(error_message)) > 0)",
            name="failed_error_required",
        ),
    )
    op.create_index(
        "ix_analysis_jobs_project_created",
        "analysis_jobs",
        ["project_id", "created_at"],
    )
    op.create_index("ix_analysis_jobs_status", "analysis_jobs", ["status"])
    op.create_index(
        "uq_analysis_jobs_active_project",
        "analysis_jobs",
        ["project_id"],
        unique=True,
        postgresql_where=sa.text(ACTIVE_STATUSES),
    )

    op.create_table(
        "provider_runs",
        sa.Column("id", sa.String(length=96), nullable=False),
        sa.Column("project_id", sa.String(length=64), nullable=False),
        sa.Column("analysis_job_id", sa.String(length=64), nullable=True),
        sa.Column("provider", sa.String(length=128), nullable=False),
        sa.Column("model", sa.String(length=255), nullable=False),
        sa.Column("prompt_version", sa.String(length=128), nullable=False),
        sa.Column("input_hash", sa.String(length=64), nullable=False),
        sa.Column("output_hash", sa.String(length=64), nullable=True),
        sa.Column("call_count", sa.Integer(), nullable=False),
        sa.Column("token_usage", JSONB, nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("success", sa.Boolean(), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_provider_runs"),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_provider_runs_project_id_projects",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["analysis_job_id"],
            ["analysis_jobs.id"],
            name="fk_provider_runs_analysis_job_id_analysis_jobs",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("call_count >= 0", name="call_count_non_negative"),
        sa.CheckConstraint("latency_ms IS NULL OR latency_ms >= 0", name="latency_non_negative"),
        sa.CheckConstraint(
            "success OR (error_code IS NOT NULL AND length(btrim(error_code)) > 0 "
            "AND error_message IS NOT NULL AND length(btrim(error_message)) > 0)",
            name="failed_run_error_required",
        ),
    )
    op.create_index("ix_provider_runs_project", "provider_runs", ["project_id"])
    op.create_index("ix_provider_runs_job", "provider_runs", ["analysis_job_id"])

    op.create_table(
        "requirements",
        sa.Column("id", sa.String(length=96), nullable=False),
        sa.Column("project_id", sa.String(length=64), nullable=False),
        sa.Column("analysis_job_id", sa.String(length=64), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("mandatory", sa.Boolean(), nullable=False),
        sa.Column("condition", JSONB, nullable=True),
        sa.Column("source", JSONB, nullable=False),
        sa.Column("extraction_warnings", JSONB, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_requirements"),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_requirements_project_id_projects",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["analysis_job_id"],
            ["analysis_jobs.id"],
            name="fk_requirements_analysis_job_id_analysis_jobs",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "category IN ('qualification','business','technical','scoring','submission')",
            name="category_valid",
        ),
    )
    op.create_index("ix_requirements_project", "requirements", ["project_id"])
    op.create_index("ix_requirements_job", "requirements", ["analysis_job_id"])

    op.create_table(
        "matches",
        sa.Column("id", sa.String(length=96), nullable=False),
        sa.Column("project_id", sa.String(length=64), nullable=False),
        sa.Column("analysis_job_id", sa.String(length=64), nullable=False),
        sa.Column("requirement_id", sa.String(length=96), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("reasoning", sa.Text(), nullable=False),
        sa.Column("evidence", JSONB, nullable=False),
        sa.Column("rule_results", JSONB, nullable=False),
        sa.Column("requires_human_review", sa.Boolean(), nullable=False),
        sa.Column("review_status", sa.String(length=32), nullable=False),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("provider", sa.String(length=128), nullable=False),
        sa.Column("model", sa.String(length=255), nullable=False),
        sa.Column("prompt_version", sa.String(length=128), nullable=False),
        sa.Column("provider_run_id", sa.String(length=96), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_matches"),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_matches_project_id_projects",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["analysis_job_id"],
            ["analysis_jobs.id"],
            name="fk_matches_analysis_job_id_analysis_jobs",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["requirement_id"],
            ["requirements.id"],
            name="fk_matches_requirement_id_requirements",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["provider_run_id"],
            ["provider_runs.id"],
            name="fk_matches_provider_run_id_provider_runs",
        ),
        sa.CheckConstraint(
            "status IN ('matched','missing','partially_matched','mismatch','expired',"
            "'pending_review')",
            name="status_valid",
        ),
        sa.CheckConstraint(
            "review_status IN ('unreviewed','confirmed','needs_followup')",
            name="review_status_valid",
        ),
    )
    op.create_index("ix_matches_project", "matches", ["project_id"])
    op.create_index("ix_matches_project_status", "matches", ["project_id", "status"])
    op.create_index("ix_matches_job", "matches", ["analysis_job_id"])
    op.create_index("ix_matches_requirement", "matches", ["requirement_id"])
    op.create_index("ix_matches_provider_run", "matches", ["provider_run_id"])

    op.create_table(
        "risks",
        sa.Column("id", sa.String(length=96), nullable=False),
        sa.Column("project_id", sa.String(length=64), nullable=False),
        sa.Column("analysis_job_id", sa.String(length=64), nullable=False),
        sa.Column("requirement_id", sa.String(length=96), nullable=False),
        sa.Column("match_id", sa.String(length=96), nullable=False),
        sa.Column("risk_type", sa.String(length=128), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("evidence", JSONB, nullable=False),
        sa.Column("suggestion", sa.Text(), nullable=False),
        sa.Column("requires_human_review", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_risks"),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_risks_project_id_projects",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["analysis_job_id"],
            ["analysis_jobs.id"],
            name="fk_risks_analysis_job_id_analysis_jobs",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["requirement_id"],
            ["requirements.id"],
            name="fk_risks_requirement_id_requirements",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["match_id"],
            ["matches.id"],
            name="fk_risks_match_id_matches",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "severity IN ('critical','high','medium','low','info')",
            name="severity_valid",
        ),
    )
    op.create_index("ix_risks_project", "risks", ["project_id"])
    op.create_index("ix_risks_project_severity", "risks", ["project_id", "severity"])
    op.create_index("ix_risks_job", "risks", ["analysis_job_id"])
    op.create_index("ix_risks_requirement", "risks", ["requirement_id"])
    op.create_index("ix_risks_match", "risks", ["match_id"])

    op.create_table(
        "tasks",
        sa.Column("id", sa.String(length=96), nullable=False),
        sa.Column("project_id", sa.String(length=64), nullable=False),
        sa.Column("analysis_job_id", sa.String(length=64), nullable=False),
        sa.Column("requirement_id", sa.String(length=96), nullable=True),
        sa.Column("risk_id", sa.String(length=96), nullable=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("priority", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_tasks"),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_tasks_project_id_projects",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["analysis_job_id"],
            ["analysis_jobs.id"],
            name="fk_tasks_analysis_job_id_analysis_jobs",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["requirement_id"],
            ["requirements.id"],
            name="fk_tasks_requirement_id_requirements",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["risk_id"],
            ["risks.id"],
            name="fk_tasks_risk_id_risks",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("priority IN ('high','medium','low')", name="priority_valid"),
        sa.CheckConstraint("status IN ('todo','in_progress','completed')", name="status_valid"),
        sa.CheckConstraint(
            "requirement_id IS NOT NULL OR risk_id IS NOT NULL",
            name="reference_required",
        ),
    )
    op.create_index("ix_tasks_project", "tasks", ["project_id"])
    op.create_index("ix_tasks_project_status", "tasks", ["project_id", "status"])
    op.create_index("ix_tasks_job", "tasks", ["analysis_job_id"])
    op.create_index("ix_tasks_requirement", "tasks", ["requirement_id"])
    op.create_index("ix_tasks_risk", "tasks", ["risk_id"])


def downgrade() -> None:
    op.drop_table("tasks")
    op.drop_table("risks")
    op.drop_table("matches")
    op.drop_table("requirements")
    op.drop_table("provider_runs")
    op.drop_table("analysis_jobs")
    op.drop_table("document_blocks")
    op.drop_table("documents")
    op.drop_table("projects")
