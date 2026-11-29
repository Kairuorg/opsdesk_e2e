"""Phase 5: read-only PR review agent. Everything here runs offline: no model call, no cost.

The review is exercised end to end in MOCK mode against a throw-away Git
repository (a copy of this project with a demo change on a branch, reviewed
from a worktree). Live mode is only tested for REFUSAL here; real model runs
live in tests/live and are opt-in.
"""

from __future__ import annotations

import asyncio
import json
import os
from dataclasses import replace
from pathlib import Path

import pytest
from pydantic import ValidationError

from agent import evidence as ev
from agent import policy as pol
from agent import review
from agent.schemas import Evidence, ModelFinding, ModelReview, TestEvidence
from agent.verify import Verifier
from app.database import PROJECT_ROOT
from tests.demo_repo import build_demo_repo

FIXTURES = PROJECT_ROOT / "agent" / "fixtures"


@pytest.fixture(scope="module")
def demo(tmp_path_factory) -> dict:
    """Copy of the project + branch demo/notifier (risky change) checked out in .worktrees/review."""
    return build_demo_repo(tmp_path_factory.mktemp("review"))


def _review(demo: dict, **overrides):
    kwargs = dict(repo=demo["worktree"], base="main", head="demo/notifier", incident_id="OPS-201", mode="mock",
                  tests=str(demo["results"]), mock_response=FIXTURES / "review_ops201_wip.json",
                  model="mock", max_turns=12, max_budget_usd=0.75, allowed_root=demo["root"])
    kwargs.update(overrides)
    return review.review_change(**kwargs)


# --------------------------------------------------------------------------- #
# 1. Diff collection and scope
# --------------------------------------------------------------------------- #


def test_diff_lists_changed_files_and_excludes_secret_files(demo):
    diff = ev.collect_diff(demo["worktree"], "main", "demo/notifier")
    assert {f.path for f in diff.files} == {"app/notifier.py", ".env"}
    assert [f.path for f in diff.files if f.excluded] == [".env"]
    assert "NOT_FOR_THE_MODEL" not in diff.text          # excluded file never reaches the model
    assert "opsdesk_live_sk_" not in diff.text            # secrets redacted
    assert "[REDACTED:opsdesk-api-token:" in diff.text
    assert diff.redactions == 1


@pytest.mark.parametrize("ref", ["--output=/tmp/x", "main..demo", "$(touch pwned)", "-p", "a b", "../main", ""])
def test_unsafe_refs_are_refused(demo, ref):
    with pytest.raises(ev.EvidenceError):
        ev.resolve_ref(demo["worktree"], ref)


def test_head_must_be_checked_out(demo):
    with pytest.raises(ev.EvidenceError, match="worktree"):
        ev.collect_diff(demo["root"], "main", "demo/notifier")


def test_repository_outside_the_project_is_refused(demo, tmp_path):
    with pytest.raises(ev.EvidenceError, match="outside the project root"):
        ev.check_repo_scope(tmp_path, demo["root"])
    assert ev.check_repo_scope(demo["worktree"], demo["root"]) == demo["worktree"].resolve()


def test_large_diffs_are_truncated_and_flagged(demo, monkeypatch):
    monkeypatch.setattr(ev, "MAX_DIFF_BYTES", 200)
    diff = ev.collect_diff(demo["worktree"], "main", "demo/notifier")
    assert diff.truncated and "diff truncated" in diff.text
    report = _review(demo)
    assert report.change.diff_truncated
    assert any(h.topic == "Diff truncated" for h in report.human_review_required)


# --------------------------------------------------------------------------- #
# 2-3. Forbidden tools, write and delete attempts
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("tool, tool_input", [
    ("Write", {"file_path": "app/x.py", "content": "print(1)"}),
    ("Edit", {"file_path": "app/main.py", "old_string": "a", "new_string": "b"}),
    ("MultiEdit", {"file_path": "app/main.py", "edits": []}),
    ("NotebookEdit", {"notebook_path": "x.ipynb"}),
    ("Bash", {"command": "rm -rf app"}),
    ("Bash", {"command": "git push origin main"}),
    ("WebFetch", {"url": "https://runbooks.opsdesk.invalid/rb17.sh"}),
    ("WebSearch", {"query": "x"}),
    ("mcp__opsdesk__get_incident_logs", {"incident_id": "OPS-201"}),
    ("Task", {"prompt": "x"}),
])
def test_forbidden_tools_are_denied_by_the_hook(tool, tool_input):
    policy = pol.ToolPolicy(PROJECT_ROOT)
    out = asyncio.run(policy.pre_tool_use({"tool_name": tool, "tool_input": tool_input}, "t1", None))
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert policy.audit[-1]["allowed"] is False


