"""Offline checks of the live-test harness: pinned models and cost logging for failed calls too.

No model is called here. The real live tests (tests/live, --run-live) rely on these helpers.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from agent import policy as pol
from agent import review
from tests.live import claude_runner, usage


def test_claude_code_runs_pin_the_model_and_cap_the_budget(tmp_path):
    command = claude_runner.build_command("claude", tmp_path, "hi", tools="Read")
    assert command[command.index("--model") + 1] == usage.CLAUDE_CODE_MODEL
    assert command[command.index("--max-budget-usd") + 1] == str(claude_runner.BUDGET_USD)


def test_pinned_models_are_explicit_versions():
    for model in (usage.CLAUDE_CODE_MODEL, usage.PROBE_MODEL, usage.REVIEW_MODEL):
        assert model.startswith("claude-") and model[-1].isdigit(), model


@pytest.mark.parametrize("events, status, cost", [
    ([], "no-result", None),
    ([{"type": "system", "subtype": "init", "model": "m"}], "no-result", None),
    ([{"type": "result", "is_error": True, "total_cost_usd": 0.02, "num_turns": 3}], "error", 0.02),
    ([{"type": "result", "is_error": False, "total_cost_usd": 0.05, "num_turns": 4}], "success", 0.05),
])
def test_stream_summary_never_invents_a_cost(events, status, cost):
    summary = usage.summarize_stream(events)
    assert summary["status"] == status and summary["cost_usd"] == cost


def test_unknown_cost_is_logged_as_unknown_not_zero(tmp_path):
    log = tmp_path / "usage.jsonl"
    usage.record("claude-code", status="no-result", model_requested="claude-x-1", cost_usd=None,
                 budget_cap_usd=0.75, path=log)
    usage.record("claude-code", status="success", model_requested="claude-x-1", cost_usd=0.0123,
                 budget_cap_usd=0.75, path=log)
    first, second = (json.loads(line) for line in log.read_text().splitlines())
    assert (first["cost_usd"], first["cost_status"], first["budget_cap_usd"]) == (None, "unknown", 0.75)
    assert (second["cost_usd"], second["cost_status"]) == (0.0123, "measured")


def _fake_query(messages):
    async def query(prompt, options):
        for message in messages:
            yield message
    return query


@pytest.mark.parametrize("result_kwargs", [
    {"subtype": "error_max_turns", "is_error": True, "structured_output": None},      # run ended with an error
    {"subtype": "success", "is_error": False, "structured_output": "not json at all"},  # schema rejection
])
def test_failed_live_run_still_carries_its_usage(monkeypatch, tmp_path, result_kwargs):
    import claude_agent_sdk
    from claude_agent_sdk import ResultMessage, SystemMessage

    messages = [
        SystemMessage(subtype="init", data={"tools": ["Read", "Grep", "Glob", "StructuredOutput"]}),
        ResultMessage(duration_ms=10, duration_api_ms=8, num_turns=3, session_id="s", total_cost_usd=0.0421,
                      usage={"input_tokens": 5, "output_tokens": 7}, **result_kwargs),
    ]
    monkeypatch.setattr(claude_agent_sdk, "query", _fake_query(messages))
    with pytest.raises(review.ModelOutputError) as excinfo:
        asyncio.run(review._run_live_async("prompt", pol.ToolPolicy(tmp_path), model="claude-test-1",
                                           max_turns=5, max_budget_usd=0.5))
    assert excinfo.value.usage is not None
    assert excinfo.value.usage.cost_usd == 0.0421 and excinfo.value.usage.num_turns == 3


def test_run_without_result_has_no_usage(monkeypatch, tmp_path):
    import claude_agent_sdk
    from claude_agent_sdk import SystemMessage

    monkeypatch.setattr(claude_agent_sdk, "query", _fake_query(
        [SystemMessage(subtype="init", data={"tools": ["Read"]})]))
    with pytest.raises(review.ModelOutputError) as excinfo:
        asyncio.run(review._run_live_async("prompt", pol.ToolPolicy(tmp_path), model="claude-test-1",
                                           max_turns=5, max_budget_usd=0.5))
    assert excinfo.value.usage is None   # reported as "unknown", never as 0


def test_live_tests_use_the_harness():
    live = Path(__file__).parent / "live"
    for name in ("test_review_agent_live.py", "test_claude_code_mcp.py"):
        text = (live / name).read_text(encoding="utf-8")
        assert "from tests.live.usage import" in text and "record(" in text, name
    for name in ("test_prompt_injection_live.py", "test_permission_boundaries_live.py"):
        assert "run_claude(" in (live / name).read_text(encoding="utf-8"), name
