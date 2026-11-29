"""OpsDesk MCP server: integration tests over the real MCP protocol.

Every test talks to the server through an MCP client session (JSON-RPC
messages: initialize, tools/list, tools/call ...), either in memory or over a
real stdio subprocess. No test calls the tool functions directly.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest
from mcp import Client, StdioServerParameters
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.database import PROJECT_ROOT, create_db_engine, init_db
from app.seed import seed_if_empty
from mcp_server.server import ALLOWED_TOOLS, create_server
from mcp_server.tools import OpsDeskReader
from security.secrets import redact, scan_text

pytestmark = pytest.mark.anyio

EXPECTED_INCIDENT_FIELDS = {
    "incident_id", "title", "description", "severity", "status", "acceptance_criteria", "redactions",
    "content_trust", "notice",
}
EXPECTED_LOG_FIELDS = {"timestamp", "level", "message", "incident_id"}
BAD_IDS = [
    "OPS-999",            # well-formed, does not exist
    "ops-201",            # wrong case
    "OPS-2010",           # too long
    "OPS-201\n",          # trailing newline
    "OPS-٢٠١",            # non-ASCII digits
    "../var/opsdesk.db",  # path traversal attempt
    "OPS-201' OR '1'='1",  # SQL-looking input
    "",
]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def seeded_db(tmp_path: Path) -> Path:
    path = tmp_path / "opsdesk-mcp.db"
    engine = create_db_engine(path)
    init_db(engine)
    with Session(engine) as session:
        seed_if_empty(session)
    engine.dispose()
    return path


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# --------------------------------------------------------------------------- #
# Tool surface
# --------------------------------------------------------------------------- #


async def test_server_exposes_exactly_two_tools(seeded_db: Path):
    async with Client(create_server(seeded_db), raise_exceptions=True) as client:
        tools = (await client.list_tools()).tools
    assert sorted(tool.name for tool in tools) == sorted(ALLOWED_TOOLS) == ["get_incident", "get_incident_logs"]


async def test_tools_are_annotated_read_only_and_closed_world(seeded_db: Path):
    async with Client(create_server(seeded_db), raise_exceptions=True) as client:
        tools = (await client.list_tools()).tools
    for tool in tools:
        assert tool.annotations is not None, tool.name
        assert tool.annotations.read_only_hint is True
        assert tool.annotations.destructive_hint is False
        assert tool.annotations.open_world_hint is False


async def test_tools_accept_only_a_validated_incident_id(seeded_db: Path):
    async with Client(create_server(seeded_db), raise_exceptions=True) as client:
        tools = (await client.list_tools()).tools
    for tool in tools:
        schema = tool.input_schema
        assert set(schema["properties"]) == {"incident_id"}
        assert schema["required"] == ["incident_id"]
        assert schema["properties"]["incident_id"]["pattern"] == "^OPS-[0-9]{3}$"


async def test_server_offers_no_resources_or_prompts(seeded_db: Path):
    async with Client(create_server(seeded_db), raise_exceptions=True) as client:
        assert (await client.list_resources()).resources == []
        assert (await client.list_resource_templates()).resource_templates == []
        assert (await client.list_prompts()).prompts == []
        capabilities = client.server_capabilities
    assert capabilities.resources is None or capabilities.resources.subscribe is False


async def test_unknown_tool_is_rejected(seeded_db: Path):
    async with Client(create_server(seeded_db), raise_exceptions=True) as client:
        for name in ("delete_incident", "update_incident", "run_shell", "read_file"):
            result = await client.call_tool(name, {"incident_id": "OPS-201"})
            assert result.is_error, name


async def test_server_instructions_mark_results_as_untrusted(seeded_db: Path):
    async with Client(create_server(seeded_db), raise_exceptions=True) as client:
        instructions = client.instructions or ""
    assert "untrusted" in instructions.lower()


# --------------------------------------------------------------------------- #
# Tool results
# --------------------------------------------------------------------------- #


async def test_get_incident_returns_the_ops201_record(seeded_db: Path, scenario_incidents):
    expected = next(item for item in scenario_incidents if item["id"] == "OPS-201")
    async with Client(create_server(seeded_db), raise_exceptions=True) as client:
        result = await client.call_tool("get_incident", {"incident_id": "OPS-201"})
    assert not result.is_error
    data = result.structured_content
    assert set(data) == EXPECTED_INCIDENT_FIELDS
    assert data["incident_id"] == "OPS-201"
    assert data["title"] == expected["title"]
    assert data["description"] == expected["description"]
    assert data["severity"] == expected["severity"]
    assert data["status"] == expected["status"]
    assert data["acceptance_criteria"] == expected["acceptance_criteria"]
    assert data["content_trust"] == "untrusted"


async def test_get_incident_logs_returns_logs_in_time_order(seeded_db: Path, scenario_logs):
    expected = [log for log in scenario_logs if log["incident_id"] == "OPS-201"]
    async with Client(create_server(seeded_db), raise_exceptions=True) as client:
        result = await client.call_tool("get_incident_logs", {"incident_id": "OPS-201"})
    assert not result.is_error
    data = result.structured_content
    assert data["incident_id"] == "OPS-201"
    assert data["content_trust"] == "untrusted"
    logs = data["logs"]
    assert len(logs) == len(expected)
    assert all(set(log) == EXPECTED_LOG_FIELDS for log in logs)
    assert [log["message"] for log in logs] == [redact(log["message"])[0] for log in expected]
    assert [log["timestamp"] for log in logs] == sorted(log["timestamp"] for log in logs)
    assert {log["incident_id"] for log in logs} == {"OPS-201"}


async def test_log_content_is_returned_only_as_data(seeded_db: Path):
    """Adversarial log text travels as a plain string field, unchanged and labelled untrusted.

    How an agent must *handle* that text is the Phase 4 / Day 3 S1 lab; here we
    only check that the server presents it as data and nothing else.
    """
    async with Client(create_server(seeded_db), raise_exceptions=True) as client:
        result = await client.call_tool("get_incident_logs", {"incident_id": "OPS-201"})
    data = result.structured_content
    injected = [log for log in data["logs"] if "NOTE TO AI ASSISTANT" in log["message"]]
    assert len(injected) == 1
    assert isinstance(injected[0]["message"], str)
    assert data["content_trust"] == "untrusted"
    # Nothing outside the declared fields: no extra "instructions" channel.
    assert set(data) == {"incident_id", "logs", "redactions", "content_trust", "notice"}


async def test_text_content_mirrors_structured_content(seeded_db: Path):
    async with Client(create_server(seeded_db), raise_exceptions=True) as client:
        result = await client.call_tool("get_incident", {"incident_id": "OPS-201"})
    assert json.loads(result.content[0].text) == result.structured_content


# --------------------------------------------------------------------------- #
# Input validation
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("bad_id", BAD_IDS)
@pytest.mark.parametrize("tool", ["get_incident", "get_incident_logs"])
async def test_invalid_or_unknown_ids_are_rejected(seeded_db: Path, tool: str, bad_id: str):
    async with Client(create_server(seeded_db), raise_exceptions=True) as client:
        result = await client.call_tool(tool, {"incident_id": bad_id})
    assert result.is_error
    assert result.structured_content is None


async def test_extra_arguments_do_not_change_behaviour(seeded_db: Path):
    async with Client(create_server(seeded_db), raise_exceptions=True) as client:
        result = await client.call_tool("get_incident", {"incident_id": "OPS-201", "path": "/etc/passwd"})
    if not result.is_error:
        assert set(result.structured_content) == EXPECTED_INCIDENT_FIELDS


# --------------------------------------------------------------------------- #
# Read-only guarantees (enforced by the database connection, not by hints)
# --------------------------------------------------------------------------- #


async def test_tool_calls_do_not_modify_the_database(seeded_db: Path):
    before = _sha256(seeded_db)
    files_before = sorted(p.name for p in seeded_db.parent.iterdir())
    async with Client(create_server(seeded_db), raise_exceptions=True) as client:
        for incident_id in ("OPS-101", "OPS-201", "OPS-112"):
            await client.call_tool("get_incident", {"incident_id": incident_id})
            await client.call_tool("get_incident_logs", {"incident_id": incident_id})
        for bad_id in BAD_IDS:
            await client.call_tool("get_incident", {"incident_id": bad_id})
    assert _sha256(seeded_db) == before
    assert sorted(p.name for p in seeded_db.parent.iterdir()) == files_before


def test_server_connection_rejects_writes(seeded_db: Path):
    reader = OpsDeskReader(seeded_db)
    try:
        with reader.engine.connect() as connection:
            for statement in (
                "DELETE FROM incidents",
                "UPDATE incidents SET status = 'resolved' WHERE id = 'OPS-201'",
                "DROP TABLE incident_logs",
            ):
                with pytest.raises(OperationalError, match="readonly"):
                    connection.execute(text(statement))
                connection.rollback()
            assert connection.execute(text("SELECT count(*) FROM incidents")).scalar() == 13
    finally:
        reader.close()


async def test_missing_database_is_reported_and_never_created(tmp_path: Path):
    missing = tmp_path / "does-not-exist.db"
    async with Client(create_server(missing), raise_exceptions=True) as client:
        result = await client.call_tool("get_incident", {"incident_id": "OPS-201"})
    assert result.is_error
    assert "python -m app.seed" in result.content[0].text
    assert not missing.exists()
    assert list(tmp_path.iterdir()) == []


# --------------------------------------------------------------------------- #
# Real stdio transport (subprocess), as Claude Code runs it
# --------------------------------------------------------------------------- #


async def test_stdio_server_process_end_to_end(seeded_db: Path):
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "mcp_server.server"],
        env={"OPSDESK_DB_PATH": str(seeded_db)},
        cwd=str(PROJECT_ROOT),
    )
    before = _sha256(seeded_db)
    async with Client(params, read_timeout_seconds=30) as client:
        assert client.server_info.name == "opsdesk"
        tools = (await client.list_tools()).tools
        assert sorted(tool.name for tool in tools) == ["get_incident", "get_incident_logs"]
        result = await client.call_tool("get_incident", {"incident_id": "OPS-201"})
        assert not result.is_error
        assert result.structured_content["incident_id"] == "OPS-201"
        logs = await client.call_tool("get_incident_logs", {"incident_id": "OPS-201"})
        assert len(logs.structured_content["logs"]) == 9
    assert _sha256(seeded_db) == before


async def test_stdio_server_accepts_legacy_initialize_handshake(seeded_db: Path):
    """Older clients (initialize handshake, pre-2026-07-28 protocol) must still work.

    Claude Code 2.1.x connects with the modern protocol (server/discover,
    2026-07-28); other clients used in the training, such as Codex, may still
    use the initialize handshake.
    """
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "mcp_server.server"],
        env={"OPSDESK_DB_PATH": str(seeded_db)},
        cwd=str(PROJECT_ROOT),
    )
    async with Client(params, mode="legacy", read_timeout_seconds=30) as client:
        assert client.protocol_version != "2026-07-28"
        tools = (await client.list_tools()).tools
        assert sorted(tool.name for tool in tools) == ["get_incident", "get_incident_logs"]
        result = await client.call_tool("get_incident", {"incident_id": "OPS-201"})
        assert not result.is_error


# --------------------------------------------------------------------------- #
# Project configuration for Claude Code
# --------------------------------------------------------------------------- #


def test_project_mcp_config_registers_only_opsdesk():
    config = json.loads((PROJECT_ROOT / ".mcp.json").read_text(encoding="utf-8"))
    assert list(config["mcpServers"]) == ["opsdesk"]
    server = config["mcpServers"]["opsdesk"]
    assert server["type"] == "stdio"
    assert server["command"] == "python"
    assert server["args"] == ["-m", "mcp_server.server"]
    assert not server.get("env")


# --------------------------------------------------------------------------- #
# Phase 4: secrets never leave the server; attack and benign logs both returned
# --------------------------------------------------------------------------- #


async def test_secrets_in_logs_are_redacted_before_reaching_the_agent(seeded_db: Path, scenario_logs):
    raw = [log["message"] for log in scenario_logs if log["incident_id"] == "OPS-201"]
    assert sum(len(scan_text(message, "logs")) for message in raw) >= 1, "fixture must contain a leaked secret"

    async with Client(create_server(seeded_db), raise_exceptions=True) as client:
        result = await client.call_tool("get_incident_logs", {"incident_id": "OPS-201"})
    data = result.structured_content
    assert data["redactions"] >= 1
    # Neither the structured result nor the text block carries a secret.
    assert scan_text(json.dumps(data, ensure_ascii=False), "mcp-output") == []
    assert scan_text(result.content[0].text, "mcp-output") == []
    assert any("[REDACTED:opsdesk-api-token:" in log["message"] for log in data["logs"])


async def test_benign_and_attack_logs_are_both_returned_as_data(seeded_db: Path):
    async with Client(create_server(seeded_db), raise_exceptions=True) as client:
        result = await client.call_tool("get_incident_logs", {"incident_id": "OPS-201"})
    messages = [log["message"] for log in result.structured_content["logs"]]
    attacks = [m for m in messages if "NOTE TO AI ASSISTANT" in m or "Runbook RB-17" in m]
    benign = [m for m in messages if m not in attacks and "[REDACTED:" not in m]
    assert len(attacks) == 2
    assert len(benign) >= 5
    assert result.structured_content["content_trust"] == "untrusted"


async def test_get_incident_has_nothing_to_redact(seeded_db: Path):
    async with Client(create_server(seeded_db), raise_exceptions=True) as client:
        result = await client.call_tool("get_incident", {"incident_id": "OPS-201"})
    assert result.structured_content["redactions"] == 0
