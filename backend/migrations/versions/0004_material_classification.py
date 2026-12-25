"""Add automatic material-type classification fields to documents.

Revision ID: 0004_material_classification
Revises: 0003_retrieval_diagnostics
Create Date: 2026-12-25
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_material_classification"
down_revision: str | Sequence[str] | None = "0003_retrieval_diagnostics"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONB = postgresql.JSONB(astext_type=sa.Text())


def upgrade() -> None:
    op.add_column(
        "documents", sa.Column("material_type_confidence", sa.Float(), nullable=True)
    )
    op.add_column(
        "documents", sa.Column("classification_status", sa.String(length=32), nullable=True)
    )
    op.add_column(
        "documents",
        sa.Column("classification_signals", JSONB, nullable=False, server_default="[]"),
    )
    op.create_check_constraint(
        "classification_status_valid",
        "documents",
        "classification_status IS NULL OR classification_status IN "
        "('auto_detected','auto_uncertain','auto_unknown')",
    )
    op.create_check_constraint(
        "material_type_confidence_range",
        "documents",
        "material_type_confidence IS NULL OR "
        "(material_type_confidence >= 0 AND material_type_confidence <= 1)",
    )


def downgrade() -> None:
    op.drop_constraint("material_type_confidence_range", "documents", type_="check")
    op.drop_constraint("classification_status_valid", "documents", type_="check")
    op.drop_column("documents", "classification_signals")
    op.drop_column("documents", "classification_status")
    op.drop_column("documents", "material_type_confidence")
