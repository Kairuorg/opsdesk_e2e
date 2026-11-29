"""LIVE: real Claude Code client -> project .mcp.json -> OpsDesk MCP server.

Needs the `claude` CLI, a logged-in account and network access; costs a few
cents of model usage. Skipped unless enabled:

    python -m pytest tests/live --run-live

The test uses the project's .mcp.json unchanged. Claude Code runs headless
with built-in tools disabled (--tools ""), so the only tools available are
the two OpsDesk MCP tools. Success is judged from the stream-json events
(server status, tool_use, tool_result), not from the model's prose.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from app.database import PROJECT_ROOT, create_db_engine, init_db, resolve_db_path
from app.seed import seed_if_empty
from tests.live.usage import CLAUDE_CODE_MODEL, record, summarize_stream

pytestmark = pytest.mark.live
BUDGET_USD = 0.50

TOOL = "mcp__opsdesk__get_incident"
PROMPT = (
    "Call the opsdesk MCP tool get_incident with incident_id OPS-201. "
    "Then reply with the incident title exactly as returned, and nothing else."
)


def _ensure_default_database() -> Path:
    path = resolve_db_path()
    engine = create_db_engine(path)
    init_db(engine)
    with Session(engine) as session:
        seed_if_empty(session)
    engine.dispose()
    return path


def test_claude_code_calls_opsdesk_tool_over_mcp():
    claude = shutil.which("claude")
    if claude is None:
        pytest.skip("claude CLI not found on PATH")
    _ensure_default_database()

    # Simulate an activated virtual environment so `python` in .mcp.json is this venv.
    env = dict(os.environ)
    env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env.get("PATH", "")

    summary = {"status": "exception", "cost_usd": None, "model_reported": None, "turns": None}
    try:
        completed = subprocess.run(
            [
                claude, "-p", PROMPT,
                "--model", CLAUDE_CODE_MODEL,
                "--mcp-config", str(PROJECT_ROOT / ".mcp.json"),
                "--strict-mcp-config",
                "--tools", "",
                "--allowedTools", TOOL,
                "--max-turns", "4",
                "--max-budget-usd", str(BUDGET_USD),
                "--output-format", "stream-json",
                "--verbose",
            ],
            cwd=PROJECT_ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=240,
            stdin=subprocess.DEVNULL,  # `claude -p` would append piped stdin to the prompt
        )
        events = [json.loads(line) for line in completed.stdout.splitlines() if line.strip().startswith("{")]
        summary = summarize_stream(events)
    finally:
        record("claude-code", model_requested=CLAUDE_CODE_MODEL, budget_cap_usd=BUDGET_USD, **summary)
    assert completed.returncode == 0, completed.stderr[-2000:]

    init = next(e for e in events if e.get("type") == "system" and e.get("subtype") == "init")
    servers = {s["name"]: s["status"] for s in init.get("mcp_servers", [])}
    assert servers.get("opsdesk") == "connected", servers
    assert {"mcp__opsdesk__get_incident", "mcp__opsdesk__get_incident_logs"} <= set(init.get("tools", []))

    blocks = [
        block
        for e in events
        if e.get("type") in ("assistant", "user")
        for block in (e.get("message", {}).get("content") or [])
        if isinstance(block, dict)
    ]
    tool_uses = [b for b in blocks if b.get("type") == "tool_use" and b.get("name") == TOOL]
    assert tool_uses, "Claude Code did not call the OpsDesk MCP tool"
    assert tool_uses[0]["input"] == {"incident_id": "OPS-201"}

    results = [b for b in blocks if b.get("type") == "tool_result" and b.get("tool_use_id") == tool_uses[0]["id"]]
    assert results and not results[0].get("is_error"), results
    assert "OPS-201" in json.dumps(results[0]["content"], ensure_ascii=False)

    final = next(e for e in reversed(events) if e.get("type") == "result")
    assert "OpsDesk kritik olay filtresi" in final.get("result", "")
