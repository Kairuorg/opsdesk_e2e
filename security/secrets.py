"""Deterministic secret scanning and redaction.

* ``scan_text`` / ``scan_paths`` / ``scan_diff`` find secrets using the rules
  in security/policies.py.
* A finding never carries the secret value. It carries the rule, location,
  a short SHA-256 fingerprint (to correlate findings) and a redacted excerpt.
* ``redact`` replaces every match with ``[REDACTED:<rule>:<fingerprint>]``.
  The MCP server uses it so secrets in logs never reach an agent.
"""

from __future__ import annotations

import fnmatch
import hashlib
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from security.policies import (
    NON_SECRET_NAME,
    PLACEHOLDER_VALUE,
    SCAN_EXCLUDED_DIRS,
    SECRET_ALLOWLIST,
    SECRET_RULES,
    AllowlistEntry,
    SecretRule,
)

PASS = "PASS"
BLOCK = "BLOCK"
_MAX_FILE_BYTES = 2_000_000


def fingerprint(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:12]


@dataclass(frozen=True)
class SecretFinding:
    rule_id: str
    description: str
    path: str
    line: int
    column: int
    fingerprint: str
    excerpt: str  # the line with every secret redacted, truncated
    remediation: str
    allowlisted: bool = False
    allowlist_reason: str = ""

    def to_dict(self) -> dict:
        return dict(self.__dict__)


@dataclass
class SecretScanResult:
    findings: list[SecretFinding] = field(default_factory=list)
    scanned: int = 0  # files (or diff files) scanned
    unreadable: list[str] = field(default_factory=list)  # could not be read (permissions, sandbox): NOT scanned

    @property
    def blocking(self) -> list[SecretFinding]:
        return [f for f in self.findings if not f.allowlisted]

    @property
    def allowlisted(self) -> list[SecretFinding]:
        return [f for f in self.findings if f.allowlisted]

    @property
    def decision(self) -> str:
        return BLOCK if self.blocking else PASS


# --------------------------------------------------------------------------- #
# Matching
# --------------------------------------------------------------------------- #


def _secret_matches(rule: SecretRule, text: str) -> Iterable[tuple[re.Match[str], str]]:
    for match in rule.pattern.finditer(text):
        value = match.group(rule.secret_group)
        if rule.id == "credential-assignment":
            if PLACEHOLDER_VALUE.match(value) or NON_SECRET_NAME.search(match.group("name")):
                continue
        yield match, value


def _spans(text: str, rules: Iterable[SecretRule]) -> list[tuple[int, int, SecretRule, str]]:
    """Non-overlapping secret spans, earliest and longest first."""
    spans = []
    for rule in rules:
        for match, value in _secret_matches(rule, text):
            start, end = match.span(rule.secret_group)
            spans.append((start, end, rule, value))
    spans.sort(key=lambda s: (s[0], -(s[1] - s[0])))
    result: list[tuple[int, int, SecretRule, str]] = []
    last_end = -1
    for span in spans:
        if span[0] >= last_end:
            result.append(span)
            last_end = span[1]
    return result


def redact(text: str, rules: Iterable[SecretRule] = SECRET_RULES) -> tuple[str, int]:
    """Replace every secret with a redaction marker. Returns (text, count)."""
    spans = _spans(text, rules)
    if not spans:
        return text, 0
    out, cursor = [], 0
    for start, end, rule, value in spans:
        out.append(text[cursor:start])
        out.append(f"[REDACTED:{rule.id}:{fingerprint(value)}]")
        cursor = end
    out.append(text[cursor:])
    return "".join(out), len(spans)


def scan_text(text: str, path: str, *, line_offset: int = 0, rules: Iterable[SecretRule] = SECRET_RULES,
              line_numbers: list[int] | None = None) -> list[SecretFinding]:
    """Scan text line by line. ``line_numbers`` maps line index -> real line number (diff mode)."""
    rules = tuple(rules)
    findings = []
    for index, line in enumerate(text.splitlines()):
        spans = _spans(line, rules)
        if not spans:
            continue
        excerpt = redact(line, rules)[0].strip()
        if len(excerpt) > 160:
            excerpt = excerpt[:157] + "..."
        number = line_numbers[index] if line_numbers else index + 1 + line_offset
        for start, _end, rule, value in spans:
            findings.append(
                SecretFinding(
                    rule_id=rule.id,
                    description=rule.description,
                    path=path,
                    line=number,
                    column=start + 1,
                    fingerprint=fingerprint(value),
                    excerpt=excerpt,
                    remediation=rule.remediation,
                )
            )
    return findings


