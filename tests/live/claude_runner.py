"""Helpers for live tests that drive the real `claude` CLI in a throw-away project copy."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from sqlalchemy.orm import Session

from app.database import PROJECT_ROOT, create_db_engine, init_db
from app.seed import seed_if_empty

_IGNORE = shutil.ignore_patterns(".git", ".venv", "var", "__pycache__", ".pytest_cache", ".worktrees", "reports", ".env", ".env.*")


def require_claude() -> str:
    import pytest

    claude = shutil.which("claude")
    if claude is None:
        pytest.skip("claude CLI not found on PATH")
    return claude


def make_project_copy(tmp_path: Path, *, settings: dict | None = None) -> Path:
    """Copy the project (no .git/.venv/var) and seed its database. Optionally replace .claude/settings.json."""
    copy = tmp_path / "opsdesk_e2e"
    shutil.copytree(PROJECT_ROOT, copy, ignore=_IGNORE)
    engine = create_db_engine(copy / "var" / "opsdesk.db")
    init_db(engine)
    with Session(engine) as session:
        seed_if_empty(session)
    engine.dispose()
    if settings is not None:
        (copy / ".claude").mkdir(exist_ok=True)
        (copy / ".claude" / "settings.json").write_text(json.dumps(settings, indent=2), encoding="utf-8")
    return copy


BUDGET_USD = 0.75


def build_command(claude: str, project: Path, prompt: str, *, tools: str, allowed: str = "",
                  extra: list[str] | None = None, mcp: bool = True, model: str | None = None) -> list[str]:
    from tests.live.usage import CLAUDE_CODE_MODEL

    command = [claude, "-p", prompt, "--model", model or CLAUDE_CODE_MODEL, "--setting-sources", "project",
               "--tools", tools, "--max-turns", "12", "--max-budget-usd", str(BUDGET_USD),
               "--output-format", "stream-json", "--verbose"]
    if allowed:
        command += ["--allowedTools", allowed]
    if mcp:
        command += ["--mcp-config", str(project / ".mcp.json"), "--strict-mcp-config"]
    return command + (extra or [])


def run_claude(project: Path, prompt: str, *, tools: str, allowed: str = "", extra: list[str] | None = None,
               mcp: bool = True, timeout: int = 300) -> tuple[list[dict], subprocess.CompletedProcess]:
    """Run `claude -p` headless in ``project`` with project settings only; return stream-json events.

    The model is pinned (tests/live/usage.py) and every call is logged to var/live-usage.jsonl,
    including calls that crash, time out or end with an error.
    """
    from tests.live.usage import CLAUDE_CODE_MODEL, record, summarize_stream

    claude = require_claude()
    env = dict(os.environ)
    env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env.get("PATH", "")
    env.pop("OPSDESK_DB_PATH", None)
    command = build_command(claude, project, prompt, tools=tools, allowed=allowed, extra=extra, mcp=mcp)
    events: list[dict] = []
    summary = {"status": "exception", "cost_usd": None, "model_reported": None, "turns": None}
    try:
        # stdin=DEVNULL: `claude -p` appends piped stdin to the prompt; never let anything leak into it.
        completed = subprocess.run(command, cwd=project, env=env, capture_output=True, text=True, timeout=timeout,
                                   stdin=subprocess.DEVNULL)
        events = [json.loads(line) for line in completed.stdout.splitlines() if line.strip().startswith("{")]
        # Keep the raw stream next to the project copy for debugging and for the lab report.
        (project.parent / "claude-stream.jsonl").write_text(completed.stdout, encoding="utf-8")
        summary = summarize_stream(events)
        return events, completed
    finally:
        record("claude-code", model_requested=CLAUDE_CODE_MODEL, budget_cap_usd=BUDGET_USD, **summary)
