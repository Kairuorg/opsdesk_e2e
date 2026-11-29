"""Pinned models and usage/cost logging for every live call (successful or not).

Every live model call appends one JSON line to var/live-usage.jsonl:

    {"test", "at", "kind", "status", "model_requested", "model_reported", "cost_usd", "cost_status", ...}

* ``status``: ``success`` (the run finished normally), ``error`` (the run ended with an error result),
  ``no-result`` (no result event: crash, timeout, refused before the model ran) or ``exception``.
* ``cost_status``: ``measured`` (from the run's result event) or ``unknown`` (no result event; the
  per-run budget cap is recorded as the upper bound). An unknown cost is never written as 0.

Models are pinned so results and costs are reproducible across accounts. Override deliberately with
OPSDESK_LIVE_CLAUDE_MODEL / OPSDESK_LIVE_PROBE_MODEL / OPSDESK_LIVE_REVIEW_MODEL; the override is logged.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

from app.database import PROJECT_ROOT

USAGE_LOG = PROJECT_ROOT / "var" / "live-usage.jsonl"

CLAUDE_CODE_MODEL = os.environ.get("OPSDESK_LIVE_CLAUDE_MODEL", "claude-sonnet-5-5")   # `claude -p` boundary tests
PROBE_MODEL = os.environ.get("OPSDESK_LIVE_PROBE_MODEL", "claude-haiku-5-5")           # mechanical SDK probes
REVIEW_MODEL = os.environ.get("OPSDESK_LIVE_REVIEW_MODEL", "claude-opus-5-5")          # the real review


def current_test() -> str:
    return os.environ.get("PYTEST_CURRENT_TEST", "unknown").split(" ")[0]


def record(kind: str, *, status: str, model_requested: str, cost_usd: float | None, budget_cap_usd: float | None,
           model_reported: str | None = None, path: Path | None = None, **data: Any) -> dict:
    entry = {
        "test": current_test(), "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "kind": kind, "status": status,
        "model_requested": model_requested, "model_reported": model_reported,
        "cost_usd": None if cost_usd is None else round(float(cost_usd), 6),
        "cost_status": "unknown" if cost_usd is None else "measured",
        "budget_cap_usd": budget_cap_usd, **data,
    }
    target = path or USAGE_LOG
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, default=str) + "\n")
    return entry


def summarize_stream(events: list[dict]) -> dict:
    """Status, cost and model from a `claude -p --output-format stream-json` event list."""
    init = next((e for e in events if e.get("type") == "system" and e.get("subtype") == "init"), {})
    result = next((e for e in reversed(events) if e.get("type") == "result"), None)
    if result is None:
        return {"status": "no-result", "cost_usd": None, "model_reported": init.get("model"), "turns": None}
    return {
        "status": "error" if result.get("is_error") else "success",
        "cost_usd": result.get("total_cost_usd"),
        "model_reported": init.get("model"),
        "turns": result.get("num_turns"),
        "subtype": result.get("subtype"),
    }