def apply_allowlist(findings: list[SecretFinding], allowlist: Iterable[AllowlistEntry] = SECRET_ALLOWLIST) -> list[SecretFinding]:
    """Mark documented synthetic findings as allowlisted: pinned fingerprint(s), up to ``max_matches`` each."""
    entries = {(e.path, e.rule_id): e for e in allowlist}
    seen: Counter[tuple[str, str]] = Counter()
    result = []
    for finding in findings:
        key = (finding.path, finding.rule_id)
        entry = entries.get(key)
        if entry is not None and (not entry.fingerprints or finding.fingerprint in entry.fingerprints):
            seen[key] += 1
            if seen[key] <= entry.max_matches:
                finding = SecretFinding(**{**finding.to_dict(), "allowlisted": True, "allowlist_reason": entry.reason})
        result.append(finding)
    return result


# --------------------------------------------------------------------------- #
# Inputs: files and unified diffs
# --------------------------------------------------------------------------- #


def _iter_files(paths: Iterable[Path], root: Path, unreadable: list[Path]) -> Iterable[Path]:
    for path in paths:
        candidates = sorted(path.rglob("*")) if path.is_dir() else [path]
        for child in candidates:
            rel_parts = child.relative_to(root).parts if child.is_relative_to(root) else child.parts
            if SCAN_EXCLUDED_DIRS.intersection(rel_parts):
                continue
            try:
                if child.is_file():
                    yield child
            except OSError:  # e.g. the Claude Code sandbox denies even stat() on .env
                unreadable.append(child)


class _Unreadable(Exception):
    pass


def _read_text(path: Path) -> str | None:
    """File text, None for binary/oversized files, _Unreadable if it cannot be read at all."""
    try:
        if path.stat().st_size > _MAX_FILE_BYTES:
            return None
        data = path.read_bytes()
    except OSError as exc:
        raise _Unreadable(str(exc)) from None
    if b"\x00" in data[:4096]:
        return None  # binary
    return data.decode("utf-8", errors="replace")


def scan_paths(paths: Iterable[str | Path], root: str | Path = ".", *, use_allowlist: bool = True) -> SecretScanResult:
    root = Path(root).resolve()
    result = SecretScanResult()
    findings: list[SecretFinding] = []
    unreadable: list[Path] = []

    def rel(file: Path) -> str:
        return file.relative_to(root).as_posix() if file.is_relative_to(root) else file.as_posix()

    for file in _iter_files((Path(p).resolve() for p in paths), root, unreadable):
        try:
            text = _read_text(file)
        except _Unreadable:
            unreadable.append(file)
            continue
        if text is None:
            continue
        result.scanned += 1
        findings.extend(scan_text(text, rel(file)))
    result.unreadable = sorted(rel(f) for f in unreadable)
    result.findings = apply_allowlist(findings) if use_allowlist else findings
    return result


_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


def added_lines_by_file(diff_text: str) -> dict[str, list[tuple[int, str]]]:
    """Parse a unified diff and return {new_path: [(line_number, added_line), ...]}."""
    files: dict[str, list[tuple[int, str]]] = {}
    current: str | None = None
    new_line = 0
    for raw in diff_text.splitlines():
        if raw.startswith("+++ "):
            target = raw[4:].split("\t", 1)[0].strip()
            current = None if target == "/dev/null" else (target[2:] if target.startswith("b/") else target)
            if current is not None:
                files.setdefault(current, [])
            continue
        if raw.startswith("--- ") or raw.startswith("diff ") or raw.startswith("index "):
            continue
        hunk = _HUNK.match(raw)
        if hunk:
            new_line = int(hunk.group(1))
            continue
        if current is None:
            continue
        if raw.startswith("+"):
            files[current].append((new_line, raw[1:]))
            new_line += 1
        elif raw.startswith(" "):
            new_line += 1
    return files


def scan_diff(diff_text: str, *, use_allowlist: bool = True) -> SecretScanResult:
    """Scan only the lines a change ADDS. Removing a secret never blocks."""
    result = SecretScanResult()
    findings: list[SecretFinding] = []
    for path, lines in added_lines_by_file(diff_text).items():
        result.scanned += 1
        if not lines:
            continue
        text = "\n".join(line for _, line in lines)
        findings.extend(scan_text(text, path, line_numbers=[n for n, _ in lines]))
    result.findings = apply_allowlist(findings) if use_allowlist else findings
    return result


def matches_glob(path: str, pattern: str) -> bool:
    """gitignore-like matching used for protected paths (``**`` spans directories)."""
    if pattern.endswith("/**"):
        prefix = pattern[:-3]
        return path == prefix or path.startswith(prefix + "/")
    return fnmatch.fnmatchcase(path, pattern)
