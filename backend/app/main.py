"""FastAPI application factory."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.errors import install_error_handlers
from app.api.router import api_router
from app.core.config import Settings, get_settings
from app.db.session import Database
from app.worker.providers import (
    AnalyzerResolver,
    ParserResolver,
    resolve_analysis_provider,
    resolve_document_parser,
)


def create_app(
    settings: Settings | None = None,
    *,
    database: Database | None = None,
    parser_resolver: ParserResolver | None = None,
    analyzer_resolver: AnalyzerResolver | None = None,
) -> FastAPI:
    app_settings = settings or get_settings()
    app_database = database or Database(app_settings.database_url)

    app = FastAPI(
        title="TenderMind Phase 1 API",
        version="0.1.0",
        description="Phase 1 tender analysis vertical slice (contracts frozen by P1-00).",
    )
    app.state.settings = app_settings
    app.state.database = app_database
    app.state.parser_resolver = parser_resolver or resolve_document_parser
    app.state.analyzer_resolver = analyzer_resolver or resolve_analysis_provider

    app.add_middleware(
        CORSMiddleware,
        allow_origins=app_settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    install_error_handlers(app)
    app.include_router(api_router, prefix="/api/v1")
    return app


app = create_app()
