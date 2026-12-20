from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

TASK_DIR = Path(__file__).resolve().parent.parent
FIXTURES_DIR = TASK_DIR / "fixtures"
SRC_DIR = TASK_DIR / "src"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))


@pytest.fixture(scope="session")
def clean_pdf() -> Path:
    return FIXTURES_DIR / "synthetic_tender_clean.pdf"


@pytest.fixture(scope="session")
def anomaly_pdf() -> Path:
    return FIXTURES_DIR / "synthetic_scanned_and_empty.pdf"


def run_cli(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(SRC_DIR)
    return subprocess.run(
        [sys.executable, "-m", "document_parsing", *args],
        cwd=str(cwd or TASK_DIR),
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
