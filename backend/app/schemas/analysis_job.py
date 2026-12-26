"""Analysis job state machine contract."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.enums import AnalysisJobStatus, AnalysisStep

ACTIVE_ANALYSIS_STATUSES: frozenset[AnalysisJobStatus] = frozenset(
    {
        AnalysisJobStatus.parsing,
        AnalysisJobStatus.extracting_requirements,
        AnalysisJobStatus.extracting_materials,
        AnalysisJobStatus.retrieving_evidence,
        AnalysisJobStatus.matching,
        AnalysisJobStatus.checking_rules,
    }
)

TERMINAL_ANALYSIS_STATUSES: frozenset[AnalysisJobStatus] = frozenset(
    {AnalysisJobStatus.completed, AnalysisJobStatus.failed}
)

# Normal forward steps plus `failed` from any non-terminal state. Active
# statuses may also return to `queued` only for stale-heartbeat recovery
# (increment attempt, clear current_step/completed_at).
_PAUSED = AnalysisJobStatus.paused
ALLOWED_ANALYSIS_TRANSITIONS: dict[AnalysisJobStatus, frozenset[AnalysisJobStatus]] = {
    AnalysisJobStatus.queued: frozenset(
        {AnalysisJobStatus.parsing, AnalysisJobStatus.failed, _PAUSED}
    ),
    AnalysisJobStatus.parsing: frozenset(
        {
            AnalysisJobStatus.extracting_requirements,
            AnalysisJobStatus.failed,
            AnalysisJobStatus.queued,
            _PAUSED,
        }
    ),
    AnalysisJobStatus.extracting_requirements: frozenset(
        {
            AnalysisJobStatus.extracting_materials,
            AnalysisJobStatus.failed,
            AnalysisJobStatus.queued,
            _PAUSED,
        }
    ),
    AnalysisJobStatus.extracting_materials: frozenset(
        {
            AnalysisJobStatus.retrieving_evidence,
            AnalysisJobStatus.failed,
            AnalysisJobStatus.queued,
            _PAUSED,
        }
    ),
    AnalysisJobStatus.retrieving_evidence: frozenset(
        {
            AnalysisJobStatus.matching,
            AnalysisJobStatus.failed,
            AnalysisJobStatus.queued,
            _PAUSED,
        }
    ),
    AnalysisJobStatus.matching: frozenset(
        {
            AnalysisJobStatus.checking_rules,
            AnalysisJobStatus.failed,
            AnalysisJobStatus.queued,
            _PAUSED,
        }
    ),
    AnalysisJobStatus.checking_rules: frozenset(
        {
            AnalysisJobStatus.completed,
            AnalysisJobStatus.failed,
            AnalysisJobStatus.queued,
            _PAUSED,
        }
    ),
    _PAUSED: frozenset({AnalysisJobStatus.queued, AnalysisJobStatus.failed}),
    AnalysisJobStatus.completed: frozenset(),
    AnalysisJobStatus.failed: frozenset(),
}


class AnalysisTransitionError(ValueError):
    """Raised when an AnalysisJob attempts an invalid state transition."""


def validate_analysis_transition(
    current: AnalysisJobStatus,
    target: AnalysisJobStatus,
) -> None:
    if target not in ALLOWED_ANALYSIS_TRANSITIONS[current]:
        raise AnalysisTransitionError(
            f"invalid analysis status transition: {current.value} -> {target.value}"
        )


class AnalysisJob(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    project_id: str = Field(min_length=1)
    status: AnalysisJobStatus
    current_step: AnalysisStep | None = None
    base_date: date | None = None
    attempt: int = Field(default=0, ge=0)
    pause_requested: bool = False
    error_code: str | None = None
    error_message: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    heartbeat_at: datetime | None = None
    completed_at: datetime | None = None
    step_completed_at: dict[AnalysisStep, datetime] = Field(default_factory=dict)
    pipeline_snapshot: dict | None = None
    pipeline_config_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def _check_job_contract(self) -> AnalysisJob:
        if self.status in ACTIVE_ANALYSIS_STATUSES:
            if self.current_step is None or self.current_step.value != self.status.value:
                raise ValueError("current_step must equal active status")
        if self.status == AnalysisJobStatus.queued and self.current_step is not None:
            raise ValueError("queued job must have current_step=null")
        if self.status == AnalysisJobStatus.paused and self.current_step is None:
            raise ValueError("paused job must retain its resume current_step")
        if self.status == AnalysisJobStatus.failed:
            if not (self.error_code and self.error_code.strip()):
                raise ValueError("failed job requires error_code")
            if not (self.error_message and self.error_message.strip()):
                raise ValueError("failed job requires error_message")
        if self.status in TERMINAL_ANALYSIS_STATUSES and self.completed_at is None:
            raise ValueError("terminal job requires completed_at")
        if self.status not in TERMINAL_ANALYSIS_STATUSES and self.completed_at is not None:
            raise ValueError("completed_at is only allowed for terminal statuses")
        return self
