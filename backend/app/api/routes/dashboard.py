"""Cross-project dashboard summary endpoint."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import DbSession
from app.schemas.api import DashboardSummary
from app.services.projects import projects as project_service

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard/summary", response_model=DashboardSummary)
def get_dashboard_summary(session: DbSession) -> DashboardSummary:
    return project_service.get_dashboard_summary(session)
