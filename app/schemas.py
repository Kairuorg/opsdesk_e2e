"""Pydantic v2 schemas shared by the API, the seed loader and (later) the MCP server."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, field_validator

INCIDENT_ID_PATTERN = r"^OPS-\d{3}$"


class Severity(StrEnum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class Status(StrEnum):
    OPEN = "open"
    INVESTIGATING = "investigating"
    RESOLVED = "resolved"


class LogLevel(StrEnum):
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"


def _as_utc(value: datetime) -> datetime:
    """Timestamps are stored as naive UTC in SQLite; expose them as aware UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class IncidentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    description: str
    severity: Severity
    status: Status
    system: str
    created_at: datetime
    acceptance_criteria: list[str]

    @field_validator("created_at")
    @classmethod
    def created_at_as_utc(cls, value: datetime) -> datetime:
        return _as_utc(value)


class IncidentLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    incident_id: str
    timestamp: datetime
    level: LogLevel
    message: str

    @field_validator("timestamp")
    @classmethod
    def timestamp_as_utc(cls, value: datetime) -> datetime:
        return _as_utc(value)


class HealthOut(BaseModel):
    status: str
    incidents: int
