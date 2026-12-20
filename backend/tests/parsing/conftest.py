"""Shared fixtures/helpers for P1-01 parsing tests (local to tests/parsing)."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.parsing.support import load_json


@pytest.fixture(scope="session")
def parsing_fixtures_dir() -> Path:
    return Path(__file__).resolve().parent / "fixtures"


@pytest.fixture(scope="session")
def clean_pdf(parsing_fixtures_dir: Path) -> Path:
    return parsing_fixtures_dir / "synthetic_tender_clean.pdf"


@pytest.fixture(scope="session")
def anomaly_pdf(parsing_fixtures_dir: Path) -> Path:
    return parsing_fixtures_dir / "synthetic_scanned_and_empty.pdf"


@pytest.fixture(scope="session")
def mineru_fixtures_dir(parsing_fixtures_dir: Path) -> Path:
    return parsing_fixtures_dir / "mineru"


@pytest.fixture(scope="session")
def mineru_fixture_payloads(mineru_fixtures_dir: Path) -> dict[str, dict]:
    names = [
        "batch_submit_response",
        "batch_submit_error",
        "batch_status_pending",
        "batch_status_done",
        "middle_json",
        "middle_missing_page",
    ]
    return {name: load_json(mineru_fixtures_dir / f"{name}.json") for name in names}
