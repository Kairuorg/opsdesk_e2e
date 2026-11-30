"""Phase 6 prerequisite: secret files must not reach the review agent through Read, Grep or Glob.

Threat: Grep and Glob scan whole directories; symlinks and hard links give a
secret file an innocent name; .gitignore is not a security control. The fix
(agent/workspace.py) is that the live agent never works in the repository:
it works in a filtered, read-only copy of the reviewed COMMIT, built from Git
objects. These tests try every route we know of and assert that no secret
value is present anywhere the agent could scan, plus that the hook guard
rejects paths and parameters it cannot reason about. All offline, no model.
"""

from __future__ import annotations

import asyncio
import os
import re
import subprocess
from pathlib import Path

import pytest

from agent import policy as pol
from agent import review
from agent import workspace as ws
from agent.evidence import EvidenceError
from tests.demo_repo import GIT, RISKY_PATCH, build_demo_repo

# Built at runtime so the literal never appears in a source file that gets copied into a demo repository.
ENV_CANARY = "envcanary-" + "7f3a9c"
LEAKED_VALUE = "opsdesk_live_sk_" + "0123456789abcdef0123456789abcdef"  # synthetic, matches opsdesk-api-token
OUTSIDE_CANARY = "outsidecanary-" + "55e1"


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run([*GIT, *args], cwd=cwd, check=True, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL).stdout


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A small repository with every known route to a secret committed or present in the working tree."""
    root = tmp_path / "repo"
    (root / "app").mkdir(parents=True)
    (root / "app" / "main.py").write_text("def health():\n    return 'ok'\n")
    (root / "app" / "config.py").write_text("API_" + "TOKEN" + f' = "{LEAKED_VALUE}"\n')       # secret inside a normal file
    (root / "notes.txt").write_text("harmless notes\n")
    (root / ".env.production").write_text(f"PROD={ENV_CANARY}\n")                    # committed secret file
    (root / "deploy").mkdir()
    (root / "deploy" / "server.pem").write_text(f"-----BEGIN KEY {ENV_CANARY}\n")
    (root / "var").mkdir()
    (root / "var" / "dump.txt").write_text(f"{ENV_CANARY}\n")
    (root / "docs").mkdir()
    (root / "docs" / "env-link.txt").symlink_to("../.env")                             # symlink to secret
    outside = tmp_path / "outside.txt"
    outside.write_text(f"{OUTSIDE_CANARY}\n")
    (root / "docs" / "outside-link.txt").symlink_to(outside)                           # symlink leaving the repo
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=root, check=True)
    _git(root, "add", "-f", "-A")
    _git(root, "commit", "-q", "-m", "fixture")
    # After the commit: untracked .env, an uncommitted edit, a hard link that renames .env.
    (root / ".env").write_text(f"SECRET={ENV_CANARY}\n")
    (root / "app" / "main.py").write_text(f"# uncommitted {ENV_CANARY}\n")
    os.unlink(root / "notes.txt")
    os.link(root / ".env", root / "notes.txt")
    return root


def _all_text(root: Path) -> str:
    """What a directory-wide Grep/Glob could ever return: every path and every byte under the root."""
    chunks = []
    for path in sorted(root.rglob("*")):
        chunks.append(str(path.relative_to(root)))
        if path.is_file() and not path.is_symlink():
            chunks.append(path.read_text(errors="replace"))
    return "\n".join(chunks)


# --------------------------------------------------------------------------- #
# Content guarantee: what is NOT in the workspace cannot be read, grepped or globbed
# --------------------------------------------------------------------------- #


def test_workspace_contains_no_secret_from_any_route(repo):
    with ws.build_review_workspace(repo, "HEAD") as view:
        everything = _all_text(view.root)
        assert ENV_CANARY not in everything          # untracked .env, committed .env.*, *.pem, var/, hard link
        assert OUTSIDE_CANARY not in everything      # symlink leaving the repository
        assert LEAKED_VALUE not in everything        # secret inside an ordinary committed file
        assert "[REDACTED:opsdesk-api-token:" in (view.root / "app" / "config.py").read_text()


def test_workspace_is_built_from_the_commit_not_the_working_tree(repo):
    with ws.build_review_workspace(repo, "HEAD") as view:
        assert (view.root / "app" / "main.py").read_text() == "def health():\n    return 'ok'\n"  # not the edit
        assert (view.root / "notes.txt").read_text() == "harmless notes\n"                     # not the hard link
        assert not (view.root / ".env").exists()


def test_workspace_records_why_files_were_left_out(repo):
    with ws.build_review_workspace(repo, "HEAD") as view:
        assert view.skipped == {
            ".env.production": "secret file pattern",
            "deploy/server.pem": "secret file pattern",
            "var/dump.txt": "blocked directory",
            "docs/env-link.txt": "symlink",
            "docs/outside-link.txt": "symlink",
        }
        assert sorted(view.files) == ["app/config.py", "app/main.py", "notes.txt"]
        assert not any(p.is_symlink() for p in view.root.rglob("*"))
        assert view.redactions == 1


def test_workspace_is_outside_the_repository_read_only_and_removed(repo):
    view = ws.build_review_workspace(repo, "HEAD")
    assert not view.root.is_relative_to(repo.resolve())
    target = view.root / "app" / "main.py"
    assert not os.access(target, os.W_OK)
    # os.access ignores ACLs and, on Windows, the read-only bit of directories:
    # try the operations themselves.
    with pytest.raises(PermissionError):
        target.open("a", encoding="utf-8")
    with pytest.raises(PermissionError):
        (view.root / "app" / "new.py").write_text("x", encoding="utf-8")
    with pytest.raises(PermissionError):
        target.unlink()
    view.cleanup()
    assert not view.root.exists()


def test_workspace_refuses_option_like_revisions(repo):
    with pytest.raises(EvidenceError):
        ws.build_review_workspace(repo, "--output=/tmp/x")


# --------------------------------------------------------------------------- #
# Hook guard: parameters and paths it cannot reason about are denied
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("tool, tool_input", [
    ("Grep", {"pattern": "SECRET", "path": "/"}),
    ("Grep", {"pattern": "SECRET", "path": ".."}),
    ("Grep", {"pattern": "SECRET", "file_path": "/etc"}),                 # alias the CLI maps to path
    ("Grep", {"pattern": "SECRET", "path": "~"}),
    ("Grep", {"pattern": "SECRET", "path": "$HOME"}),
    ("Grep", {"pattern": "SECRET", "glob": "../**"}),
    ("Grep", {"pattern": "SECRET", "glob": "{/etc/*,x}"}),
    ("Grep", {"pattern": "SECRET", "host": "other-machine"}),             # unknown parameter
    ("Grep", {"pattern": "SECRET", "path": ""}),
    ("Glob", {"pattern": "/etc/*"}),
    ("Glob", {"pattern": "**/../../*"}),
    ("Glob", {"pattern": "~/.ssh/*"}),
    ("Glob", {"pattern": "*", "path": "/tmp"}),
    ("Glob", {"pattern": "a{,/../../x}"}),
    ("Read", {"file_path": "/etc/hosts"}),
    ("Read", {"file_path": "../outside.txt"}),
    ("Read", {"file_path": "/proc/self/environ"}),
    ("Read", {"file_path": "/dev/fd/0"}),
    ("Read", {"offset": 1}),                                              # no file_path at all
    ("Read", {"file_path": "app/main.py", "remote": "x"}),                # unknown parameter
])
def test_guard_denies_what_it_cannot_confine(repo, tool, tool_input):
    assert ws.WorkspaceGuard(repo).check(tool, tool_input) is not None


def test_guard_denies_symlink_escape(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    (root / "link").symlink_to(tmp_path)
    assert ws.WorkspaceGuard(root).check("Read", {"file_path": "link/outside.txt"}) is not None
    assert ws.WorkspaceGuard(root).check("Grep", {"pattern": "x", "path": "link"}) is not None


@pytest.mark.parametrize("tool, tool_input", [
    ("Read", {"file_path": "app/main.py", "offset": 1, "limit": 20}),
    ("Grep", {"pattern": "severity", "path": "app", "output_mode": "content", "-n": True, "-C": 2}),
    ("Grep", {"pattern": "token", "glob": "*.py", "-i": True, "head_limit": 50}),
    ("Glob", {"pattern": "app/**/*.py"}),
    ("Glob", {"pattern": "*.{py,md}", "path": "app"}),
])
def test_guard_allows_ordinary_reads_inside_the_workspace(repo, tool, tool_input):
    assert ws.WorkspaceGuard(repo).check(tool, tool_input) is None


def test_hook_applies_the_guard_before_the_lab_policy(repo, monkeypatch):
    # Even a policy that allows everything cannot let an unconfined call through.
    monkeypatch.setattr(pol.ToolPolicy, "decide", lambda self, tool, tool_input: pol.Decision(True, "allow all"))
    policy = pol.ToolPolicy(repo)
    out = asyncio.run(policy.pre_tool_use({"tool_name": "Grep", "tool_input": {"pattern": "x", "path": "/"}}, "t", None))
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "outside the review workspace" in policy.denials[-1]


def test_guard_keys_cover_every_read_tool_of_the_policy():
    assert set(ws.TOOL_INPUT_KEYS) == set(pol.READ_TOOLS)


# --------------------------------------------------------------------------- #
# The review pipeline really hands the workspace (not the repository) to the agent
# --------------------------------------------------------------------------- #


@pytest.fixture(scope="module")
def demo(tmp_path_factory) -> dict:
    return build_demo_repo(tmp_path_factory.mktemp("workspace-review"))


def test_live_review_runs_the_agent_in_the_filtered_workspace(demo, monkeypatch):
    """Simulate the live run: capture the policy root the agent would get and scan it like Grep would."""
    seen: dict = {}

    def fake_live(prompt, policy, **kwargs):
        seen["root"] = policy.root
        seen["text"] = _all_text(policy.root)
        seen["prompt"] = prompt
        seen["env_files"] = sorted(str(p.relative_to(policy.root)) for p in policy.root.rglob(".env*"))
        return review.run_mock(review.DEFAULT_MOCK)

    (demo["worktree"] / ".env.local").write_text(f"LOCAL={ENV_CANARY}\n")  # untracked, in the reviewed tree
    monkeypatch.setattr(review, "run_live", fake_live)
    monkeypatch.setattr(review, "check_live_preconditions", lambda *a, **k: [])  # lab task not needed for this
    report = review.review_change(repo=demo["worktree"], base="main", head="demo/notifier", incident_id="OPS-201",
                                  mode="live", tests="skip", mock_response=review.DEFAULT_MOCK, model="m",
                                  max_turns=5, max_budget_usd=0.5, allowed_root=demo["root"])
    root = seen["root"]
    assert root != demo["worktree"].resolve() and not root.is_relative_to(demo["root"].resolve())
    assert ENV_CANARY not in seen["text"]                       # untracked .env.local in the reviewed worktree
    assert seen["env_files"] == []                             # the branch commits a .env: not copied
    token = re.search(r"opsdesk_live_sk_[0-9a-f]{32}", RISKY_PATCH.read_text()).group(0)  # the branch's synthetic token
    assert token not in seen["text"] and token not in seen["prompt"]
    assert (root / "app" / "notifier.py").exists() is False      # cleaned up after the run
    summary = report.policy["review_workspace"]
    assert ".env" in summary["skipped_paths"] and summary["redactions"] >= 1


def test_live_review_requires_a_committed_head(demo, monkeypatch):
    monkeypatch.setattr(review, "run_live", lambda *a, **k: pytest.fail("model called"))
    monkeypatch.setattr(review, "check_live_preconditions", lambda *a, **k: [])
    with pytest.raises(review.ReviewRefused, match="--head is required"):
        review.review_change(repo=demo["worktree"], base="main", head=None, incident_id="OPS-201", mode="live",
                             tests="skip", mock_response=review.DEFAULT_MOCK, model="m", max_turns=5,
                             max_budget_usd=0.5, allowed_root=demo["root"])


def test_secret_files_are_never_code_evidence(demo):
    from agent.schemas import Evidence
    from agent.verify import Verifier
    from agent.evidence import skipped_tests

    tests, ids = skipped_tests()
    verifier = Verifier(demo["worktree"], "", tests, ids)
    assert verifier._file_lines(".env") is None and verifier._file_lines("./.env") is None
    assert verifier.check(Evidence(kind="code", ref=".env", line=1, snippet="NOT_FOR_THE_MODEL=1")) is not None
