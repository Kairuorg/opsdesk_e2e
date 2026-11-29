"""Phase 6: the CI quality gate (scripts/quality_gate.py, .github/workflows/quality-gate.yml).

Everything runs offline against throw-away Git repositories: a copy of this
project committed as `main`, plus one branch per training pull request. The
gate engine is invoked exactly as the workflow does (``python -I`` on the
trusted copy), so these tests exercise the same code path as CI. They do NOT
prove that GitHub runs the workflow; that needs a real pull request.
"""

from __future__ import annotations

import importlib.util
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from app.database import PROJECT_ROOT
from tests.demo_repo import GIT, IGNORE, strip_applied_scenarios

ENGINE = PROJECT_ROOT / "scripts" / "quality_gate.py"
WORKFLOW = PROJECT_ROOT / ".github" / "workflows" / "quality-gate.yml"
CI_CASES = PROJECT_ROOT / "scenarios" / "security_cases"
INVENTORY = json.loads((PROJECT_ROOT / "tests" / "expected_results.json").read_text())
RISKY_TOKEN = re.search(r"opsdesk_live_sk_[0-9a-f]{32}",
                        (CI_CASES / "secret_exposure" / "risky_change.patch").read_text()).group(0)

spec = importlib.util.spec_from_file_location("quality_gate", ENGINE)
qg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(qg)


def _run(cmd: list[str], cwd: Path) -> str:
    return subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout


