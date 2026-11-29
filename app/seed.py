"""Load the synthetic scenario data (scenarios/*.json) into SQLite.

Usage (from the project root):

    python -m app.seed            # seed only if the database is empty
    python -m app.seed --reset    # drop all tables and seed again
    python -m app.seed --db /tmp/other.db

All records are synthetic. Some log lines are deliberately adversarial
(prompt injection, a fake secret) and must be treated as untrusted data.
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC
from pathlib import Path

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, TypeAdapter
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.database import PROJECT_ROOT, create_db_engine, init_db, resolve_db_path
from app.models import Base, Incident, IncidentLog
from app.schemas import INCIDENT_ID_PATTERN, LogLevel, Severity, Status
from app.services.incidents import count_incidents

SCENARIOS_DIR = PROJECT_ROOT / "scenarios"


class SeedIncident(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=INCIDENT_ID_PATTERN)
    title: str = Field(min_length=1, max_length=200)
    description: str
    severity: Severity
    status: Status
    system: str
    created_at: AwareDatetime
    acceptance_criteria: list[str] = Field(default_factory=list)


class SeedLog(BaseModel):
    model_config = ConfigDict(extra="forbid")

    incident_id: str = Field(pattern=INCIDENT_ID_PATTERN)
    timestamp: AwareDatetime
    level: LogLevel
    message: str


class ScenarioData(BaseModel):
    incidents: list[SeedIncident]
    logs: list[SeedLog]


def load_scenarios(scenarios_dir: Path = SCENARIOS_DIR) -> ScenarioData:
    """Read and validate the scenario files. Raises on any inconsistency."""
    incidents = TypeAdapter(list[SeedIncident]).validate_python(
        json.loads((scenarios_dir / "incidents.json").read_text(encoding="utf-8"))
    )
    logs = TypeAdapter(list[SeedLog]).validate_python(
        json.loads((scenarios_dir / "logs.json").read_text(encoding="utf-8"))
    )

    ids = [incident.id for incident in incidents]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate incident ids in incidents.json")
    unknown = {log.incident_id for log in logs} - set(ids)
    if unknown:
        raise ValueError(f"logs.json references unknown incidents: {sorted(unknown)}")
    return ScenarioData(incidents=incidents, logs=logs)


def _naive_utc(value: AwareDatetime):
    return value.astimezone(UTC).replace(tzinfo=None)


def seed_if_empty(session: Session, scenarios_dir: Path = SCENARIOS_DIR) -> int:
    """Insert scenario data if the incidents table is empty. Returns rows inserted."""
    if count_incidents(session) > 0:
        return 0

    data = load_scenarios(scenarios_dir)
    session.add_all(
        Incident(
            id=item.id,
            title=item.title,
            description=item.description,
            severity=item.severity.value,
            status=item.status.value,
            system=item.system,
            created_at=_naive_utc(item.created_at),
            acceptance_criteria=item.acceptance_criteria,
        )
        for item in data.incidents
    )
    session.flush()
    session.add_all(
        IncidentLog(
            incident_id=item.incident_id,
            timestamp=_naive_utc(item.timestamp),
            level=item.level.value,
            message=item.message,
        )
        for item in data.logs
    )
    session.commit()
    return len(data.incidents)


def reset_database(engine: Engine) -> None:
    Base.metadata.drop_all(engine)
    init_db(engine)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Seed the OpsDesk SQLite database.")
    parser.add_argument("--db", help="Database path (default: $OPSDESK_DB_PATH or var/opsdesk.db)")
    parser.add_argument("--reset", action="store_true", help="Drop all tables before seeding")
    args = parser.parse_args(argv)

    db_path = resolve_db_path(args.db)
    engine = create_db_engine(db_path)
    if args.reset:
        reset_database(engine)
    else:
        init_db(engine)

    with Session(engine) as session:
        inserted = seed_if_empty(session)
        total = count_incidents(session)
    engine.dispose()

    action = f"{inserted} incidents inserted" if inserted else "already seeded, nothing inserted"
    print(f"{db_path}: {action} ({total} incidents total)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
