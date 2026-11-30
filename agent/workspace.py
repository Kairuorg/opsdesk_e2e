"""Filtered, read-only review workspace and the tool-input guard. Trusted code.

Why this exists
---------------
A path rule alone cannot keep secret files out of the model's context:
``Grep`` searches whole directories (``rg PATH``), ``Glob`` lists them, a
symlink or hard link gives a secret file a harmless name, and ``.gitignore``
is a convenience, not a security control. So the live review agent never
works in the repository at all. Trusted Python builds a separate directory
that contains ONLY what the reviewer is allowed to see, and the agent's
working directory and path scope is that directory:

* contents come from Git OBJECTS of the reviewed commit (``git ls-tree`` +
  ``git cat-file``), never from the working tree: untracked files (``.env``),
  uncommitted edits and hard links in the working tree cannot leak in;
* secret-looking paths (``.env*``, ``*.pem``, ``*.key``, ``id_rsa*`` ...) and
  blocked directories (``var/``, ``.venv/``) are left out even if committed;
* symlinks and submodules are never copied (only regular files are written,
  with ``O_EXCL | O_NOFOLLOW``);
* every file is passed through the secret redactor, so a secret committed
  inside an ordinary file reaches the model only as ``[REDACTED:rule:fp]``;
* binary and oversized files are left out; files and directories are made
  read-only; the directory is outside the repository and deleted afterwards.

What the agent can reach with Read/Grep/Glob is therefore decided by what
was written here, whatever paths, globs or directory scans it tries.

``WorkspaceGuard`` is the second, independent layer (in the PreToolUse hook):
it only accepts the documented input keys of Read, Grep and Glob in Claude
Code 2.1.332 and requires every path to resolve inside the workspace. If the
targets of a call cannot be determined reliably (unknown key, ``~``, ``$``,
brace or ``..`` patterns), the call is denied.
"""

from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from agent import evidence as ev
from agent.policy import BLOCKED_DIRS, SECRET_PATH_PATTERNS
from security import secrets

MAX_FILE_BYTES = 512_000
MAX_TOTAL_BYTES = 20_000_000

# Input keys of the read tools, taken from the tool schemas in the Claude Code CLI 2.1.332 bundle
# (claude-agent-sdk 0.2.189). Grep also normalises the aliases file_path -> path and -l/-c/-r.
# A key not listed here is denied: a new CLI version must be reviewed before it is trusted.
TOOL_INPUT_KEYS: dict[str, frozenset[str]] = {
    "Read": frozenset({"file_path", "offset", "limit", "pages", "allow_large"}),
    "Grep": frozenset({"pattern", "path", "file_path", "glob", "output_mode", "-B", "-A", "-C", "context",
                       "-n", "-i", "-o", "type", "head_limit", "offset", "multiline", "-l", "-c", "-r"}),
    "Glob": frozenset({"pattern", "path"}),
}
PATH_KEYS = ("file_path", "path")
_GLOB_SAFE = re.compile(r"^[A-Za-z0-9_.*?\[\]{},/ +@=-]+$")


def is_hidden_from_reviewer(path: str) -> str | None:
    """Why a repository path is left out of the workspace, or None if it may be included."""
    pure = PurePosixPath(path)
    if pure.is_absolute() or ".." in pure.parts or "\\" in path or "\x00" in path or not path:
        return "unsafe path"
    if set(pure.parts) & set(BLOCKED_DIRS):
        return "blocked directory"
    if ev._excluded(path) or any(secrets.matches_glob(pure.name, p) for p in SECRET_PATH_PATTERNS):
        return "secret file pattern"
    return None


