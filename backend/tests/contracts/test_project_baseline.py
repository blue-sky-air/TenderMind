"""Baseline checks for required and forbidden dependencies and Python version."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

REQUIRED_DEPENDENCIES = {
    "fastapi",
    "pydantic",
    "sqlalchemy",
    "alembic",
    "psycopg",
    "httpx",
    "python-multipart",
    "pdfplumber",
    "rank-bm25",
    "pytest",
    "pytest-asyncio",
    "jsonschema",
    "ruff",
}
FORBIDDEN_DEPENDENCIES = {
    "pymupdf",
    "fitz",
    "docling",
    "mineru",
    "langgraph",
    "ragflow",
    "celery",
    "redis",
}


def _dependency_name(requirement: str) -> str:
    match = re.match(r"^\s*([A-Za-z0-9_.-]+)", requirement)
    assert match, f"cannot parse dependency requirement: {requirement!r}"
    return match.group(1).lower().replace("_", "-")


def _normalize_package_name(name: str) -> str:
    return name.lower().replace("_", "-")


def test_pyproject_required_and_forbidden_dependencies(backend_root: Path) -> None:
    pyproject = tomllib.loads((backend_root / "pyproject.toml").read_text(encoding="utf-8"))
    project = pyproject["project"]
    assert "3.12" in project["requires-python"]
    dependencies = {_dependency_name(item) for item in project.get("dependencies", [])} | {
        _dependency_name(item)
        for group in project.get("optional-dependencies", {}).values()
        for item in group
    }
    missing = REQUIRED_DEPENDENCIES - dependencies
    assert not missing, f"missing required dependencies: {sorted(missing)}"
    forbidden = {
        dep
        for dep in dependencies
        if any(dep == banned or dep.startswith(f"{banned}-") for banned in FORBIDDEN_DEPENDENCIES)
    }
    assert not forbidden, f"forbidden dependencies present: {sorted(forbidden)}"


def test_uv_lock_exists_and_has_no_forbidden_packages(backend_root: Path) -> None:
    lock_path = backend_root / "uv.lock"
    assert lock_path.exists()
    lock = tomllib.loads(lock_path.read_text(encoding="utf-8"))
    package_names = {_normalize_package_name(pkg["name"]) for pkg in lock.get("package", [])}
    assert "tendermind-backend" in package_names
    forbidden = {
        name
        for name in package_names
        if any(name == banned or name.startswith(f"{banned}-") for banned in FORBIDDEN_DEPENDENCIES)
    }
    assert not forbidden, f"forbidden packages present in uv.lock: {sorted(forbidden)}"
