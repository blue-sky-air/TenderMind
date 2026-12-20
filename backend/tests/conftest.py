"""Shared pytest fixtures (P1-00; other tasks must not modify this file)."""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


@pytest.fixture(scope="session")
def backend_root(repo_root: Path) -> Path:
    return repo_root / "backend"


@pytest.fixture(scope="session")
def contracts_root(repo_root: Path) -> Path:
    return repo_root / "contracts"