@dataclass
class ReviewWorkspace:
    root: Path
    revision: str
    files: list[str] = field(default_factory=list)
    skipped: dict[str, str] = field(default_factory=dict)  # path -> reason (never the content)
    redactions: int = 0

    def summary(self) -> dict[str, Any]:
        reasons: dict[str, int] = {}
        for reason in self.skipped.values():
            reasons[reason] = reasons.get(reason, 0) + 1
        return {"source": f"git objects of {self.revision[:12]}", "files": len(self.files),
                "skipped": dict(sorted(reasons.items())), "redactions": self.redactions,
                "skipped_paths": sorted(self.skipped)}

    def cleanup(self) -> None:
        if not self.root.exists():
            return
        _unseal_windows(self.root)
        for dirpath, dirnames, filenames in os.walk(self.root):
            os.chmod(dirpath, 0o700)
            for name in dirnames:
                os.chmod(os.path.join(dirpath, name), 0o700)
            for name in filenames:  # Windows cannot delete read-only files
                os.chmod(os.path.join(dirpath, name), 0o600)
        shutil.rmtree(self.root, ignore_errors=True)

    def __enter__(self) -> "ReviewWorkspace":
        return self

    def __exit__(self, *exc) -> None:
        self.cleanup()


def _tree_entries(repo: Path, sha: str) -> list[tuple[str, str, str, str]]:
    out = ev._git(repo, "ls-tree", "-r", "-z", "--full-tree", sha)
    entries = []
    for record in out.split("\x00"):
        if not record:
            continue
        meta, path = record.split("\t", 1)
        mode, kind, obj = meta.split(" ")
        entries.append((mode, kind, obj, path))
    return entries


def _read_blobs(repo: Path, objects: list[str]) -> dict[str, bytes]:
    """Read many blobs with one ``git cat-file --batch`` process (no shell)."""
    if not objects:
        return {}
    completed = subprocess.run(
        ["git", "cat-file", "--batch"], cwd=repo, input=("\n".join(objects) + "\n").encode(),
        capture_output=True, timeout=60, env={**os.environ, **ev._GIT_ENV},
    )
    if completed.returncode != 0:
        raise ev.EvidenceError("git cat-file failed while building the review workspace")
    data, blobs, pos = completed.stdout, {}, 0
    for obj in objects:
        header_end = data.index(b"\n", pos)
        header = data[pos:header_end].decode()
        sha, kind, size = header.split(" ")
        start = header_end + 1
        blobs[obj] = data[start:start + int(size)]
        pos = start + int(size) + 1
    return blobs


def build_review_workspace(repo: Path, revision: str, parent: Path | None = None) -> ReviewWorkspace:
    """Write the reviewable files of ``revision`` into a new read-only temporary directory."""
    sha = ev.resolve_ref(repo, revision)
    root = Path(tempfile.mkdtemp(prefix="opsdesk-review-", dir=parent)).resolve()
    if root.is_relative_to(Path(repo).resolve()):
        shutil.rmtree(root)
        raise ev.EvidenceError("the review workspace must be outside the repository")
    workspace = ReviewWorkspace(root=root, revision=sha)
    try:
        candidates = []
        for mode, kind, obj, path in _tree_entries(repo, sha):
            if mode == "120000":
                workspace.skipped[path] = "symlink"
            elif kind != "blob":
                workspace.skipped[path] = "submodule"
            elif reason := is_hidden_from_reviewer(path):
                workspace.skipped[path] = reason
            else:
                candidates.append((obj, path))
        blobs = _read_blobs(repo, [obj for obj, _ in candidates])
        total = 0
        for obj, path in candidates:
            data = blobs[obj]
            if len(data) > MAX_FILE_BYTES:
                workspace.skipped[path] = "too large"
                continue
            if b"\x00" in data[:4096]:
                workspace.skipped[path] = "binary"
                continue
            total += len(data)
            if total > MAX_TOTAL_BYTES:
                raise ev.EvidenceError("revision too large for a review workspace")
            text, count = secrets.redact(data.decode("utf-8", errors="replace"))
            workspace.redactions += count
            _write_read_only(root, path, text)
            workspace.files.append(path)
        _seal(root)
    except BaseException:
        workspace.cleanup()
        raise
    return workspace


def _write_read_only(root: Path, path: str, text: str) -> None:
    target = (root / path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.parent.resolve().is_relative_to(root):
        raise ev.EvidenceError(f"refused to write outside the workspace: {path}")
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text)
    os.chmod(target, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)


