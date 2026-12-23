"""Add read-only production retrieval diagnostic snapshots.

Revision ID: 0003_retrieval_diagnostics
Revises: 0002_risk_status
Create Date: 2026-12-23
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_retrieval_diagnostics"
down_revision: str | Sequence[str] | None = "0002_risk_status"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONB = postgresql.JSONB(astext_type=sa.Text())


def upgrade() -> None:
    op.create_table(
        "retrieval_diagnostics",
        sa.Column("id", sa.String(length=96), nullable=False),
        sa.Column("project_id", sa.String(length=64), nullable=False),
        sa.Column("analysis_job_id", sa.String(length=64), nullable=False),
        sa.Column("job_attempt", sa.Integer(), nullable=False),
        sa.Column("requirement_id", sa.String(length=96), nullable=False),
        sa.Column("match_id", sa.String(length=96), nullable=True),
        sa.Column("requirement_category", sa.String(length=32), nullable=False),
        sa.Column("requirement_mandatory", sa.Boolean(), nullable=False),
        sa.Column("route", sa.String(length=24), nullable=False),
        sa.Column("diagnostic_schema_version", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("config_version", sa.String(length=64), nullable=False),
        sa.Column("retrieval_policy_hash", sa.String(length=64), nullable=False),
        sa.Column("retrieval_config_hash", sa.String(length=64), nullable=False),
        sa.Column("implementation_sha256", sa.String(length=64), nullable=True),
        sa.Column("release_version", sa.String(length=128), nullable=True),
        sa.Column("top_k", sa.Integer(), nullable=False),
        sa.Column("min_score", sa.Float(), nullable=False),
        sa.Column("facts_summary_enabled", sa.Boolean(), nullable=False),
        sa.Column("facts_version", sa.String(length=128), nullable=True),
        sa.Column("config_missing_fields", JSONB, nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("trace", JSONB, nullable=True),
        sa.Column("candidates", JSONB, nullable=False),
        sa.Column("citation", JSONB, nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_retrieval_diagnostics"),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_retrieval_diagnostics_project_id_projects",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["analysis_job_id"],
            ["analysis_jobs.id"],
            name="fk_retrieval_diagnostics_analysis_job_id_analysis_jobs",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "analysis_job_id",
            "requirement_id",
            name="uq_retrieval_diagnostics_job_requirement",
        ),
        sa.CheckConstraint(
            "requirement_category IN "
            "('qualification','business','technical','scoring','submission')",
            name="category_valid",
        ),
        sa.CheckConstraint(
            "route IN ('retrieved','submission_route')",
            name="route_valid",
        ),
        sa.CheckConstraint(
            "(route = 'retrieved' AND trace IS NOT NULL) OR "
            "(route = 'submission_route' AND trace IS NULL)",
            name="route_trace_consistent",
        ),
        sa.CheckConstraint("job_attempt >= 1", name="job_attempt_positive"),
        sa.CheckConstraint("top_k >= 0", name="top_k_non_negative"),
        sa.CheckConstraint("latency_ms >= 0", name="latency_non_negative"),
    )
    op.create_index(
        "ix_retrieval_diagnostics_project_created",
        "retrieval_diagnostics",
        ["project_id", "created_at"],
    )
    op.create_index(
        "ix_retrieval_diagnostics_job",
        "retrieval_diagnostics",
        ["analysis_job_id"],
    )
    op.create_index(
        "ix_retrieval_diagnostics_requirement",
        "retrieval_diagnostics",
        ["requirement_id"],
    )
    op.create_index(
        "ix_retrieval_diagnostics_config",
        "retrieval_diagnostics",
        ["retrieval_config_hash"],
    )


def downgrade() -> None:
    op.drop_index("ix_retrieval_diagnostics_config", table_name="retrieval_diagnostics")
    op.drop_index("ix_retrieval_diagnostics_requirement", table_name="retrieval_diagnostics")
    op.drop_index("ix_retrieval_diagnostics_job", table_name="retrieval_diagnostics")
    op.drop_index(
        "ix_retrieval_diagnostics_project_created", table_name="retrieval_diagnostics"
    )
    op.drop_table("retrieval_diagnostics")
