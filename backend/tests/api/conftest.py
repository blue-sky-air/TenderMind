"""PostgreSQL-backed fixtures for P1-03 API/worker integration tests.

Tests strictly use a real PostgreSQL database migrated with Alembic; there is
no SQLite fallback. Set TEST_DATABASE_URL to override the default local URL.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url

from app.core.config import Settings
from app.db.session import Database
from app.main import create_app
from tests.api.helpers import make_settings

DEFAULT_TEST_DATABASE_URL = (
    "postgresql+psycopg://tendermind:tendermind_dev_password@localhost:5432/tendermind_test"
)
BACKEND_ROOT = Path(__file__).resolve().parents[2]
TABLES_TRUNCATE_SQL = (
    "TRUNCATE TABLE tasks, risks, matches, requirements, provider_runs, "
    "document_blocks, documents, analysis_jobs, projects RESTART IDENTITY CASCADE"
)


def _ensure_database(url: str) -> None:
    parsed = make_url(url)
    database_name = parsed.database
    if not database_name:
        raise RuntimeError(f"TEST_DATABASE_URL has no database name: {url}")
    target_kwargs = {
        "host": parsed.host or "localhost",
        "port": parsed.port or 5432,
        "user": parsed.username,
        "password": parsed.password,
        "dbname": database_name,
    }
    try:
        existing_connection = psycopg.connect(**target_kwargs, connect_timeout=3)
        existing_connection.close()
        return
    except Exception:  # noqa: BLE001 - try creating the test database next
        pass
    try:
        connection = psycopg.connect(
            host=parsed.host or "localhost",
            port=parsed.port or 5432,
            user=parsed.username,
            password=parsed.password,
            dbname="postgres",
            connect_timeout=3,
            autocommit=True,
        )
    except Exception as exc:  # noqa: BLE001 - surface setup guidance
        raise RuntimeError(
            "PostgreSQL test database is unavailable. Start PostgreSQL "
            "(e.g. `docker compose up -d postgres`) and set TEST_DATABASE_URL. "
            f"Target: {parsed.host}:{parsed.port}/{database_name}"
        ) from exc
    with connection:
        exists = connection.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (database_name,)
        ).fetchone()
        if not exists:
            identifier = psycopg.sql.Identifier(database_name)
            connection.execute(psycopg.sql.SQL("CREATE DATABASE {}").format(identifier))


def _run_migrations(url: str) -> None:
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(config, "head")


@pytest.fixture(scope="session")
def test_database_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL", DEFAULT_TEST_DATABASE_URL)
    _ensure_database(url)
    _run_migrations(url)
    return url


@pytest.fixture(scope="session")
def engine(test_database_url: str) -> Iterator[Engine]:
    test_engine = create_engine(test_database_url, pool_pre_ping=True, future=True)
    try:
        yield test_engine
    finally:
        test_engine.dispose()


@pytest.fixture(autouse=True)
def _clean_tables(engine: Engine) -> None:
    with engine.begin() as connection:
        connection.execute(text(TABLES_TRUNCATE_SQL))


@pytest.fixture
def database(engine: Engine, test_database_url: str) -> Database:
    return Database(test_database_url, engine=engine)


@pytest.fixture
def upload_dir(tmp_path: Path) -> Path:
    return tmp_path / "uploads"


@pytest.fixture
def settings(test_database_url: str, upload_dir: Path) -> Settings:
    return make_settings(test_database_url, upload_dir)


@pytest.fixture
def app(settings: Settings, database: Database):
    return create_app(settings=settings, database=database)


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        yield test_client
