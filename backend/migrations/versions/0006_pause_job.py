"""Add pause_requested flag and paused status to analysis_jobs.

Revision ID: 0006_pause_job
Revises: 0005_job_material_extractions
Create Date: 2026-12-25
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_pause_job"
down_revision: str | Sequence[str] | None = "0005_job_material_extractions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "analysis_jobs",
        sa.Column("pause_requested", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.drop_constraint("status_valid", "analysis_jobs", type_="check")
    op.drop_constraint(
        "active_step_consistent", "analysis_jobs", type_="check"
    )
    op.create_check_constraint(
        "status_valid",
        "analysis_jobs",
        "status IN ('queued','parsing','extracting_requirements',"
        "'extracting_materials','retrieving_evidence','matching','checking_rules',"
        "'paused','completed','failed')",
    )
    op.create_check_constraint(
        "active_step_consistent",
        "analysis_jobs",
        "(status NOT IN ('parsing','extracting_requirements','extracting_materials',"
        "'retrieving_evidence','matching','checking_rules') OR current_step = status) OR "
        "(status = 'queued' AND current_step IS NULL) OR "
        "(status = 'paused' AND current_step IN ('parsing','extracting_requirements',"
        "'extracting_materials','retrieving_evidence','matching','checking_rules'))",
    )


def downgrade() -> None:
    op.drop_constraint("active_step_consistent", "analysis_jobs", type_="check")
    op.drop_constraint("status_valid", "analysis_jobs", type_="check")
    op.create_check_constraint(
        "status_valid",
        "analysis_jobs",
        "status IN ('queued','parsing','extracting_requirements',"
        "'extracting_materials','retrieving_evidence','matching','checking_rules',"
        "'completed','failed')",
    )
    op.create_check_constraint(
        "active_step_consistent",
        "analysis_jobs",
        "(status NOT IN ('parsing','extracting_requirements','extracting_materials',"
        "'retrieving_evidence','matching','checking_rules') OR current_step = status) OR "
        "(status = 'queued' AND current_step IS NULL)",
    )
    op.drop_column("analysis_jobs", "pause_requested")