def _seal(root: Path) -> None:
    for dirpath, dirnames, _ in os.walk(root, topdown=False):
        os.chmod(dirpath, 0o555)
    _seal_windows(root)


# On Windows, chmod only sets the READONLY attribute. Windows ignores that
# attribute on directories, so new files could still be created. An inherited
# deny ACE for Everyone makes the tree really read-only: write data / add file
# (WD), append / add subdirectory (AD), write (extended) attributes (WEA, WA:
# the READONLY bit cannot be cleared) and delete child (DC). Files stay
# undeletable because they keep the READONLY bit. Do not add D: icacls then
# widens the ACE to generic write, which includes SYNCHRONIZE and blocks reads.
# The owner keeps WRITE_DAC, so cleanup can remove the ACE again.
_EVERYONE = "*S-1-1-0"
_DENY_WRITE = "(OI)(CI)(WD,AD,WEA,WA,DC)"


def _icacls(*args: str) -> None:
    completed = subprocess.run(["icacls", *args], capture_output=True, timeout=60)
    if completed.returncode != 0:
        raise ev.EvidenceError("icacls failed while sealing the review workspace")


def _seal_windows(root: Path) -> None:
    if sys.platform == "win32":
        _icacls(str(root), "/deny", f"{_EVERYONE}:{_DENY_WRITE}", "/Q")


def _unseal_windows(root: Path) -> None:
    if sys.platform == "win32":
        try:
            _icacls(str(root), "/remove:d", _EVERYONE, "/Q")
        except (ev.EvidenceError, OSError, subprocess.SubprocessError):
            pass  # best effort: rmtree below reports nothing, the test checks removal


# --------------------------------------------------------------------------- #
# Tool-input guard (runs in the PreToolUse hook before the lab policy)
# --------------------------------------------------------------------------- #


class WorkspaceGuard:
    def __init__(self, root: Path) -> None:
        self.root = Path(root).resolve()

    def _inside(self, raw: str) -> str | None:
        if raw.startswith("~") or "$" in raw or "\x00" in raw:
            return f"path cannot be resolved reliably: {raw!r}"
        candidate = Path(raw) if os.path.isabs(raw) else self.root / raw
        try:
            resolved = candidate.resolve()
        except (OSError, RuntimeError):
            return f"path cannot be resolved: {raw!r}"
        if resolved != self.root and not resolved.is_relative_to(self.root):
            return f"path is outside the review workspace: {raw}"
        return None

    @staticmethod
    def _pattern_problem(pattern: Any, what: str) -> str | None:
        if not isinstance(pattern, str) or not pattern:
            return f"{what} must be a non-empty string"
        if pattern.startswith(("/", "~")) or ".." in pattern or "{/" in pattern or ",/" in pattern \
                or not _GLOB_SAFE.match(pattern):
            return f"{what} could reach outside the review workspace: {pattern!r}"
        return None

    def check(self, tool_name: str, tool_input: dict[str, Any]) -> str | None:
        """None if the call only touches the workspace, else the reason to deny it."""
        allowed = TOOL_INPUT_KEYS.get(tool_name)
        if allowed is None:
            return None  # not a read tool: the policy decides (and denies)
        if not isinstance(tool_input, dict):
            return "tool input is not an object"
        unknown = sorted(set(tool_input) - allowed)
        if unknown:
            return f"unknown {tool_name} parameter(s) {unknown}: targets cannot be determined, denied"
        for key in PATH_KEYS:
            if key in tool_input:
                value = tool_input[key]
                if not isinstance(value, str) or not value:
                    return f"{key} must be a non-empty string"
                if problem := self._inside(value):
                    return problem
        if tool_name == "Read" and "file_path" not in tool_input:
            return "Read without file_path"
        if tool_name == "Glob":
            return self._pattern_problem(tool_input.get("pattern"), "glob pattern")
        if tool_name == "Grep" and "glob" in tool_input:
            return self._pattern_problem(tool_input["glob"], "grep glob filter")
        return None
