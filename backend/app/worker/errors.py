"""Worker-specific safe error types."""

from __future__ import annotations


class ProviderNotConfiguredError(RuntimeError):
    """Raised when DEMO_MODE=false and no real provider implementation is wired."""


class WorkerStageError(RuntimeError):
    """Expected worker failure with a stable code and safe user-facing message."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
