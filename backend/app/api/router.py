"""API v1 router aggregation."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.routes import analysis, dashboard, documents, health, projects, results

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(dashboard.router)
api_router.include_router(projects.router)
api_router.include_router(documents.router)
api_router.include_router(analysis.router)
api_router.include_router(results.router)
