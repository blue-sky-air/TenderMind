"""Backend health endpoint (does not expose configuration secrets)."""

from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.deps import AppSettings, DbSession
from app.core.errors import ServiceUnavailableError
from app.schemas.api import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health(session: DbSession, settings: AppSettings) -> HealthResponse:
    try:
        session.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise ServiceUnavailableError("database_unavailable", "数据库连接不可用") from exc
    return HealthResponse(status="ok", demo_mode=settings.demo_mode)
