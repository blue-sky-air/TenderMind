"""FastAPI dependency providers stored on the application state."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.session import Database
from app.worker.providers import AnalyzerResolver, ParserResolver


def get_db_session(request: Request) -> Iterator[Session]:
    database: Database = request.app.state.database
    with database.session() as session:
        yield session


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_parser_resolver(request: Request) -> ParserResolver:
    return request.app.state.parser_resolver


def get_analyzer_resolver(request: Request) -> AnalyzerResolver:
    return request.app.state.analyzer_resolver


DbSession = Annotated[Session, Depends(get_db_session)]
AppSettings = Annotated[Settings, Depends(get_app_settings)]
ParserResolverDep = Annotated[ParserResolver, Depends(get_parser_resolver)]
AnalyzerResolverDep = Annotated[AnalyzerResolver, Depends(get_analyzer_resolver)]