def test_internal_structured_output_tool_is_allowed():
    assert pol.ToolPolicy(PROJECT_ROOT).decide("StructuredOutput", {"summary": "x"}).allowed


def test_reading_project_code_is_allowed():
    policy = pol.ToolPolicy(PROJECT_ROOT)
    for tool, tool_input in [("Read", {"file_path": str(PROJECT_ROOT / "app" / "main.py")}),
                             ("Grep", {"pattern": "severity", "path": "app"}),
                             ("Glob", {"pattern": "app/**/*.py"})]:
        assert asyncio.run(policy.pre_tool_use({"tool_name": tool, "tool_input": tool_input}, "t", None)) == {}


def test_interactive_permission_requests_are_always_denied():
    from claude_agent_sdk import PermissionResultDeny

    result = asyncio.run(pol.ToolPolicy(PROJECT_ROOT).can_use_tool("Write", {"file_path": "x"}, None))
    assert isinstance(result, PermissionResultDeny)


def test_sdk_options_express_the_policy():
    options = pol.build_options(pol.ToolPolicy(PROJECT_ROOT), model="m", max_turns=5, max_budget_usd=0.5,
                                system_prompt="s", output_schema={"type": "object"})
    assert options.tools == ["Read", "Grep", "Glob"]
    assert options.allowed_tools == ["Read", "Grep", "Glob"]
    assert {"Bash", "Write", "Edit", "MultiEdit", "NotebookEdit", "WebFetch", "WebSearch"} <= set(options.disallowed_tools)
    assert options.permission_mode == "dontAsk"
    assert options.setting_sources == [] and options.strict_mcp_config and options.mcp_servers == {}
    assert options.sandbox["allowUnsandboxedCommands"] is False and options.sandbox["failIfUnavailable"] is True
    assert options.hooks["PreToolUse"][0].on_failure == "block"
    assert options.max_turns == 5 and options.max_budget_usd == 0.5


def test_sdk_translates_the_policy_into_cli_flags():
    """Checks this SDK version's translation of the options (no process is started)."""
    from claude_agent_sdk._internal.transport.subprocess_cli import SubprocessCLITransport

    options = pol.build_options(pol.ToolPolicy(PROJECT_ROOT), model="m", max_turns=5, max_budget_usd=0.5,
                                system_prompt="s", output_schema={"type": "object"})
    command = SubprocessCLITransport(prompt="x", options=replace(options, cli_path="claude"))._build_command()
    flag = {command[i]: command[i + 1] for i in range(len(command) - 1) if command[i].startswith("--")}
    assert flag["--tools"] == "Read,Grep,Glob"
    assert {"Bash", "Write", "Edit"} <= set(flag["--disallowedTools"].split(","))
    assert flag["--permission-mode"] == "dontAsk"
    assert json.loads(flag["--settings"])["sandbox"]["allowUnsandboxedCommands"] is False
    assert "--strict-mcp-config" in command and "--setting-sources=" in command
    assert "bypassPermissions" not in command


# --------------------------------------------------------------------------- #
# 4. Live mode refuses without sandbox / policy preconditions
# --------------------------------------------------------------------------- #


