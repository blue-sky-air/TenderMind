from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

TRACK_DIR = Path(__file__).resolve().parent.parent
if str(TRACK_DIR) not in sys.path:
    sys.path.insert(0, str(TRACK_DIR))

FIXTURES_DIR = TRACK_DIR / "fixtures"


@pytest.fixture(scope="session")
def fixtures_dir() -> Path:
    return FIXTURES_DIR


@pytest.fixture(scope="session")
def tender(fixtures_dir: Path) -> dict:
    return json.loads((fixtures_dir / "parsed_tender.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def materials(fixtures_dir: Path) -> dict:
    return json.loads((fixtures_dir / "company_materials.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def golden(fixtures_dir: Path) -> dict:
    return json.loads((fixtures_dir / "golden_cases.json").read_text(encoding="utf-8"))
