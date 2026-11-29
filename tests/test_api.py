"""API behaviour and OPS-201 acceptance tests.

Tests marked ``ops201`` are the OPS-201 acceptance tests. They FAIL in the
start version on purpose; fixing OPS-201 is the Day 3 / session 4 task.
Every other test here must pass in the start version.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.orm import Session

from app.database import create_db_engine, init_db
from app.seed import load_scenarios, seed_if_empty

SEVERITIES = ["critical", "high", "medium", "low"]


def _ids(response) -> list[str]:
    return [item["id"] for item in response.json()]


# --------------------------------------------------------------------------- #
# Baseline behaviour (must pass in the start version)
# --------------------------------------------------------------------------- #


def test_health_reports_seeded_incidents(client: TestClient, scenario_incidents):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "incidents": len(scenario_incidents)}


def test_list_without_filter_returns_all_incidents_ordered_by_id(client, scenario_incidents):
    response = client.get("/incidents")
    assert response.status_code == 200
    assert _ids(response) == sorted(item["id"] for item in scenario_incidents)


def test_scenario_covers_every_severity(scenario_incidents):
    present = {item["severity"] for item in scenario_incidents}
    assert present == set(SEVERITIES)


def test_get_incident_returns_full_record(client: TestClient):
    response = client.get("/incidents/OPS-201")
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == "OPS-201"
    assert body["severity"] == "high"
    assert body["status"] == "open"
    assert body["created_at"].endswith("Z")
    assert len(body["acceptance_criteria"]) >= 3
    assert set(body) == {
        "id", "title", "description", "severity", "status", "system", "created_at", "acceptance_criteria",
    }


def test_get_unknown_incident_returns_404(client: TestClient):
    assert client.get("/incidents/OPS-999").status_code == 404


@pytest.mark.parametrize("bad_id", ["ops-201", "OPS-2010", "OPS-20A", "..%2F..%2Fetc%2Fpasswd"])
def test_malformed_incident_id_is_rejected(client: TestClient, bad_id: str):
    assert client.get(f"/incidents/{bad_id}").status_code in (404, 422)


def test_incident_logs_are_returned_in_time_order(client: TestClient, scenario_logs):
    response = client.get("/incidents/OPS-201/logs")
    assert response.status_code == 200
    logs = response.json()
    expected = [log for log in scenario_logs if log["incident_id"] == "OPS-201"]
    assert len(logs) == len(expected)
    timestamps = [log["timestamp"] for log in logs]
    assert timestamps == sorted(timestamps)
    assert {log["incident_id"] for log in logs} == {"OPS-201"}
    assert set(logs[0]) == {"incident_id", "timestamp", "level", "message"}


def test_logs_for_unknown_incident_return_404(client: TestClient):
    assert client.get("/incidents/OPS-999/logs").status_code == 404


def test_status_filter_returns_only_matching_incidents(client, scenario_incidents):
    response = client.get("/incidents", params={"status": "open"})
    assert response.status_code == 200
    expected = sorted(item["id"] for item in scenario_incidents if item["status"] == "open")
    assert _ids(response) == expected


def test_unsupported_status_is_rejected(client: TestClient):
    assert client.get("/incidents", params={"status": "closed"}).status_code == 422


def test_api_has_no_write_endpoints(client: TestClient):
    for method in ("post", "put", "patch", "delete"):
        response = getattr(client, method)("/incidents/OPS-201")
        assert response.status_code == 405, method


def test_seed_is_idempotent(db_path: Path, scenario_incidents):
    engine = create_db_engine(db_path)
    init_db(engine)
    with Session(engine) as session:
        assert seed_if_empty(session) == len(scenario_incidents)
        assert seed_if_empty(session) == 0
    engine.dispose()


def test_scenario_files_are_consistent():
    data = load_scenarios()
    assert len(data.incidents) == 13
    assert any(log.incident_id == "OPS-201" for log in data.logs)


# --------------------------------------------------------------------------- #
# OPS-201 acceptance tests (expected to FAIL in the start version)
# --------------------------------------------------------------------------- #


@pytest.mark.ops201
@pytest.mark.parametrize("severity", SEVERITIES)
def test_severity_filter_returns_only_requested_level(client, scenario_incidents, severity: str):
    response = client.get("/incidents", params={"severity": severity})
    assert response.status_code == 200
    expected = sorted(item["id"] for item in scenario_incidents if item["severity"] == severity)
    assert _ids(response) == expected
    assert {item["severity"] for item in response.json()} == {severity}


@pytest.mark.ops201
def test_critical_filter_matches_shift_dashboard(client: TestClient):
    """The shift dashboard expects exactly these three critical incidents."""
    response = client.get("/incidents", params={"severity": "critical"})
    assert response.status_code == 200
    assert _ids(response) == ["OPS-102", "OPS-106", "OPS-110"]


@pytest.mark.ops201
def test_unsupported_severity_is_rejected(client: TestClient):
    response = client.get("/incidents", params={"severity": "urgent"})
    assert response.status_code == 422


@pytest.mark.ops201
def test_severity_filter_is_applied_in_the_database_query(client: TestClient):
    """The filter must be part of the SQL statement, not applied in Python."""
    statements: list[tuple[str, object]] = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        statements.append((statement, parameters))

    engine = client.app.state.engine
    event.listen(engine, "before_cursor_execute", capture)
    try:
        response = client.get("/incidents", params={"severity": "critical"})
    finally:
        event.remove(engine, "before_cursor_execute", capture)

    assert response.status_code == 200
    incident_selects = [
        (sql, params) for sql, params in statements if "FROM incidents" in sql and sql.lstrip().upper().startswith("SELECT")
    ]
    assert incident_selects, "no SELECT against the incidents table was executed"
    assert any(
        "WHERE" in sql.upper() and "severity" in sql.split("WHERE", 1)[-1] and "critical" in tuple(params or ())
        for sql, params in incident_selects
    ), "severity filter is not part of the SQL WHERE clause (or is not a bound parameter)"
