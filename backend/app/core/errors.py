"""Application-level errors with stable API codes and safe messages.

Services and worker code raise `AppError` subclasses instead of leaking
stack traces, provider payloads, or secrets through HTTP responses.
"""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    """An expected error that maps to a stable API error response."""

    def __init__(
        self,
        *,
        status_code: int,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details


class NotFoundError(AppError):
    def __init__(self, code: str, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(status_code=404, code=code, message=message, details=details)


class ConflictError(AppError):
    def __init__(self, code: str, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(status_code=409, code=code, message=message, details=details)


class UnprocessableError(AppError):
    def __init__(self, code: str, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(status_code=422, code=code, message=message, details=details)


class ServiceUnavailableError(AppError):
    def __init__(self, code: str, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(status_code=503, code=code, message=message, details=details)


def validation_error_details(exc: Exception) -> dict[str, Any]:
    """Return safe Pydantic error details without echoing submitted values."""

    errors: list[dict[str, Any]] = []
    raw_errors = getattr(exc, "errors", None)
    if callable(raw_errors):
        for error in raw_errors():
            errors.append(
                {
                    "loc": [str(part) for part in error.get("loc", ())],
                    "msg": str(error.get("msg", "invalid value")),
                    "type": str(error.get("type", "value_error")),
                }
            )
    return {"errors": errors}
