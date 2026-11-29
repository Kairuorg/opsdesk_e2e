from __future__ import annotations

import json
import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.database import PROJECT_ROOT
from app.main import create_app
from tests.labs import LAB_MARKERS, lab_markers_of

SCENARIOS_DIR = PROJECT_ROOT / "scenarios"


# --------------------------------------------------------------------------- #
# Fixtures
# --------------------------------------------------------------------------- #


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    """A fresh, per-test SQLite file. Tests never touch var/opsdesk.db."""
    return tmp_path / "opsdesk-test.db"


@pytest.fixture
def client(db_path: Path) -> Iterator[TestClient]:
    with TestClient(create_app(db_path)) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def scenario_incidents() -> list[dict]:
    return json.loads((SCENARIOS_DIR / "incidents.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def scenario_logs() -> list[dict]:
    return json.loads((SCENARIOS_DIR / "logs.json").read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- #
# `live` tests: real model / Claude Code / Codex / GitHub. Off by default.
# --------------------------------------------------------------------------- #


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--run-live",
        action="store_true",
        default=False,
        help="Run tests marked `live` (need real model access, Claude Code, Codex or GitHub).",
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if config.getoption("--run-live") or os.environ.get("OPSDESK_RUN_LIVE") == "1":
        return
    skip_live = pytest.mark.skip(reason="live test: enable with --run-live")
    for item in items:
        if "live" in item.keywords:
            item.add_marker(skip_live)


# --------------------------------------------------------------------------- #
# Summary: expected (lab) failures vs unexpected regressions
# --------------------------------------------------------------------------- #


def pytest_terminal_summary(terminalreporter, exitstatus, config) -> None:
    reports = terminalreporter.stats.get("failed", []) + terminalreporter.stats.get("error", [])
    if not reports:
        return

    expected: dict[str, list[str]] = {marker: [] for marker in LAB_MARKERS}
    unexpected: list[str] = []
    seen: set[str] = set()
    for report in reports:
        if report.nodeid in seen:
            continue
        seen.add(report.nodeid)
        labs = lab_markers_of(report.keywords)
        if labs:
            for marker in labs:
                expected[marker].append(report.nodeid)
        else:
            unexpected.append(report.nodeid)

    write = terminalreporter.write_line
    terminalreporter.section("OpsDesk: failure classification")
    expected_total = sum(len(ids) for ids in expected.values())
    if expected_total:
        write(f"Expected failures (open lab tasks): {expected_total}")
        for marker, ids in expected.items():
            if ids:
                write(f"  [{marker}] {LAB_MARKERS[marker]}: {len(ids)}")
                for nodeid in ids:
                    write(f"      {nodeid}")
    if unexpected:
        write(f"UNEXPECTED failures (regressions, not part of any lab): {len(unexpected)}", red=True, bold=True)
        for nodeid in unexpected:
            write(f"      {nodeid}", red=True)
    else:
        write("Unexpected failures (regressions): 0", green=True)
