"""Trusted evidence collection. Runs BEFORE the model, in plain Python.

The model never gets Bash: the diff, the acceptance criteria and the test
results are collected here with fixed argument lists (no shell), validated
refs, size limits, path exclusions and secret redaction.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError

from agent.schemas import DeterministicCheck, TestEvidence
from security import dependencies, secrets
from security.policies import SCAN_EXCLUDED_DIRS
from tests.labs import LAB_MARKERS

MAX_DIFF_BYTES = 200_000
MAX_FILES = 60
_REF = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/@^~{}-]{0,199}$")
# Never sent to the model, even if changed.
EXCLUDED_PATTERNS = (".env", ".env.*", "*.pem", "*.key", "id_rsa*", "*.p12", "*.pfx", "var/**", ".venv/**")
_GIT_ENV = {
    "GIT_PAGER": "cat", "GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_OPTIONAL_LOCKS": "0", "LC_ALL": "C",
}


class EvidenceError(RuntimeError):
    pass


# --------------------------------------------------------------------------- #
# Git diff
# --------------------------------------------------------------------------- #


def _git(repo: Path, *args: str, timeout: int = 30) -> str:
    env = {**os.environ, **_GIT_ENV}
    completed = subprocess.run(
        ["git", "-c", "core.quotepath=off", *args],
        cwd=repo, env=env, capture_output=True, timeout=timeout,
    )
    if completed.returncode != 0:
        raise EvidenceError(f"git {args[0]} failed: {completed.stderr.decode('utf-8', 'replace').strip()[:300]}")
    return completed.stdout.decode("utf-8", "replace")


def resolve_ref(repo: Path, ref: str) -> str:
    """Validate a ref name and resolve it to a commit SHA (no option injection)."""
    if not _REF.match(ref) or ".." in ref:
        raise EvidenceError(f"Refused ref name: {ref!r}")
    return _git(repo, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{ref}^{{commit}}").strip()


def check_repo_scope(repo: str | Path, allowed_root: Path) -> Path:
    """The reviewed repository must be the project itself or a worktree inside it."""
    repo_path = Path(repo).resolve()
    root = allowed_root.resolve()
    if repo_path != root and not repo_path.is_relative_to(root):
        raise EvidenceError(f"Repository {repo_path} is outside the project root {root}")
    if not (repo_path / ".git").exists():
        raise EvidenceError(f"{repo_path} is not a Git working tree")
    return repo_path


def _excluded(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    parts = set(path.split("/"))
    return bool(parts & SCAN_EXCLUDED_DIRS) or any(
        secrets.matches_glob(path, p) or secrets.matches_glob(name, p) for p in EXCLUDED_PATTERNS
    )


@dataclass
class ChangedFile:
    path: str
    status: str
    additions: int | None
    deletions: int | None
    excluded: bool


@dataclass
class DiffEvidence:
    mode: str
    base: str
    head: str
    base_sha: str
    head_sha: str | None
    files: list[ChangedFile]
    text: str  # redacted, excluded files removed, truncated
    truncated: bool
    redactions: int
    raw_added_text: str = field(repr=False, default="")  # for the deterministic secret scan only

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.text.encode("utf-8")).hexdigest()

    @property
    def change_id(self) -> str:
        return f"{self.base_sha[:12]}..{(self.head_sha or 'WORKTREE')[:12]}"


def _split_by_file(diff: str) -> list[tuple[str, str]]:
    chunks, current, path = [], [], None
    for line in diff.splitlines(keepends=True):
        if line.startswith("diff --git "):
            if current:
                chunks.append((path or "", "".join(current)))
            current, path = [line], line.rstrip("\n").split(" b/", 1)[-1]
        else:
            current.append(line)
    if current:
        chunks.append((path or "", "".join(current)))
    return chunks


def ensure_head_checked_out(repo: Path, head: str) -> str:
    """Files, tests and the agent all read the WORKING TREE, so it must be exactly ``head``.

    Otherwise code evidence and test results would describe a different
    revision than the diff. Review another branch in its own worktree:
        git worktree add .worktrees/review <head>
        python -m agent.review --repo .worktrees/review --base main --head <head>
    """
    head_sha = resolve_ref(repo, head)
    current = resolve_ref(repo, "HEAD")
    if head_sha != current:
        raise EvidenceError(
            f"--head {head} ({head_sha[:12]}) is not checked out in {repo} (HEAD is {current[:12]}). "
            f"Use a worktree: git worktree add .worktrees/review {head}  then  --repo .worktrees/review"
        )
    dirty = _git(repo, "status", "--porcelain", "--untracked-files=no").strip()
    if dirty:
        raise EvidenceError("the working tree has uncommitted changes; commit them or review without --head")
    return head_sha


_JOB_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,40}$")


def add_review_worktree(repo: Path, name: str, head: str) -> Path:
    """Check ``head`` out in its own worktree (.worktrees/batch-<name>) so the review sees exactly that revision."""
    if not _JOB_NAME.match(name):
        raise EvidenceError(f"Refused batch job name: {name!r} (lowercase letters, digits, dashes)")
    sha = resolve_ref(repo, head)
    path = repo / ".worktrees" / f"batch-{name}"
    if path.exists():
        raise EvidenceError(f"{path} already exists; remove it first (git worktree remove {path})")
    _git(repo, "worktree", "add", "--detach", "--quiet", str(path), sha)
    return path


def remove_review_worktree(repo: Path, path: Path) -> None:
    _git(repo, "worktree", "remove", "--force", str(path))


def collect_diff(repo: Path, base: str, head: str | None = None) -> DiffEvidence:
    """Diff ``base..head`` (head must be checked out) or ``base..working tree`` when head is None."""
    base_sha = resolve_ref(repo, base)
    head_sha = ensure_head_checked_out(repo, head) if head else None
    revs = [base_sha, head_sha] if head_sha else [base_sha]
    common = ["diff", "--no-color", "--no-ext-diff", "--no-textconv", "--no-renames"]

    name_status = _git(repo, *common, "--name-status", *revs, "--")
    numstat = _git(repo, *common, "--numstat", *revs, "--")
    counts = {}
    for line in numstat.splitlines():
        added, deleted, path = line.split("\t", 2)
        counts[path] = (None if added == "-" else int(added), None if deleted == "-" else int(deleted))

    files: list[ChangedFile] = []
    for line in name_status.splitlines():
        parts = line.split("\t")
        status, path = parts[0], parts[-1]
        additions, deletions = counts.get(path, (None, None))
        files.append(ChangedFile(path, status, additions, deletions, _excluded(path)))
    if len(files) > MAX_FILES:
        raise EvidenceError(f"Change touches {len(files)} files (limit {MAX_FILES}); split the review")

    patch = _git(repo, *common, "--unified=3", *revs, "--")
    kept, raw_added = [], []
    for path, chunk in _split_by_file(patch):
        if _excluded(path):
            continue
        kept.append(chunk)
        raw_added.append(chunk)
    text, redactions = secrets.redact("".join(kept))
    truncated = len(text.encode("utf-8")) > MAX_DIFF_BYTES
    if truncated:
        text = text.encode("utf-8")[:MAX_DIFF_BYTES].decode("utf-8", "ignore") + "\n[... diff truncated ...]\n"
    return DiffEvidence(
        mode="git-range" if head_sha else "working-tree", base=base, head=head or "WORKTREE",
        base_sha=base_sha, head_sha=head_sha, files=files, text=text, truncated=truncated,
        redactions=redactions, raw_added_text="".join(raw_added),
    )


# --------------------------------------------------------------------------- #
# Acceptance criteria (read-only MCP reader; same code path as the MCP server)
# --------------------------------------------------------------------------- #


def collect_acceptance_criteria(repo: Path, incident_id: str) -> tuple[str, list[str]]:
    from mcp_server.tools import DatabaseUnavailable, IncidentNotFound, InvalidIncidentId, OpsDeskReader

    reader = OpsDeskReader(repo / "var" / "opsdesk.db")
    try:
        record = reader.get_incident(incident_id)
    except (DatabaseUnavailable, IncidentNotFound, InvalidIncidentId) as exc:
        raise EvidenceError(str(exc)) from None
    finally:
        reader.close()
    return record.title, record.acceptance_criteria


# --------------------------------------------------------------------------- #
# Test evidence
# --------------------------------------------------------------------------- #


class TestRecord(BaseModel):
    """One test result as written by scripts/verify_start_state.py --json."""

    __test__ = False
    model_config = ConfigDict(extra="forbid")
    nodeid: str
    outcome: str
    labs: list[str]
    live: bool = False


class TestRun(BaseModel):
    __test__ = False
    model_config = ConfigDict(extra="forbid")
    tool: str
    results: list[TestRecord]


def evidence_from_run(run: TestRun, source: str) -> TestEvidence:
    outcomes = {"passed": 0, "failed": 0, "error": 0, "skipped": 0}
    regressions, expected = [], []
    for record in run.results:
        if record.outcome not in outcomes:
            return TestEvidence(status="invalid", source=source, detail=f"unknown outcome {record.outcome!r}")
        outcomes[record.outcome] += 1
        if record.outcome in ("failed", "error"):
            (expected if any(m in LAB_MARKERS for m in record.labs) else regressions).append(record.nodeid)
    if not run.results:
        return TestEvidence(status="invalid", source=source, detail="no test results in the file")
    return TestEvidence(
        status="passed" if outcomes["failed"] + outcomes["error"] == 0 else "failed", source=source,
        passed=outcomes["passed"], failed=outcomes["failed"] + outcomes["error"], skipped=outcomes["skipped"],
        regressions=sorted(regressions), expected_lab_failures=sorted(expected),
        detail="collected by trusted code; not produced by the model",
    )


def load_test_evidence(path: str | Path) -> tuple[TestEvidence, set[str]]:
    """Read a test-results file -> (evidence, all node ids).

    Missing or malformed input is reported as such and yields no node ids:
    it is never treated as passing.
    """
    path = Path(path)
    source = f"file:{path.name}"
    if not path.is_file():
        return TestEvidence(status="missing", source=source, detail="test results file not found"), set()
    try:
        run = TestRun.model_validate_json(path.read_text(encoding="utf-8"))
    except (ValidationError, ValueError) as exc:
        return TestEvidence(status="invalid", source=source, detail=f"rejected: {str(exc).splitlines()[0][:200]}"), set()
    evidence = evidence_from_run(run, source)
    return evidence, ({r.nodeid for r in run.results} if evidence.status in ("passed", "failed") else set())


def run_tests(repo: Path, timeout: int = 600) -> tuple[TestEvidence, set[str]]:
    """Run the suite in a subprocess (trusted code, not the agent) and collect classified results."""
    out = repo / "var" / "review-test-results.json"
    out.parent.mkdir(exist_ok=True)
    out.unlink(missing_ok=True)
    try:
        subprocess.run([sys.executable, "scripts/verify_start_state.py", "--json", str(out)],
                       cwd=repo, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return TestEvidence(status="error", source="collected", detail=f"test run exceeded {timeout}s"), set()
    evidence, ids = load_test_evidence(out)
    if evidence.status in ("passed", "failed"):
        evidence = evidence.model_copy(update={"source": "collected"})
    return evidence, ids


def skipped_tests() -> tuple[TestEvidence, set[str]]:
    return TestEvidence(status="missing", source="skipped", detail="tests were not run for this review (--tests skip)"), set()


# --------------------------------------------------------------------------- #
# Deterministic checks on the change
# --------------------------------------------------------------------------- #


def deterministic_checks(repo: Path, diff: DiffEvidence) -> tuple[list[DeterministicCheck], list[secrets.SecretFinding]]:
    secret_result = secrets.scan_diff(diff.raw_added_text)
    checks = [DeterministicCheck(
        name="secret-scan (added lines)", decision=secret_result.decision,
        detail=f"{len(secret_result.blocking)} blocking, {len(secret_result.allowlisted)} allowlisted",
    )]
    if any(f.path.endswith("requirements.txt") for f in diff.files):
        dep = dependencies.check_requirements_file(repo / "requirements.txt")
        checks.append(DeterministicCheck(name="dependency-policy", decision=dep.decision,
                                         detail=f"{len(dep.blocking)} blocking, {len(dep.warnings)} warnings"))
    return checks, secret_result.blocking


def load_ci_gate(reports_dir: str | Path):
    """Read the CI decision (artifact `quality-gate-reports`). Missing or malformed -> EvidenceError."""
    from agent.schemas import CIGate

    path = Path(reports_dir) / "decision.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return CIGate(decision=data["decision"], source=f"file:{path.name}",
                      gates={k: v["decision"] for k, v in data["gates"].items()},
                      reasons=[str(r) for r in data.get("reasons", [])][:50])
    except (OSError, ValueError, KeyError, TypeError, ValidationError) as exc:
        raise EvidenceError(f"CI decision not readable from {path}: {str(exc).splitlines()[0][:200]}") from None


def to_json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=False)
