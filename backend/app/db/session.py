"""SQLAlchemy engine/session management for PostgreSQL.

Phase 1 explicitly uses PostgreSQL (JSONB, partial indexes). No SQLite
fallback is provided or hidden here.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker


class Database:
    """Owns a SQLAlchemy engine and session factory."""

    def __init__(self, url: str, *, engine: Engine | None = None) -> None:
        if not url.startswith("postgresql"):
            raise ValueError("Phase 1 requires a PostgreSQL DATABASE_URL")
        self.url = url
        self.engine = engine or create_engine(url, pool_pre_ping=True, future=True)
        self.session_factory = sessionmaker(
            bind=self.engine,
            autoflush=False,
            expire_on_commit=False,
            class_=Session,
        )

    @contextmanager
    def session(self) -> Iterator[Session]:
        session = self.session_factory()
        try:
            yield session
        finally:
            session.close()

    def dispose(self) -> None:
        self.engine.dispose()
