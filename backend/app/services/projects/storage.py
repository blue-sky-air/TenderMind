"""Local upload path helpers shared by upload API and worker."""

from __future__ import annotations

from pathlib import Path

from app.core.config import REPO_ROOT, Settings


def storage_display_path(path: Path) -> str:
    """Store repo-relative paths for default storage, absolute for tmp dirs."""

    resolved = path.resolve()
    try:
        return resolved.relative_to(REPO_ROOT.resolve()).as_posix()
    except ValueError:
        return str(resolved)


def resolve_document_path(settings: Settings, storage_path: str) -> Path:
    path = Path(storage_path)
    if path.is_absolute():
        return path
    return REPO_ROOT / path


def uploads_dir(settings: Settings) -> Path:
    return settings.resolved_upload_dir
