"""Add per-project pipeline config, per-target consent, and job snapshots.

Revision ID: 0007_pipeline_profiles
Revises: 0006_pause_job
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0007_pipeline_profiles"
down_revision: str | Sequence[str] | None = "0006_pause_job"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("projects", sa.Column("pipeline_config", JSONB(), nullable=True))

    for column in (
        "external_mineru_allowed",
        "external_llm_allowed",
        "external_embedding_allowed",
        "external_reranker_allowed",
    ):
        op.add_column(
            "documents",
            sa.Column(column, sa.Boolean(), nullable=False, server_default=sa.false()),
        )
    # Conservative consent migration: historical consent covered only the
    # parser and LLM targets that existed at the time. Never broaden it to
    # embedding/reranker without a fresh explicit authorization.
    op.execute(
        "UPDATE documents SET external_mineru_allowed = external_processing_allowed, "
        "external_llm_allowed = external_processing_allowed"
    )

    op.add_column("analysis_jobs", sa.Column("pipeline_snapshot", JSONB(), nullable=True))
    op.add_column("analysis_jobs", sa.Column("pipeline_config_hash", sa.String(64), nullable=True))


def downgrade() -> None:
    op.drop_column("analysis_jobs", "pipeline_config_hash")
    op.drop_column("analysis_jobs", "pipeline_snapshot")
    for column in (
        "external_reranker_allowed",
        "external_embedding_allowed",
        "external_llm_allowed",
        "external_mineru_allowed",
    ):
        op.drop_column("documents", column)
    op.drop_column("projects", "pipeline_config")
