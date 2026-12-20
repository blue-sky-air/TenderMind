"""Configuration for the remote MinerU provider."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from app.services.parsing.errors import MinerUNotConfiguredError

if TYPE_CHECKING:
    from app.core.config import Settings


@dataclass(frozen=True)
class MinerUConfig:
    """Runtime configuration passed to the MinerU HTTP client.

    The API key is excluded from ``repr`` so accidental logging cannot expose
    credentials.
    """

    api_url: str
    api_key: str = field(repr=False)
    timeout_seconds: float = 120.0
    max_retries: int = 2
    poll_interval_seconds: float = 5.0
    poll_max_attempts: int = 60
    retry_backoff_seconds: float = 1.0
    language: str = "ch"
    enable_formula: bool = True
    enable_table: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.api_url, str) or not self.api_url.strip():
            raise ValueError("MinerU api_url must not be blank")
        if not isinstance(self.api_key, str) or not self.api_key.strip():
            raise ValueError("MinerU api_key must not be blank")
        if self.timeout_seconds <= 0:
            raise ValueError("MinerU timeout_seconds must be positive")
        if self.max_retries < 0:
            raise ValueError("MinerU max_retries must be non-negative")
        if self.poll_interval_seconds < 0:
            raise ValueError("MinerU poll_interval_seconds must be non-negative")
        if self.poll_max_attempts < 1:
            raise ValueError("MinerU poll_max_attempts must be at least 1")
        if self.retry_backoff_seconds < 0:
            raise ValueError("MinerU retry_backoff_seconds must be non-negative")
        object.__setattr__(self, "api_url", self.api_url.strip().rstrip("/"))
        object.__setattr__(self, "api_key", self.api_key.strip())
        object.__setattr__(self, "language", self.language.strip() or "ch")

    @property
    def configured(self) -> bool:
        return bool(self.api_url and self.api_key)

    @classmethod
    def from_settings(cls, settings: Settings) -> MinerUConfig:
        if not settings.mineru_configured:
            raise MinerUNotConfiguredError(
                "MinerU provider is not configured: set MINERU_API_URL and MINERU_API_KEY",
                code="mineru_not_configured",
            )
        assert settings.mineru_api_key is not None
        return cls(
            api_url=str(settings.mineru_api_url),
            api_key=settings.mineru_api_key.get_secret_value(),
            timeout_seconds=float(settings.mineru_timeout_seconds),
            max_retries=int(settings.mineru_max_retries),
            poll_interval_seconds=float(settings.mineru_poll_interval_seconds),
            poll_max_attempts=int(settings.mineru_poll_max_attempts),
        )