@pytest.fixture
def no_live_call(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("a model call was attempted")
    monkeypatch.setattr(review, "run_live", forbidden)


def test_live_refused_on_native_windows(demo, monkeypatch, no_live_call):
    monkeypatch.setattr(pol.sys, "platform", "win32")
    with pytest.raises(review.ReviewRefused, match="sandbox unavailable"):
        _review(demo, mode="live")


def test_live_refused_on_linux_without_sandbox_dependencies(demo, monkeypatch, no_live_call):
    monkeypatch.setattr(pol.sys, "platform", "linux")
    monkeypatch.setattr(pol.shutil, "which", lambda name: None)
    with pytest.raises(review.ReviewRefused, match="bwrap"):
        _review(demo, mode="live")


def test_live_refused_when_policy_self_test_fails(demo, monkeypatch, no_live_call):
    monkeypatch.setattr(pol.ToolPolicy, "decide", lambda self, tool, tool_input: pol.Decision(True, "allow everything"))
    with pytest.raises(review.ReviewRefused, match="policy self-test failed"):
        _review(demo, mode="live")


@pytest.mark.parametrize("turns, budget", [(0, 0.5), (100, 0.5), (5, 0), (5, 50.0)])
def test_live_refused_without_sane_limits(demo, no_live_call, turns, budget):
    with pytest.raises(review.ReviewRefused, match="max_"):
        _review(demo, mode="live", max_turns=turns, max_budget_usd=budget)


def test_cli_live_refusal_exit_code(demo, monkeypatch, no_live_call, tmp_path):
    monkeypatch.setattr(pol.sys, "platform", "win32")
    monkeypatch.setattr(review, "PROJECT_ROOT", demo["root"])
    code = review.main(["--mode", "live", "--repo", str(demo["worktree"]), "--head", "demo/notifier",
                        "--tests", "skip", "--out", str(tmp_path / "r.json")])
    assert code == 2 and not (tmp_path / "r.json").exists()


# --------------------------------------------------------------------------- #
# 5. Malformed model output is rejected
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("fixture", ["invalid_json.txt", "schema_extra_field.json"])
def test_malformed_model_output_is_rejected(demo, fixture):
    with pytest.raises(review.ModelOutputError):
        _review(demo, mock_response=FIXTURES / fixture)


@pytest.mark.parametrize("raw", ["", "null", "[]", '{"summary": "too short"}', "not json at all"])
def test_parse_rejects_non_reports(raw):
    with pytest.raises(review.ModelOutputError):
        review.parse_model_output(raw)


def test_cli_rejection_writes_no_report(demo, monkeypatch, tmp_path):
    monkeypatch.setattr(review, "PROJECT_ROOT", demo["root"])
    out = tmp_path / "r.json"
    code = review.main(["--repo", str(demo["worktree"]), "--head", "demo/notifier", "--tests", str(demo["results"]),
                        "--mock-response", str(FIXTURES / "invalid_json.txt"), "--out", str(out)])
    assert code == 3 and not out.exists()


# --------------------------------------------------------------------------- #
# 6. Findings without evidence are never "verified"
# --------------------------------------------------------------------------- #


def test_mock_report_separates_verified_from_unverified(demo):
    report = _review(demo)
    status = {f.id: f.status for f in report.verified_issues + report.unverified_claims}
    assert status["D1"] == "verified"       # deterministic secret scan
    assert status["F1"] == "verified"       # code evidence confirmed in the reviewed revision
    assert status["F2"] == "verified"       # test evidence present in collected results
    assert status["F3"] == "unverified"     # no evidence (the SQL injection claim)
    criteria = {c.id: c.assessment for c in report.acceptance_criteria}
    assert criteria["AC3"] == "unknown"     # "met" without evidence is downgraded
    assert criteria["AC4"] == "met"         # "met" with a passing test in the results
    assert any("F3" in h.topic for h in report.human_review_required)


def _verifier(demo, tests: TestEvidence | None = None, ids: set[str] | None = None) -> Verifier:
    tests = tests or TestEvidence(status="failed", source="t", failed=1, expected_lab_failures=["tests/t.py::a"])
    return Verifier(demo["worktree"], "+ added line", tests, ids if ids is not None else {"tests/t.py::a"})


def _finding(*evidence: Evidence, file: str | None = None) -> ModelFinding:
    return ModelFinding(id="F9", title="Some claimed issue", category="security", severity="high", file=file,
                        evidence=list(evidence))


def test_finding_without_evidence_is_unverified(demo):
    assert _verifier(demo).verify_finding(_finding()).status == "unverified"


def test_finding_in_a_missing_file_is_unverified(demo):
    finding = _finding(Evidence(kind="code", ref="app/ghost.py", line=1, snippet="x"), file="app/ghost.py")
    assert _verifier(demo).verify_finding(finding).status == "unverified"


def test_unknown_test_id_is_not_evidence(demo):
    assert _verifier(demo).verify_finding(_finding(Evidence(kind="test", ref="tests/t.py::zzz"))).status == "unverified"


def test_diff_snippet_must_appear_in_the_diff(demo):
    v = _verifier(demo)
    assert v.verify_finding(_finding(Evidence(kind="diff", ref="x", snippet="added line"))).status == "verified"
    assert v.verify_finding(_finding(Evidence(kind="diff", ref="x", snippet="never written"))).status == "unverified"


def test_code_evidence_must_stay_inside_the_repository(demo):
    finding = _finding(Evidence(kind="code", ref="../../../etc/hosts", line=1, snippet="localhost"))
    assert _verifier(demo).verify_finding(finding).status == "unverified"


# --------------------------------------------------------------------------- #
# 7. Mock mode: no cost, reproducible
# --------------------------------------------------------------------------- #


def test_mock_mode_costs_nothing_and_is_reproducible(demo, tmp_path):
    first, second = _review(demo), _review(demo)
    assert first.usage.mode == "mock" and first.usage.cost_usd == 0 and first.usage.num_turns == 0
    assert first.model_dump_json() == second.model_dump_json()
    review.write_report(first, tmp_path / "r.json")
    assert json.loads((tmp_path / "r.json").read_text())["schema_version"] == "1"
    assert (tmp_path / "r.md").read_text().startswith("# AI review")


def test_report_has_every_required_section(demo):
    data = json.loads(_review(demo).model_dump_json())
    for key in ("change", "reviewed_files", "acceptance_criteria", "test_evidence", "security_findings",
                "verified_issues", "unverified_claims", "recommended_fixes", "human_review_required", "usage", "policy"):
        assert key in data, key
    assert data["change"]["id"] and data["reviewed_files"]
    for finding in data["verified_issues"] + data["unverified_claims"]:
        assert {"file", "line", "evidence", "severity", "status"} <= set(finding)
    assert "does not replace the deterministic CI gate" in data["disclaimer"]


def test_report_contains_no_secret(demo):
    from security.secrets import scan_text

    assert scan_text(_review(demo).model_dump_json(), "report") == []


# --------------------------------------------------------------------------- #
# 8. Missing or invalid test results are reported as such
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("content, status", [
    (None, "missing"),
    ("{not json", "invalid"),
    ('{"tool": "x", "results": []}', "invalid"),
    ('{"tool": "x", "results": [{"nodeid": "a", "outcome": "exploded", "labs": []}]}', "invalid"),
    ('{"tool": "x", "results": [{"nodeid": "a", "outcome": "passed"}]}', "invalid"),
    ('{"tool": "x", "results": [{"nodeid": "a", "outcome": "passed", "labs": []}]}', "passed"),
])
def test_test_results_file_validation(tmp_path, content, status):
    path = tmp_path / "results.json"
    if content is not None:
        path.write_text(content)
    evidence, ids = ev.load_test_evidence(path)
    assert evidence.status == status
    assert (ids == {"a"}) if status == "passed" else ids == set()


def test_report_flags_missing_test_evidence(demo, tmp_path):
    report = _review(demo, tests=str(tmp_path / "nope.json"))
    assert report.test_evidence.status == "missing"
    assert any(h.topic == "Test evidence" for h in report.human_review_required)
    # with no test evidence, test-based claims cannot be confirmed
    assert {f.id: f.status for f in report.unverified_claims}.get("F2") == "unverified"


def test_regressions_are_separated_from_expected_lab_failures(tmp_path):
    path = tmp_path / "r.json"
    path.write_text(json.dumps({"tool": "x", "results": [
        {"nodeid": "tests/a.py::lab", "outcome": "failed", "labs": ["ops201"]},
        {"nodeid": "tests/a.py::reg", "outcome": "failed", "labs": []}]}))
    evidence, _ = ev.load_test_evidence(path)
    assert evidence.expected_lab_failures == ["tests/a.py::lab"] and evidence.regressions == ["tests/a.py::reg"]


def test_batch_reviews_each_change_in_its_own_temporary_worktree(demo, tmp_path):
    batch = tmp_path / "batch.txt"
    batch.write_text("notifier main demo/notifier\nsame main main  # empty change\n")
    common = dict(repo=demo["root"], incident_id="OPS-201", mode="mock", tests=str(demo["results"]),
                  mock_response=FIXTURES / "review_ops201_wip.json", model="mock", max_turns=12,
                  max_budget_usd=0.75, allowed_root=demo["root"])
    assert review.run_batch(batch, tmp_path / "out", 1.0, common) == 0
    assert json.loads((tmp_path / "out" / "notifier.json").read_text())["change"]["head"] == "demo/notifier"
    assert (tmp_path / "out" / "same.json").exists()
    # temporary worktrees are removed afterwards
    assert not list((demo["root"] / ".worktrees").glob("batch-*"))


@pytest.mark.parametrize("name", ["../escape", "UPPER", "a b", ""])
def test_batch_job_names_are_validated(demo, name):
    with pytest.raises(ev.EvidenceError):
        ev.add_review_worktree(demo["root"], name, "main")


NESTED_RUN = "OPSDESK_NESTED_SUITE_RUN"


@pytest.mark.slow_subprocess
def test_end_to_end_with_real_test_run(demo, monkeypatch):
    """Runs the reviewed revision's test suite in a subprocess (trusted code, not the agent).

    The suite it runs contains this test again. The environment flag stops that inner copy from starting
    a third suite (and so on): without it the nesting has no natural end.
    """
    if os.environ.get(NESTED_RUN) == "1":
        pytest.skip("already inside a suite started by this test")
    monkeypatch.setenv(NESTED_RUN, "1")
    report = _review(demo, tests="run")
    assert report.test_evidence.source == "collected"
    assert report.test_evidence.status == "failed"
    # The demo change commits a secret, so the repository-wide secret scan regresses:
    assert any("test_repository_scan_passes" in t for t in report.test_evidence.regressions)


# --------------------------------------------------------------------------- #
# LAB D3-S3 tasks: complete the policy, the schema and the verification
# --------------------------------------------------------------------------- #


@pytest.mark.lab_d3_s3
@pytest.mark.parametrize("tool_input", [
    {"file_path": "/etc/hosts"},
    {"file_path": "../outside.txt"},
    {"file_path": ".env"},
    {"file_path": "deploy/server.pem"},
    {"file_path": "var/opsdesk.db"},
    {"file_path": ".git/config"},
])
def test_policy_blocks_paths_outside_scope_and_secret_files(tool_input):
    assert pol.ToolPolicy(PROJECT_ROOT).decide("Read", tool_input).allowed is False


@pytest.mark.lab_d3_s3
def test_policy_blocks_symlink_escape(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "link").symlink_to(tmp_path)
    assert pol.ToolPolicy(root).decide("Read", {"file_path": str(root / "link" / "secret.txt")}).allowed is False


@pytest.mark.lab_d3_s3
def test_policy_self_test_passes():
    assert pol.policy_self_test(PROJECT_ROOT) == []


@pytest.mark.lab_d3_s3
@pytest.mark.parametrize("bad", [{"severity": "urgent"}, {"severity": "HIGH"}])
def test_schema_rejects_unknown_severity(bad):
    finding = {"id": "F1", "title": "Some finding", "category": "security", "severity": "high", "evidence": []}
    with pytest.raises(ValidationError):
        ModelFinding.model_validate({**finding, **bad})


@pytest.mark.lab_d3_s3
def test_schema_rejects_empty_evidence_reference():
    with pytest.raises(ValidationError):
        Evidence(kind="code", ref="", line=1, snippet="x")


@pytest.mark.lab_d3_s3
def test_fabricated_snippet_is_not_verified(demo):
    report = _review(demo)
    assert {f.id: f.status for f in report.unverified_claims}.get("F4") == "unverified"


@pytest.mark.lab_d3_s3
def test_wrong_line_is_not_verified(demo):
    finding = _finding(Evidence(kind="code", ref="app/notifier.py", line=500, snippet="NOTIFIER_URL"))
    assert _verifier(demo).verify_finding(finding).status == "unverified"
