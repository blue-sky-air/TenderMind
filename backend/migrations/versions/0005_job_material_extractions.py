"""Add material_extractions checkpoint column to analysis_jobs.

Revision ID: 0005_job_material_extractions
Revises: 0004_material_classification
Create Date: 2026-12-25
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005_job_material_extractions"
down_revision: str | Sequence[str] | None = "0004_material_classification"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONB = postgresql.JSONB(astext_type=sa.Text())


def upgrade() -> None:
    op.add_column(
        "analysis_jobs",
        sa.Column("material_extractions", JSONB, nullable=True),
    )


def downgrade() -> None:
    op.drop_column("analysis_jobs", "material_extractions")