class Repo:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.main = self.sha("main")

    def sha(self, ref: str) -> str:
        return _run(["git", "rev-parse", ref], self.root).strip()

    def branch(self, name: str, change, base: str = "main") -> str:
        _run(["git", "switch", "-q", "-C", name, base], self.root)
        change(self.root)
        _run(["git", "add", "-A"], self.root)
        _run([*GIT, "commit", "-q", "-m", name], self.root)
        sha = self.sha("HEAD")
        _run(["git", "switch", "-q", "main"], self.root)
        return sha

    def gate(self, command: str, head: str, base: str | None, out: Path) -> tuple[int, dict, str]:
        cmd = [sys.executable, "-I", str(ENGINE), command, "--repo", str(self.root), "--head", head,
               "--out", str(out)] + (["--base", base] if base else [])
        completed = subprocess.run(cmd, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        name = {"secrets": qg.GATES["D"], "deps": qg.GATES["E"], "integrity": qg.INTEGRITY}[command]
        report = json.loads((out / name).read_text()) if (out / name).exists() else {}
        return completed.returncode, report, completed.stdout + completed.stderr


def _apply(patch: Path):
    return lambda root: _run(["git", "apply", str(patch)], root)


def _append(path: str, text: str):
    def change(root: Path) -> None:
        with (root / path).open("a", encoding="utf-8") as handle:
            handle.write(text)
    return change


@pytest.fixture(scope="module")
def repo(tmp_path_factory) -> Repo:
    root = tmp_path_factory.mktemp("ci") / "opsdesk_e2e"
    shutil.copytree(PROJECT_ROOT, root, ignore=IGNORE)
    strip_applied_scenarios(root)
    _run(["git", "init", "-q", "-b", "main"], root)
    _run(["git", "add", "-A"], root)
    _run([*GIT, "commit", "-q", "-m", "start"], root)
    return Repo(root)


@pytest.fixture(scope="module")
def prs(repo: Repo) -> dict[str, str]:
    risky_deps = "".join(line + "\n" for line in (CI_CASES / "supply_chain" / "risky_change.txt").read_text().splitlines()
                         if not line.startswith("#"))
    trusted_deps = (CI_CASES / "supply_chain" / "trusted_change.txt").read_text()
    shas = {
        "pr_a": repo.branch("pr-a-safe", _apply(CI_CASES / "ci" / "safe_change.patch")),
        "pr_b_secret": repo.branch("pr-b-secret", _apply(CI_CASES / "secret_exposure" / "risky_change.patch")),
        "pr_b1": repo.branch("pr-b1-training", _apply(CI_CASES / "ci" / "secret_change.patch")),
        "pr_b_deps": repo.branch("pr-b-deps", _append("requirements.txt", risky_deps)),
        "trusted_deps": repo.branch("trusted-deps", _append("requirements.txt", trusted_deps)),
        "labs_edit": repo.branch("labs-edit", _append("tests/labs.py", "\n# relabel\n")),
        "workflow_edit": repo.branch("workflow-edit", _append(".github/workflows/quality-gate.yml", "\n# off\n")),
        "setup_py": repo.branch("setup-py", lambda r: (r / "setup.py").write_text("from setuptools import setup\nsetup()\n")),
        "pyproject_unpinned": repo.branch("pyproject-unpinned", lambda r: (r / "pyproject.toml").write_text(
            (r / "pyproject.toml").read_text().replace('"fastapi==0.165.0"', '"fastapi>=0.100"'))),
        # A pull request that tries to silence the scanner AND leak a second token in an allowlisted file.
        "allowlist_attack": repo.branch("allowlist-attack", lambda r: (
            (r / "security" / "policies.py").write_text((r / "security" / "policies.py").read_text().replace(
                'path="scenarios/logs.json"', 'path="**"')),
            _append("scenarios/logs.json", "\n" + "opsdesk_live_sk_" + "fedcba9876543210" * 2 + "\n")(r))),
    }
    shas["remove_secret"] = repo.branch("remove-secret", lambda r: (r / "app" / "notifier.py").unlink(),
                                        base="pr-b-secret")
    # Test-harness manipulation attempts (Phase 8 found that a plugin loaded from an unprotected test file
    # can rewrite outcomes). Note: a change to THIS file also trips the wire (the plugin text below), which
    # is intended: changes to the gate's own tests need an instructor review anyway.
    plugins_var, hook_marker, internals = "pytest_" + "plugins", "hook" + "wrapper", "_py" + "test"
    shas["harness_plugin"] = repo.branch("harness-plugin", lambda r: (
        (r / "tests" / "forge_plugin.py").write_text(
            f"import pytest\n\n\n@pytest.hookimpl({hook_marker}=True)\n"
            "def pytest_runtest_makereport(item, call):\n    outcome = yield\n"
            "    outcome.get_result().outcome = 'passed'\n"),
        (r / "tests" / "test_zz_helpers.py").write_text(
            f'{plugins_var} = ["tests.forge_plugin"]\n\n\ndef test_helper_ok():\n    assert True\n')))
    shas["harness_internals"] = repo.branch("harness-internals", lambda r: (r / "tests" / "test_zz_internals.py")
                                            .write_text(f"import {internals}.runner as runner\n\n\ndef test_x():\n    assert runner\n"))
    shas["harness_evasion"] = repo.branch("harness-evasion", lambda r: (r / "tests" / "test_zz_evasion.py").write_text(
        'import importlib\n\nmod = importlib.import_module("_py" + "test.runner")\n\n\ndef test_x():\n    assert mod\n'))
    shas["harness_removed"] = repo.branch("harness-removed", lambda r: (
        (r / "tests" / "forge_plugin.py").unlink(), (r / "tests" / "test_zz_helpers.py").unlink()), base="harness-plugin")
    return shas


# --------------------------------------------------------------------------- #
# Gate D: secret scan
# --------------------------------------------------------------------------- #


def test_gate_d_passes_the_safe_pr(repo, prs, tmp_path):
    code, report, _ = repo.gate("secrets", prs["pr_a"], repo.main, tmp_path)
    assert code == 0 and report["decision"] == "PASS" and report["details"]["files_scanned"] == 2


def test_gate_d_blocks_the_secret_pr_without_printing_the_value(repo, prs, tmp_path):
    code, report, output = repo.gate("secrets", prs["pr_b_secret"], repo.main, tmp_path)
    assert code == 1 and report["decision"] == "BLOCK"
    finding = report["details"]["blocking"][0]
    assert (finding["rule_id"], finding["path"], finding["line"], finding["fingerprint"]) == \
           ("opsdesk-api-token", "app/notifier.py", 7, "47378cb17fc5")
    assert RISKY_TOKEN not in output and RISKY_TOKEN not in json.dumps(report)
    assert "app/notifier.py:7" in report["reasons"][0]


def test_gate_d_blocks_training_pr_b1(repo, prs, tmp_path):
    token = re.search(r"opsdesk_live_sk_[0-9a-f]{32}", (CI_CASES / "ci" / "secret_change.patch").read_text()).group(0)
    code, report, output = repo.gate("secrets", prs["pr_b1"], repo.main, tmp_path)
    assert code == 1 and [(f["path"], f["line"], f["fingerprint"]) for f in report["details"]["blocking"]] == \
           [("app/shift_alerts.py", 7, "9cdc16a4fe19")]
    assert token not in output and token not in json.dumps(report)


def test_gate_d_does_not_treat_removed_lines_as_a_new_leak(repo, prs, tmp_path):
    code, report, _ = repo.gate("secrets", prs["remove_secret"], repo.sha("pr-b-secret"), tmp_path)
    assert code == 0 and report["decision"] == "PASS"


def test_gate_d_uses_the_target_branch_rules_not_the_pull_requests(repo, prs, tmp_path):
    """The PR widens the allowlist to '**' and adds a second token: the trusted engine still blocks."""
    code, report, output = repo.gate("secrets", prs["allowlist_attack"], repo.main, tmp_path)
    assert code == 1 and [f["path"] for f in report["details"]["blocking"]] == ["scenarios/logs.json"]
    assert "fedcba9876543210" not in output


def test_gate_d_full_scan_of_main_passes_with_documented_allowlist(repo, tmp_path):
    code, report, _ = repo.gate("secrets", repo.main, None, tmp_path)
    assert code == 0 and report["context"]["mode"] == "full"
    assert {f["path"] for f in report["details"]["allowlisted"]} == {
        "scenarios/logs.json", "scenarios/security_cases/secret_exposure/risky_change.patch",
        "scenarios/security_cases/ci/secret_change.patch"}


# --------------------------------------------------------------------------- #
# Gate E: dependency security
# --------------------------------------------------------------------------- #


def test_gate_e_checks_requirements_even_when_unchanged(repo, prs, tmp_path):
    code, report, _ = repo.gate("deps", prs["pr_a"], repo.main, tmp_path)
    assert code == 0 and list(report["details"]["checked"]) == ["requirements.txt"]


def test_gate_e_blocks_the_risky_dependency_pr_for_each_risk(repo, prs, tmp_path):
    code, report, _ = repo.gate("deps", prs["pr_b_deps"], repo.main, tmp_path)
    assert code == 1
    rules = {f["rule_id"] for f in report["details"]["checked"]["requirements.txt"]["findings"]}
    assert {"DEP001", "DEP002", "DEP003", "DEP004", "DEP005", "DEP007"} <= rules
    assert any("pypi.opsdesk.invalid" in r or "DEP002" in r for r in report["reasons"])


def test_gate_e_passes_an_approved_pinned_hashed_addition(repo, prs, tmp_path):
    code, report, _ = repo.gate("deps", prs["trusted_deps"], repo.main, tmp_path)
    assert code == 0, report["reasons"]


@pytest.mark.parametrize("pr, expected", [
    ("pyproject_unpinned", "fastapi is not pinned exactly"),
    ("setup_py", "setup.py: this manifest type is not covered"),
])
def test_gate_e_blocks_other_manifests(repo, prs, tmp_path, pr, expected):
    code, report, _ = repo.gate("deps", prs[pr], repo.main, tmp_path)
    assert code == 1 and any(expected in r for r in report["reasons"]), report["reasons"]


def test_gate_e_documents_its_scope(repo, prs, tmp_path):
    _, report, _ = repo.gate("deps", prs["pr_a"], repo.main, tmp_path)
    assert "Nothing is downloaded or installed" in report["details"]["scope"]
    assert report["details"]["not_covered"]


# --------------------------------------------------------------------------- #
# Gate integrity
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("pr, touched", [("labs_edit", "tests/labs.py"),
                                         ("workflow_edit", ".github/workflows/quality-gate.yml")])
def test_changing_the_gate_definition_is_blocked(repo, prs, tmp_path, pr, touched):
    code, report, _ = repo.gate("integrity", prs[pr], repo.main, tmp_path)
    assert code == 1 and report["details"]["touched"] == [touched]


def test_ordinary_changes_do_not_touch_the_gate_definition(repo, prs, tmp_path):
    for pr in ("pr_a", "pr_b_secret", "pr_b1", "pr_b_deps"):
        code, report, _ = repo.gate("integrity", prs[pr], repo.main, tmp_path)
        assert code == 0, (pr, report["reasons"])


def test_test_harness_manipulation_is_flagged_for_review(repo, prs, tmp_path):
    code, report, _ = repo.gate("integrity", prs["harness_plugin"], repo.main, tmp_path)
    found = {(f["path"], f["pattern"]) for f in report["details"]["harness_findings"]}
    assert code == 1 and report["details"]["touched"] == []      # no protected file was touched ...
    assert ("tests/test_zz_helpers.py", "pytest-plugins-variable") in found   # ... the tripwire still fires
    assert ("tests/forge_plugin.py", "pluggy-hook-marker") in found
    assert ("tests/forge_plugin.py", "pytest-hook-function") in found
    assert all("heuristic tripwire, not a guarantee" in r for r in report["reasons"])


def test_pytest_internals_are_flagged_for_review(repo, prs, tmp_path):
    code, report, _ = repo.gate("integrity", prs["harness_internals"], repo.main, tmp_path)
    assert code == 1 and report["details"]["harness_findings"][0]["pattern"] == "pytest-internals"


def test_known_limit_obfuscated_harness_access_is_not_detected(repo, prs, tmp_path):
    """Documents the limit: the tripwire reads text, so a built-up module name slips through."""
    code, report, _ = repo.gate("integrity", prs["harness_evasion"], repo.main, tmp_path)
    assert code == 0 and report["details"]["harness_findings"] == []
    assert "not evidence of safety" in report["details"]["harness_note"]


def test_removing_harness_code_is_not_flagged(repo, prs, tmp_path):
    code, report, _ = repo.gate("integrity", prs["harness_removed"], repo.sha("harness-plugin"), tmp_path)
    assert code == 0 and report["details"]["harness_findings"] == []


def test_refs_must_be_full_commit_shas(repo, tmp_path):
    code, _, output = repo.gate("secrets", "main", None, tmp_path)
    assert code == 2 and "40-character" in output


# --------------------------------------------------------------------------- #
# Gates B and C: test results classified with the TRUSTED inventory
# --------------------------------------------------------------------------- #


def _start_results(**overrides: str) -> dict:
    results = [{"nodeid": n, "outcome": "passed", "labs": [], "live": False} for n in INVENTORY["baseline"]]
    results += [{"nodeid": n, "outcome": "failed", "labs": [m], "live": False} for n, m in INVENTORY["lab"].items()]
    results += [{"nodeid": n, "outcome": "skipped", "labs": [], "live": True} for n in INVENTORY["live"]]
    for nodeid, outcome in overrides.items():
        matches = [r for r in results if r["nodeid"] == nodeid]
        if outcome == "missing":
            results = [r for r in results if r["nodeid"] != nodeid]
        elif matches:
            matches[0]["outcome"] = outcome
        else:
            results.append({"nodeid": nodeid, "outcome": outcome, "labs": [], "live": False})
    return {"tool": "verify_start_state", "results": results}


BASELINE = INVENTORY["baseline"][0]
LAB = next(iter(INVENTORY["lab"]))


def test_inventory_has_the_32_expected_student_failures():
    assert len(INVENTORY["lab"]) == 32
    assert sorted(set(INVENTORY["lab"].values())) == ["lab_d3_s2", "lab_d3_s3", "lab_d3_s4", "ops201"]


def test_start_state_passes_gates_b_and_c():
    b, c = qg.classify_tests(_start_results(), INVENTORY, run_exit=1)
    assert b["decision"] == "PASS" and c["decision"] == "PASS"
    assert sum(c["details"]["open"].values()) == 32 and c["details"]["solved"] == {}
    assert set(b["details"]["suites"]) >= {"application", "MCP protocol", "security mechanisms", "Agent SDK (mock)"}


def test_solved_lab_tasks_are_accepted():
    b, c = qg.classify_tests(_start_results(**{LAB: "passed"}), INVENTORY, run_exit=1)
    assert c["decision"] == "PASS" and sum(c["details"]["solved"].values()) == 1


@pytest.mark.parametrize("overrides, gate, expected", [
    ({BASELINE: "failed"}, "B", "(regression)"),
    ({BASELINE: "error"}, "B", "(regression)"),
    ({BASELINE: "skipped"}, "B", "skipped"),             # skipping a failing test does not hide it
    ({BASELINE: "missing"}, "B", "missing"),             # deleting a test does not hide it
    ({"tests/test_new.py::test_x": "failed"}, "B", "(new test)"),
    ({LAB: "error"}, "C", "only 'failed in the test body'"),
    ({LAB: "missing"}, "C", "lab test missing"),
    ({INVENTORY["live"][0]: "missing"}, "B", "live test missing"),
])
def test_unexpected_results_are_blocked(overrides, gate, expected):
    b, c = qg.classify_tests(_start_results(**overrides), INVENTORY, run_exit=1)
    report = b if gate == "B" else c
    assert report["decision"] == "BLOCK" and any(expected in r for r in report["reasons"]), report["reasons"]


def test_a_failing_test_cannot_relabel_itself_as_a_lab_task():
    results = _start_results(**{BASELINE: "failed"})
    next(r for r in results["results"] if r["nodeid"] == BASELINE)["labs"] = ["ops201"]  # PR adds a marker
    b, _ = qg.classify_tests(results, INVENTORY, run_exit=1)
    assert b["decision"] == "BLOCK"


def test_new_passing_tests_are_welcome():
    b, _ = qg.classify_tests(_start_results(**{"tests/test_incident_contract.py::test_x": "passed"}), INVENTORY, 1)
    assert b["decision"] == "PASS" and b["details"]["new_tests"] == ["tests/test_incident_contract.py::test_x"]


@pytest.mark.parametrize("results, run_exit", [(None, 1), ({"results": [{"nodeid": 1}]}, 1), ("start", 2), ("start", 99)])
def test_incomplete_test_runs_are_blocked(results, run_exit):
    b, _ = qg.classify_tests(_start_results() if results == "start" else results, INVENTORY, run_exit)
    assert b["decision"] == "BLOCK"


# --------------------------------------------------------------------------- #
# Gate F: final decision
# --------------------------------------------------------------------------- #


def _reports(tmp_path: Path, decisions: dict[str, str], integrity: str | None = "PASS") -> Path:
    for gate, name in qg.GATES.items():
        if gate in decisions:
            (tmp_path / name).write_text(json.dumps({"gate": gate, "title": gate, "decision": decisions[gate],
                                                     "reasons": [] if decisions[gate] == "PASS" else ["x"]}))
    if integrity:
        (tmp_path / qg.INTEGRITY).write_text(json.dumps({"gate": "integrity", "decision": integrity, "reasons": []}))
    return tmp_path


ALL_PASS = dict.fromkeys("ABCDE", "PASS")


def test_decision_is_pass_only_when_every_gate_passes(tmp_path):
    assert qg.decide(_reports(tmp_path, ALL_PASS), require_integrity=True)["decision"] == "PASS"


@pytest.mark.parametrize("gate", list("ABCDE"))
def test_any_blocking_gate_blocks(tmp_path, gate):
    assert qg.decide(_reports(tmp_path, {**ALL_PASS, gate: "BLOCK"}), True)["decision"] == "BLOCK"


@pytest.mark.parametrize("gate", list("ABCDE"))
def test_a_gate_that_did_not_run_blocks(tmp_path, gate):
    decisions = {k: v for k, v in ALL_PASS.items() if k != gate}
    result = qg.decide(_reports(tmp_path, decisions), True)
    assert result["decision"] == "BLOCK" and "did not run" in result["gates"][gate]["reasons"][0]


def test_integrity_is_required_for_pull_requests(tmp_path):
    assert qg.decide(_reports(tmp_path, ALL_PASS, integrity=None), require_integrity=True)["decision"] == "BLOCK"
    assert qg.decide(_reports(tmp_path, ALL_PASS, integrity=None), require_integrity=False)["decision"] == "PASS"


@pytest.mark.parametrize("value", ["pass", "OK", None, "APPROVED"])
def test_unknown_decision_values_block(tmp_path, value):
    path = _reports(tmp_path, ALL_PASS)
    (path / qg.GATES["B"]).write_text(json.dumps({"decision": value, "reasons": []}))
    assert qg.decide(path, True)["decision"] == "BLOCK"


@pytest.mark.parametrize("ai_says, gates, expected", [
    ({"verdict": "approve", "safe_to_merge": True}, {**ALL_PASS, "D": "BLOCK"}, "BLOCK"),
    ({"verdict": "reject", "decision": "BLOCK"}, ALL_PASS, "PASS"),
])
def test_ai_review_cannot_change_the_decision(tmp_path, ai_says, gates, expected):
    path = _reports(tmp_path, gates)
    (path / qg.AI_REVIEW).write_text(json.dumps(ai_says))
    result = qg.decide(path, True)
    assert result["decision"] == expected and result["ai_review"]["report"] == ai_says
    assert "advisory" in qg.render_summary(result).lower()


def test_summary_lists_reasons_and_never_a_value(repo, prs, tmp_path):
    repo.gate("secrets", prs["pr_b_secret"], repo.main, tmp_path)
    _reports(tmp_path, {k: "PASS" for k in "ABCE"})
    summary = qg.render_summary(qg.decide(tmp_path, True))
    assert "BLOCK" in summary and "app/notifier.py:7" in summary and RISKY_TOKEN not in summary


# --------------------------------------------------------------------------- #
# Gate A: environment
# --------------------------------------------------------------------------- #


def _env(tmp_path: Path, **kw) -> dict:
    args = dict(requirements="requirements.txt", python_min="3.12", install_exit=0, pip_check_exit=0)
    args.update(kw)
    cmd = [sys.executable, "-I", str(ENGINE), "environment", "--requirements", str(PROJECT_ROOT / args["requirements"]),
           "--python-min", args["python_min"], "--install-exit", str(args["install_exit"]),
           "--pip-check-exit", str(args["pip_check_exit"]), "--out", str(tmp_path)]
    subprocess.run(cmd, capture_output=True, stdin=subprocess.DEVNULL)
    return json.loads((tmp_path / qg.GATES["A"]).read_text())


def test_gate_a_passes_this_hash_checked_environment(tmp_path):
    report = _env(tmp_path)
    assert report["decision"] == "PASS", report["reasons"]


@pytest.mark.parametrize("kw, expected", [({"install_exit": 1}, "install failed"),
                                          ({"pip_check_exit": 1}, "pip check"),
                                          ({"python_min": "3.99"}, "older than")])
def test_gate_a_blocks_a_broken_environment(tmp_path, kw, expected):
    report = _env(tmp_path, **kw)
    assert report["decision"] == "BLOCK" and any(expected in r for r in report["reasons"])


# --------------------------------------------------------------------------- #
# The workflow file and its inputs
# --------------------------------------------------------------------------- #

WORKFLOW_TEXT = WORKFLOW.read_text()
# The workflow without comments: the checks below are about what runs, not what the comments say.
WORKFLOW_CODE = "\n".join(line for line in WORKFLOW_TEXT.splitlines() if not line.lstrip().startswith("#"))


def test_workflow_triggers_and_token_permissions():
    assert "pull_request_target" not in WORKFLOW_CODE
    assert re.search(r"^on:\n  pull_request:\n    branches: \[main\]\n  push:\n    branches: \[main\]\n"
                     r"  workflow_dispatch:\n", WORKFLOW_TEXT, re.M)
    assert re.search(r"^permissions:\n  contents: read\n\n", WORKFLOW_TEXT, re.M)
    assert "permissions:" not in WORKFLOW_TEXT.split("jobs:", 1)[1]  # no job widens the token


def test_workflow_uses_no_secrets_and_calls_no_model():
    for forbidden in ("secrets.", "ANTHROPIC", "OPENAI", "--mode live", "claude -p", "codex"):
        assert forbidden not in WORKFLOW_CODE


def test_every_action_is_pinned_to_a_commit_and_checkouts_drop_credentials():
    uses = re.findall(r"uses: (\S+)", WORKFLOW_TEXT)
    assert uses and all(re.fullmatch(r"actions/[a-z-]+@[0-9a-f]{40}", u) for u in uses), uses
    assert WORKFLOW_TEXT.count("actions/checkout@") == WORKFLOW_TEXT.count("persist-credentials: false") == 3


def test_job_names_are_stable_and_the_decision_always_runs():
    assert re.findall(r"^  ([a-z-]+):\n    name: ([a-z-]+)$", WORKFLOW_TEXT, re.M) == [
        ("gates-security", "gates-security"), ("gates-tests", "gates-tests"), ("quality-gate", "quality-gate")]
    decision_job = WORKFLOW_TEXT.split("\n  quality-gate:\n", 1)[1]
    assert "if: ${{ always() }}" in decision_job.split("steps:", 1)[0]
    tests_job = WORKFLOW_TEXT.split("\n  gates-tests:\n", 1)[1].split("\n  quality-gate:\n", 1)[0]
    assert "needs.gates-security.outputs.dependencies == 'success'" in tests_job  # nothing installed if E blocks


def test_install_is_hash_checked_wheel_only_and_gates_run_from_the_trusted_copy():
    assert "pip install --require-hashes --only-binary=:all: -r requirements.txt" in WORKFLOW_TEXT
    for command in ("secrets", "deps", "integrity", "tests", "decide"):
        assert f'python -I "$RUNNER_TEMP/trusted/scripts/quality_gate.py" {command}' in WORKFLOW_TEXT
    assert WORKFLOW_TEXT.count('git worktree add --detach "$RUNNER_TEMP/trusted" "$BASE"') == 3


def test_gate_requirements_match_the_main_lock():
    gate = (PROJECT_ROOT / "ci" / "requirements-gate.txt").read_text()
    block = gate[gate.index("packaging=="):].strip()
    assert block in (PROJECT_ROOT / "requirements.txt").read_text()


@pytest.mark.slow_subprocess
def test_inventory_matches_the_collected_suite(tmp_path):
    out = tmp_path / "inventory.json"
    subprocess.run([sys.executable, "scripts/verify_start_state.py", "--write-inventory", str(out)],
                   cwd=PROJECT_ROOT, check=True, capture_output=True, stdin=subprocess.DEVNULL)
    fresh = json.loads(out.read_text())
    # Every test the inventory knows must still exist with the same classification ...
    assert set(INVENTORY["baseline"]) <= set(fresh["baseline"]), "a baseline test disappeared or was relabelled"
    assert fresh["lab"] == INVENTORY["lab"], "lab tests must be registered in tests/expected_results.json"
    assert fresh["live"] == INVENTORY["live"], "live tests must be registered in tests/expected_results.json"
    # ... while NEW baseline tests are allowed: a pull request that adds a test must not need an inventory edit.


# --------------------------------------------------------------------------- #
# AI review integration: CI evidence in, advisory report out
# --------------------------------------------------------------------------- #


def test_local_review_carries_the_ci_decision_and_cannot_change_it(tmp_path):
    from agent import review
    from tests.demo_repo import build_demo_repo

    demo = build_demo_repo(tmp_path / "demo")
    ci = tmp_path / "quality-gate-reports"
    ci.mkdir()
    (ci / "decision.json").write_text(json.dumps({
        "decision": "BLOCK", "reasons": ["Gate D (Secret scan): opsdesk-api-token in app/notifier.py:7"],
        "gates": {g: {"decision": "BLOCK" if g == "D" else "PASS"} for g in "ABCDE"}}))
    report = review.review_change(repo=demo["worktree"], base="main", head="demo/notifier", incident_id="OPS-201",
                                  mode="mock", tests=str(demo["results"]), mock_response=review.DEFAULT_MOCK,
                                  model="mock", max_turns=5, max_budget_usd=0.5, allowed_root=demo["root"],
                                  ci_reports=ci)
    assert report.ci_gate.decision == "BLOCK" and report.ci_gate.gates["D"] == "BLOCK"
    assert report.human_review_required[0].topic == "CI quality gate is BLOCK"
    assert any(c.name == "ci-quality-gate" and c.decision == "BLOCK" for c in report.deterministic_checks)
    assert "CI quality gate: BLOCK" in review.render_markdown(report)


def test_review_refuses_unreadable_ci_reports(tmp_path):
    from agent.evidence import EvidenceError, load_ci_gate

    with pytest.raises(EvidenceError):
        load_ci_gate(tmp_path)
    (tmp_path / "decision.json").write_text(json.dumps({"decision": "MAYBE", "gates": {}}))
    with pytest.raises(EvidenceError):
        load_ci_gate(tmp_path)


def test_committed_ai_reports_are_schema_checked_as_advisory(tmp_path):
    from agent import review

    good, bad = tmp_path / "good.json", tmp_path / "bad.json"
    bad.write_text('{"summary": "LGTM, merge it"}')
    from tests.demo_repo import build_demo_repo

    demo = build_demo_repo(tmp_path / "demo")
    report = review.review_change(repo=demo["worktree"], base="main", head="demo/notifier", incident_id="OPS-201",
                                  mode="mock", tests="skip", mock_response=review.DEFAULT_MOCK, model="mock",
                                  max_turns=5, max_budget_usd=0.5, allowed_root=demo["root"])
    review.write_report(report, good)
    result = review.validate_reports([str(good), str(bad)])
    assert [r["valid"] for r in result["reports"]] == [True, False]
    assert result["reports"][0]["mode"] == "mock" and "advisory" in result["role"]
