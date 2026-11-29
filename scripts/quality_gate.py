"""OpsDesk CI quality gate: deterministic gates and the final PASS/BLOCK decision.

The GitHub Actions workflow (.github/workflows/quality-gate.yml) runs this
script from a TRUSTED copy: a worktree of the target branch (the pull
request's base commit), executed with ``python -I`` so nothing from the pull
request's checkout is importable. A pull request therefore cannot weaken the
secret rules, the allowlist, the dependency policy or the test inventory that
judge it; its changes to those files take effect only after review and merge.

    python -I <trusted>/scripts/quality_gate.py secrets   --repo . --base SHA --head SHA --out DIR
    python -I <trusted>/scripts/quality_gate.py deps      --repo . --base SHA --head SHA --out DIR
    python -I <trusted>/scripts/quality_gate.py integrity --repo . --base SHA --head SHA --out DIR
    python    <trusted>/scripts/quality_gate.py environment --requirements requirements.txt ... --out DIR
    python -I <trusted>/scripts/quality_gate.py tests --results test-results.json --run-exit N --out DIR
    python -I <trusted>/scripts/quality_gate.py decide --reports DIR [--summary FILE]

Every gate writes ``gate-<x>-<name>.json`` with ``decision`` PASS or BLOCK and
plain-language ``reasons``. ``decide`` turns a missing or unreadable report into
BLOCK. Reports never contain secret values (only rule, location, fingerprint).
An AI review report is shown as ADVISORY and never changes the decision.

Exit codes: 0 PASS, 1 BLOCK, 2 usage or infrastructure error.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import subprocess
import sys
from pathlib import Path

TRUSTED_ROOT = Path(__file__).resolve().parents[1]
if str(TRUSTED_ROOT) not in sys.path:  # import the TRUSTED copy's security package, never the checkout's
    sys.path.insert(0, str(TRUSTED_ROOT))

PASS, BLOCK = "PASS", "BLOCK"
REPORT_SCHEMA = 1
GATES = {
    "A": "gate-a-environment.json",
    "B": "gate-b-baseline-tests.json",
    "C": "gate-c-student-start-state.json",
    "D": "gate-d-secret-scan.json",
    "E": "gate-e-dependency-security.json",
}
INTEGRITY = "gate-integrity.json"
TITLES = {"A": "Environment", "B": "Baseline tests", "C": "Student start state", "D": "Secret scan",
          "E": "Dependency security", "integrity": "Gate definition files unchanged"}
AI_REVIEW = "ai-review-advisory.json"

# Files that DEFINE the gate. A pull request that changes them needs an instructor (CODEOWNERS) review:
# the workflow of a pull request runs from the pull request itself, so CI alone cannot protect them.
GATE_DEFINITION_PATTERNS = (
    ".github/*", "ci/*", "scripts/quality_gate.py", "scripts/verify_start_state.py",
    "tests/conftest.py", "tests/labs.py", "tests/expected_results.json",
    "pyproject.toml", "pytest.ini", "tox.ini", "setup.cfg", "conftest.py", "*/conftest.py",
    "sitecustomize.py", "*/sitecustomize.py", "usercustomize.py", "*.pth",
)
# Dependency manifests: requirements files are checked with the full policy; pyproject.toml for consistency;
# anything else that can install packages is outside the policy and needs a human.
REQUIREMENTS_PATTERNS = ("requirements*.txt", "*/requirements*.txt", "constraints*.txt", "*/constraints*.txt")
UNSUPPORTED_MANIFESTS = ("setup.py", "Pipfile", "Pipfile.lock", "poetry.lock", "uv.lock", "pdm.lock",
                         "environment.yml", "environment.yaml", "package.json", "package-lock.json")
INSTALL_REQUIREMENTS = "requirements.txt"
ZERO_SHA = "0" * 40
_SHA = re.compile(r"^[0-9a-f]{40}$")
_GIT_ENV = {"GIT_PAGER": "cat", "GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_NOSYSTEM": "1", "LC_ALL": "C"}


class GateError(RuntimeError):
    pass


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def _git(repo: Path, *args: str) -> str:
    completed = subprocess.run(["git", "-c", "core.quotepath=off", *args], cwd=repo, capture_output=True,
                               env={**os.environ, **_GIT_ENV}, timeout=120)
    if completed.returncode != 0:
        raise GateError(f"git {args[0]} failed: {completed.stderr.decode('utf-8', 'replace').strip()[:300]}")
    return completed.stdout.decode("utf-8", "replace")


def _sha(value: str | None, what: str) -> str | None:
    if value in (None, "", ZERO_SHA):
        return None
    if not _SHA.match(value):
        raise GateError(f"{what} must be a full 40-character commit SHA, got {value!r}")
    return value


def changed_files(repo: Path, base: str | None, head: str) -> list[tuple[str, str]]:
    """(status, path) for base...head, or every tracked file (status 'A') when there is no base."""
    if base is None:
        return [("A", p) for p in _git(repo, "ls-tree", "-r", "--name-only", "-z", head).split("\x00") if p]
    out = _git(repo, "diff", "--no-color", "--no-ext-diff", "--no-textconv", "--no-renames", "--name-status", "-z",
               f"{base}...{head}", "--")
    parts = [p for p in out.split("\x00") if p]
    return list(zip(parts[0::2], parts[1::2]))


def _matches(path: str, patterns: tuple[str, ...]) -> bool:
    return any(fnmatch.fnmatchcase(path, p) for p in patterns)


def _report(gate: str, title: str, decision: str, reasons: list[str], details: dict, context: dict) -> dict:
    return {"schema": REPORT_SCHEMA, "gate": gate, "title": title, "decision": decision, "reasons": reasons,
            "details": details, "context": context}


def _write(out: Path, name: str, report: dict) -> int:
    out.mkdir(parents=True, exist_ok=True)
    (out / name).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[{report['gate']}] {report['title']}: {report['decision']}")
    for reason in report["reasons"]:
        print(f"    - {reason}")
    return 0 if report["decision"] == PASS else 1


def _context(args) -> dict:
    return {"base": args.base, "head": args.head, "mode": "diff" if args.base else "full",
            "engine": str(TRUSTED_ROOT.name), "engine_commit": _engine_commit()}


def _engine_commit() -> str | None:
    try:
        return _git(TRUSTED_ROOT, "rev-parse", "HEAD").strip()
    except (GateError, OSError, subprocess.SubprocessError):
        return None


# --------------------------------------------------------------------------- #
# Gate D: secret scan of the lines the change adds
# --------------------------------------------------------------------------- #


def gate_secrets(repo: Path, base: str | None, head: str) -> tuple[str, list[str], dict]:
    from security import secrets

    if base is None:  # push without a previous commit / manual run: every tracked file of head
        files = [p for _, p in changed_files(repo, None, head)]
        findings, scanned, unreadable = [], 0, []
        for path in files:
            blob = subprocess.run(["git", "cat-file", "blob", f"{head}:{path}"], cwd=repo, capture_output=True,
                                  env={**os.environ, **_GIT_ENV})
            if blob.returncode != 0:
                unreadable.append(path)
                continue
            if b"\x00" in blob.stdout[:4096]:
                continue
            scanned += 1
            findings.extend(secrets.scan_text(blob.stdout.decode("utf-8", "replace"), path))
        result = secrets.SecretScanResult(findings=secrets.apply_allowlist(findings), scanned=scanned,
                                          unreadable=unreadable)
        scope = f"all {len(files)} tracked files of {head[:12]}"
    else:
        diff = _git(repo, "diff", "--no-color", "--no-ext-diff", "--no-textconv", "--no-renames", "--unified=0",
                    f"{base}...{head}", "--")
        result = secrets.scan_diff(diff)
        scope = f"lines added in {base[:12]}...{head[:12]} (removed lines are not new leaks)"
    reasons = [f"{f.rule_id} in {f.path}:{f.line} (fingerprint {f.fingerprint}): {f.remediation}" for f in result.blocking]
    if result.unreadable:
        reasons.append(f"{len(result.unreadable)} file(s) could not be read and were NOT scanned")
    decision = BLOCK if reasons else PASS
    details = {"scope": scope, "files_scanned": result.scanned,
               "blocking": [f.to_dict() for f in result.blocking],
               "allowlisted": [f.to_dict() for f in result.allowlisted], "unreadable": result.unreadable,
               "rules": [r.id for r in secrets.SECRET_RULES],
               "note": "Values are never reported: excerpts are redacted, fingerprint = SHA-256[:12]."}
    return decision, reasons, details


# --------------------------------------------------------------------------- #
# Gate E: dependency manifests
# --------------------------------------------------------------------------- #


def _show(repo: Path, head: str, path: str) -> str:
    return _git(repo, "show", f"{head}:{path}")


def check_pyproject(text: str, requirements_text: str) -> list[str]:
    """pyproject.toml must pin exactly, use approved packages and agree with requirements.txt."""
    import tomllib

    from packaging.requirements import InvalidRequirement, Requirement
    from packaging.utils import canonicalize_name

    from security.policies import APPROVED_PACKAGES

    problems = []
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        return [f"pyproject.toml is not valid TOML: {exc}"]
    pins = {}
    for line in requirements_text.splitlines():
        m = re.match(r"^([A-Za-z0-9._-]+)==([^\s;\\]+)", line)
        if m:
            pins[canonicalize_name(m.group(1))] = m.group(2)
    project = data.get("project", {})
    specs = list(project.get("dependencies", []))
    for group in project.get("optional-dependencies", {}).values():
        specs.extend(group)
    for spec in specs:
        try:
            req = Requirement(spec)
        except InvalidRequirement:
            problems.append(f"pyproject.toml: unparsable dependency {spec!r}")
            continue
        name = canonicalize_name(req.name)
        exact = [s.version for s in req.specifier if s.operator == "=="]
        if req.url:
            problems.append(f"pyproject.toml: {name} uses a direct URL")
        if not exact or len(req.specifier) != 1:
            problems.append(f"pyproject.toml: {name} is not pinned exactly (==)")
        if name not in APPROVED_PACKAGES:
            problems.append(f"pyproject.toml: {name} is not on the approved package list")
        if exact and pins.get(name) != exact[0]:
            problems.append(f"pyproject.toml: {name}=={exact[0]} does not match requirements.txt "
                            f"({pins.get(name, 'missing')})")
    return problems


def gate_dependencies(repo: Path, base: str | None, head: str) -> tuple[str, list[str], dict]:
    from security import dependencies

    changed = {path: status for status, path in changed_files(repo, base, head)}
    manifests = sorted(p for p in changed if _matches(p, REQUIREMENTS_PATTERNS) or p == "pyproject.toml"
                       or p.rsplit("/", 1)[-1] in UNSUPPORTED_MANIFESTS)
    # requirements.txt is what CI installs: it is always checked, changed or not.
    to_check = sorted({p for p in manifests if _matches(p, REQUIREMENTS_PATTERNS) and changed[p] != "D"}
                      | {INSTALL_REQUIREMENTS})
    reasons, files = [], {}
    for path in to_check:
        try:
            text = _show(repo, head, path)
        except GateError:
            reasons.append(f"{path}: missing at {head[:12]}")
            continue
        result = dependencies.check_requirements_text(text, source=path)
        files[path] = {"decision": result.decision, "packages": len(result.packages),
                       "findings": [f.to_dict() for f in result.findings]}
        reasons += [f"{path}:{f.line} {f.rule_id} {f.package}: {f.message}" for f in result.blocking]
    if "pyproject.toml" in changed and changed["pyproject.toml"] != "D":
        problems = check_pyproject(_show(repo, head, "pyproject.toml"), _show(repo, head, INSTALL_REQUIREMENTS))
        files["pyproject.toml"] = {"decision": BLOCK if problems else PASS, "findings": problems}
        reasons += problems
    for path in manifests:
        if path.rsplit("/", 1)[-1] in UNSUPPORTED_MANIFESTS and changed[path] != "D":
            reasons.append(f"{path}: this manifest type is not covered by the dependency policy; a human must review it")
            files[path] = {"decision": BLOCK, "findings": ["unsupported manifest"]}
    details = {
        "changed_manifests": manifests, "checked": files,
        "scope": ("requirements*.txt / constraints*.txt: full policy DEP001-DEP008 (source, index, exact pin, hash, "
                  "approved list, internal namespace, look-alike warning, editable). pyproject.toml: exact pins, "
                  "approved list, agreement with requirements.txt. setup.py, Pipfile, poetry/uv/pdm locks, npm: "
                  "BLOCK, not analysed. Nothing is downloaded or installed by this gate."),
        "not_covered": ["malicious code inside an approved, pinned, hashed package",
                        "vulnerabilities (CVE) of approved packages", "licences"],
    }
    return (BLOCK if reasons else PASS), reasons, details


# --------------------------------------------------------------------------- #
# Gate integrity: did the change touch the files that define the gate?
# --------------------------------------------------------------------------- #


# Heuristic: Python lines a change ADDS that look like test-harness manipulation (pytest plugins, hooks,
# pytest/pluggy internals). The test job runs the pull request's code, so such code can rewrite test
# outcomes (shown in the Phase 8 rehearsal). This is a TRIPWIRE, not a security boundary: it reads text,
# so obfuscated code (importlib with built strings, exec, getattr) is NOT detected. A finding means
# "an instructor must review this"; no finding proves nothing. The real control is CODEOWNERS review.
HARNESS_PATTERNS: tuple[tuple[str, str], ...] = (
    ("pytest-plugins-variable", r"\bpytest_plugins\b"),
    ("pluggy-hook-marker", r"\bhook(?:impl|wrapper|spec)\b"),
    ("pytest-hook-function", r"\bdef\s+pytest_[A-Za-z0-9_]+\s*\("),
    ("pytest-internals", r"(?:^|[^A-Za-z0-9_])_pytest\b"),
    ("pluggy", r"\bpluggy\b"),
    ("pytest-env-override", r"\bPYTEST_(?:ADDOPTS|PLUGINS|DISABLE_PLUGIN_AUTOLOAD)\b"),
    ("module-table-patch", r"sys\.modules\[\s*['\"]_?pytest"),
)


def scan_harness_manipulation(diff_text: str) -> list[dict]:
    from security.secrets import added_lines_by_file

    compiled = [(name, re.compile(rx)) for name, rx in HARNESS_PATTERNS]
    findings = []
    for path, lines in added_lines_by_file(diff_text).items():
        if not path.endswith(".py"):
            continue
        for number, text in lines:
            for name, rx in compiled:
                if rx.search(text):
                    findings.append({"path": path, "line": number, "pattern": name})
                    break
    return findings


def gate_integrity(repo: Path, base: str | None, head: str) -> tuple[str, list[str], dict]:
    if base is None:
        return PASS, [], {"note": "not a pull request: nothing to compare"}
    touched = sorted(p for _, p in changed_files(repo, base, head) if _matches(p, GATE_DEFINITION_PATTERNS))
    reasons = [f"{p} defines the quality gate; changing it needs an instructor review (CODEOWNERS)" for p in touched]
    diff = _git(repo, "diff", "--no-color", "--no-ext-diff", "--no-textconv", "--no-renames", "--unified=0",
                f"{base}...{head}", "--", "*.py")
    harness = scan_harness_manipulation(diff)
    reasons += [f"{f['path']}:{f['line']} looks like test-harness manipulation ({f['pattern']}); "
                f"an instructor must review it (heuristic tripwire, not a guarantee)" for f in harness]
    details = {"protected_patterns": list(GATE_DEFINITION_PATTERNS), "touched": touched,
               "harness_findings": harness,
               "harness_note": ("Text heuristic on added Python lines. Obfuscated code is not detected; "
                                "no finding is not evidence of safety. Real control: CODEOWNERS review.")}
    return (BLOCK if reasons else PASS), reasons, details


# --------------------------------------------------------------------------- #
# Gate A: environment (runs with the INSTALLED interpreter, still from the trusted copy)
# --------------------------------------------------------------------------- #


def gate_environment(requirements: Path, python_min: str, install_exit: int, pip_check_exit: int,
                     python_expected: str | None) -> tuple[str, list[str], dict]:
    from importlib import metadata

    reasons = []
    version = ".".join(map(str, sys.version_info[:3]))
    major_minor = tuple(int(x) for x in python_min.split("."))
    if sys.version_info[:2] < major_minor:
        reasons.append(f"Python {version} is older than the required {python_min}")
    if python_expected and not version.startswith(python_expected + "."):
        reasons.append(f"Python {version} is not the CI version {python_expected}")
    if install_exit != 0:
        reasons.append(f"hash-checked install failed (pip exit code {install_exit})")
    if pip_check_exit != 0:
        reasons.append(f"pip check reported broken requirements (exit code {pip_check_exit})")
    pins = {}
    for line in requirements.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^([A-Za-z0-9._-]+)==([^\s;\\]+)(?:\s*;\s*([^\\]+?))?\s*\\?$", line.strip())
        if m:
            marker = (m.group(3) or "").strip()
            if 'sys_platform == "win32"' in marker and sys.platform != "win32":
                continue
            pins[_canon(m.group(1))] = m.group(2)
    installed = {_canon(d.metadata["Name"]): d.version for d in metadata.distributions()}
    tooling = {"pip", "setuptools", "wheel"}
    missing = sorted(f"{n}=={v}" for n, v in pins.items() if installed.get(n) != v)
    extra = sorted(n for n in installed if n not in pins and n not in tooling)
    if install_exit == 0 and missing:
        reasons.append(f"installed versions differ from requirements.txt: {', '.join(missing[:10])}")
    if install_exit == 0 and extra:
        reasons.append(f"packages installed that are not in requirements.txt: {', '.join(extra[:10])}")
    details = {"python": version, "python_min": python_min, "install_exit": install_exit,
               "pip_check_exit": pip_check_exit, "pinned": len(pins), "installed": len(installed),
               "install_mode": "pip --require-hashes --only-binary=:all: (no source builds)"}
    return (BLOCK if reasons else PASS), reasons, details


def _canon(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


# --------------------------------------------------------------------------- #
# Gates B and C: classify the test results against the TRUSTED inventory
# --------------------------------------------------------------------------- #

SUITES = {"tests/test_api.py": "application", "tests/test_mcp.py": "MCP protocol",
          "tests/test_security.py": "security mechanisms", "tests/test_agent.py": "Agent SDK (mock)",
          "tests/test_review_workspace.py": "Agent SDK (mock)", "tests/test_quality_gate.py": "quality gate"}


def classify_tests(results: dict | None, inventory: dict, run_exit: int | None) -> tuple[dict, dict]:
    """Return (gate B report fields, gate C report fields)."""
    b_reasons, c_reasons = [], []
    if results is None:
        reason = "test results are missing or unreadable: the suite did not complete"
        return ({"decision": BLOCK, "reasons": [reason], "details": {}},
                {"decision": BLOCK, "reasons": [reason], "details": {}})
    outcome = {}
    for r in results.get("results", []):
        if not isinstance(r, dict) or not isinstance(r.get("nodeid"), str) or \
                r.get("outcome") not in ("passed", "failed", "error", "skipped"):
            reason = "test results file is malformed"
            return ({"decision": BLOCK, "reasons": [reason], "details": {}},
                    {"decision": BLOCK, "reasons": [reason], "details": {}})
        outcome[r["nodeid"]] = r["outcome"]
    baseline, lab, live = set(inventory["baseline"]), dict(inventory["lab"]), set(inventory["live"])
    known = baseline | set(lab) | live
    new = sorted(set(outcome) - known)

    # Gate B: every baseline test of the target branch and every NEW test must pass.
    suites: dict[str, dict[str, int]] = {}
    for nodeid in sorted(baseline | set(new)):
        state = outcome.get(nodeid, "missing")
        suite = SUITES.get(nodeid.split("::", 1)[0], "other")
        suites.setdefault(suite, {}).setdefault(state, 0)
        suites[suite][state] += 1
        if state == "missing":
            b_reasons.append(f"{nodeid}: missing (deleted, renamed or not collected)")
        elif state != "passed":
            b_reasons.append(f"{nodeid}: {state}" + (" (new test)" if nodeid in new else " (regression)"))
    for nodeid in sorted(live):
        state = outcome.get(nodeid, "missing")
        if state == "missing":
            b_reasons.append(f"{nodeid}: live test missing (deleted or renamed)")
        elif state in ("failed", "error"):
            b_reasons.append(f"{nodeid}: live test {state}")
    if run_exit not in (0, 1):
        b_reasons.append(f"pytest run ended with exit code {run_exit} (interrupted, internal or collection error)")
    b = {"decision": BLOCK if b_reasons else PASS, "reasons": b_reasons,
         "details": {"suites": suites, "baseline": len(baseline), "new_tests": new, "live_skipped": len(live),
                     "inventory": "tests/expected_results.json of the target branch"}}

    # Gate C: lab tests may pass (solved) or fail in the test body (open). Nothing else.
    open_tasks, solved = {}, {}
    for nodeid, marker in sorted(lab.items()):
        state = outcome.get(nodeid, "missing")
        if state == "failed":
            open_tasks.setdefault(marker, []).append(nodeid)
        elif state == "passed":
            solved.setdefault(marker, []).append(nodeid)
        elif state == "missing":
            c_reasons.append(f"{nodeid}: lab test missing (deleted or renamed)")
        else:
            c_reasons.append(f"{nodeid}: lab test {state} (only 'failed in the test body' counts as an open task)")
    c = {"decision": BLOCK if c_reasons else PASS, "reasons": c_reasons,
         "details": {"expected_failures_at_start": len(lab),
                     "open": {m: len(v) for m, v in open_tasks.items()},
                     "solved": {m: len(v) for m, v in solved.items()},
                     "open_tests": open_tasks, "solved_tests": solved}}
    return b, c


# --------------------------------------------------------------------------- #
# Gate F: final decision
# --------------------------------------------------------------------------- #


def decide(reports_dir: Path, require_integrity: bool) -> dict:
    gates, reasons = {}, []
    wanted = dict(GATES)
    if require_integrity:
        wanted["integrity"] = INTEGRITY
    for gate, name in wanted.items():
        path = reports_dir / name
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            decision = data["decision"] if data.get("decision") in (PASS, BLOCK) else BLOCK
            gate_reasons = [str(r) for r in data.get("reasons", [])]
            title = str(data.get("title", gate))
        except (OSError, ValueError, KeyError, TypeError):
            decision, gate_reasons, title = BLOCK, ["report missing or unreadable: the gate did not run "
                                                    "(an earlier gate blocked, or the job failed)"], TITLES[gate]
        gates[gate] = {"title": title, "decision": decision, "reasons": gate_reasons}
        if decision != PASS:
            reasons += [f"Gate {gate} ({title}): {r}" for r in gate_reasons or ["BLOCK"]]
    advisory = None
    ai_path = reports_dir / AI_REVIEW
    if ai_path.is_file():
        try:
            advisory = json.loads(ai_path.read_text(encoding="utf-8"))
        except ValueError:
            advisory = {"status": "unreadable"}
    return {"schema": REPORT_SCHEMA, "gate": "F", "title": "Final decision",
            "decision": BLOCK if reasons else PASS, "reasons": reasons, "gates": gates,
            "ai_review": {"role": "advisory only: never changes the decision", "report": advisory},
            "rule": "PASS only if every deterministic gate reports PASS; a missing gate is BLOCK."}


def render_summary(decision: dict) -> str:
    icon = {PASS: "✅", BLOCK: "⛔"}
    lines = [f"## OpsDesk Quality Gate: {icon[decision['decision']]} {decision['decision']}", "",
             "| Gate | Check | Result |", "|---|---|---|"]
    for gate, g in decision["gates"].items():
        lines.append(f"| {gate} | {g['title']} | {icon.get(g['decision'], '')} {g['decision']} |")
    if decision["reasons"]:
        lines += ["", "### Why it is blocked", ""] + [f"- {r}" for r in decision["reasons"][:50]]
    ai = decision["ai_review"]["report"]
    lines += ["", "### AI review (advisory)", ""]
    if ai:
        lines.append(f"- {json.dumps(ai, ensure_ascii=False)[:400]}")
        lines.append("- Shown for information only. It cannot turn BLOCK into PASS or PASS into BLOCK.")
    else:
        lines.append("- No AI review report in this change. CI never calls a model.")
    lines += ["", "Secret values are never printed: findings show rule, file, line and a SHA-256 fingerprint.",
              "Full JSON reports: workflow artifact `quality-gate-reports`."]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("secrets", "deps", "integrity"):
        p = sub.add_parser(name)
        p.add_argument("--repo", default=".")
        p.add_argument("--base", help="base commit SHA; omit (or all zeros) to check every tracked file")
        p.add_argument("--head", required=True)
        p.add_argument("--out", required=True)
    p_env = sub.add_parser("environment")
    p_env.add_argument("--requirements", required=True)
    p_env.add_argument("--python-min", default="3.12")
    p_env.add_argument("--python-expected")
    p_env.add_argument("--install-exit", type=int, required=True)
    p_env.add_argument("--pip-check-exit", type=int, required=True)
    p_env.add_argument("--out", required=True)
    p_tests = sub.add_parser("tests")
    p_tests.add_argument("--results", required=True)
    p_tests.add_argument("--run-exit", type=int)
    p_tests.add_argument("--inventory", default=str(TRUSTED_ROOT / "tests" / "expected_results.json"))
    p_tests.add_argument("--out", required=True)
    p_dec = sub.add_parser("decide")
    p_dec.add_argument("--reports", required=True)
    p_dec.add_argument("--require-integrity", action="store_true")
    p_dec.add_argument("--summary")
    args = parser.parse_args(argv)

    try:
        if args.command in ("secrets", "deps", "integrity"):
            repo = Path(args.repo).resolve()
            args.base, args.head = _sha(args.base, "--base"), _sha(args.head, "--head")
            if args.head is None:
                raise GateError("--head is required")
            fn, gate, title, name = {
                "secrets": (gate_secrets, "D", "Secret scan", GATES["D"]),
                "deps": (gate_dependencies, "E", "Dependency security", GATES["E"]),
                "integrity": (gate_integrity, "integrity", "Gate definition files unchanged", INTEGRITY),
            }[args.command]
            decision, reasons, details = fn(repo, args.base, args.head)
            return _write(Path(args.out), name, _report(gate, title, decision, reasons, details, _context(args)))
        if args.command == "environment":
            decision, reasons, details = gate_environment(Path(args.requirements), args.python_min, args.install_exit,
                                                          args.pip_check_exit, args.python_expected)
            return _write(Path(args.out), GATES["A"],
                          _report("A", "Environment", decision, reasons, details, {"executable": sys.executable}))
        if args.command == "tests":
            try:
                results = json.loads(Path(args.results).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                results = None
            inventory = json.loads(Path(args.inventory).read_text(encoding="utf-8"))
            b, c = classify_tests(results, inventory, args.run_exit)
            ctx = {"inventory": args.inventory, "run_exit": args.run_exit}
            code_b = _write(Path(args.out), GATES["B"], _report("B", "Baseline tests", b["decision"], b["reasons"], b["details"], ctx))
            code_c = _write(Path(args.out), GATES["C"], _report("C", "Student start state", c["decision"], c["reasons"], c["details"], ctx))
            return max(code_b, code_c)
        if args.command == "decide":
            decision = decide(Path(args.reports), args.require_integrity)
            Path(args.reports, "decision.json").write_text(json.dumps(decision, ensure_ascii=False, indent=2) + "\n",
                                                           encoding="utf-8")
            summary = render_summary(decision)
            print(summary)
            if args.summary:
                with open(args.summary, "a", encoding="utf-8") as handle:
                    handle.write(summary)
            return 0 if decision["decision"] == PASS else 1
    except GateError as exc:
        print(f"quality gate error: {exc}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
