"""Task contract."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.enums import TaskPriority, TaskStatus


class Task(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    project_id: str = Field(min_length=1)
    requirement_id: str | None = None
    risk_id: str | None = None
    title: str = Field(min_length=1)
    description: str = Field(min_length=1)
    priority: TaskPriority
    status: TaskStatus = TaskStatus.todo

    @field_validator("title", "description")
    @classmethod
    def _check_non_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("value must not be blank")
        return value

    @model_validator(mode="after")
    def _check_reference(self) -> Task:
        if self.requirement_id is None and self.risk_id is None:
            raise ValueError("task must reference requirement_id or risk_id")
        return self
