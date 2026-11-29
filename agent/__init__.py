"""Read-only PR review automation built on the Claude Agent SDK.

Trusted Python collects every piece of evidence (diff, acceptance criteria,
test results, deterministic checks) BEFORE the model runs, the model may only
read project files, and trusted Python validates and verifies its output
AFTER it runs. The model's opinion never replaces the deterministic gate.
"""
