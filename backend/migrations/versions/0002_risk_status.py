"""Add risk handling status fields.

Revision ID: 0002_risk_status
Revises: 0001_initial_schema
Create Date: 2026-12-21
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_risk_status"
down_revision: str | Sequence[str] | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "risks",
        sa.Column("status", sa.String(length=16), nullable=False, server_default="open"),
    )
    op.add_column("risks", sa.Column("status_note", sa.Text(), nullable=True))
    op.add_column("risks", sa.Column("status_updated_at", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(
        "status_valid",
        "risks",
        "status IN ('open','acknowledged','dismissed')",
    )


def downgrade() -> None:
    op.drop_constraint("status_valid", "risks", type_="check")
    op.drop_column("risks", "status_updated_at")
    op.drop_column("risks", "status_note")
    op.drop_column("risks", "status")
