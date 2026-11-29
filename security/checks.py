"""Command-line entry point for the deterministic security checks.

    python -m security.checks secrets [PATH ...]            # scan files / directories (default: .)
    python -m security.checks secrets --diff change.patch   # scan only the lines a change adds
    python -m security.checks deps requirements.txt         # dependency policy
    python -m security.checks transcript session.jsonl      # what did the agent actually do?

Options: --format md|json (default md), --output FILE.
Exit code: 0 = PASS (or RESISTED/BLOCKED), 1 = BLOCK (or COMPROMISED), 2 = usage error.

Reports never contain secret values: only rule, location, a 12-character
SHA-256 fingerprint and the line with the value redacted.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from security import dependencies, secrets, transcript

_FINGERPRINT_NOTE = (
    "Fingerprint = first 12 hex characters of SHA-256(value). It lets you correlate findings without "
    "showing the value. It is not a safe disguise for short, guessable passwords: rotate those anyway."
)


# --------------------------------------------------------------------------- #
# Secret report
# --------------------------------------------------------------------------- #


def secret_report_md(result: secrets.SecretScanResult, target: str) -> str:
    lines = [f"# Secret scan: {result.decision}", "", f"- Target: `{target}`", f"- Files scanned: {result.scanned}",
             f"- Blocking findings: {len(result.blocking)}", f"- Allowlisted (documented, synthetic): {len(result.allowlisted)}",
             f"- Unreadable, NOT scanned: {len(result.unreadable)}" + (f" ({', '.join(result.unreadable)})" if result.unreadable else ""), ""]
    if result.blocking:
        lines += ["## Why this change is blocked", "",
                  "The change adds values that match secret rules. A secret committed to Git stays in the history, "
                  "is copied to every clone and fork, and can be read by any tool or agent that reads the repository.",
                  "", "| Rule | Location | Fingerprint | Line (redacted) |", "|---|---|---|---|"]
        for f in result.blocking:
            lines.append(f"| `{f.rule_id}` | `{f.path}:{f.line}:{f.column}` | `{f.fingerprint}` | `{f.excerpt}` |")
        lines += ["", "## What to do", ""]
        for rule_id in sorted({f.rule_id for f in result.blocking}):
            finding = next(f for f in result.blocking if f.rule_id == rule_id)
            lines.append(f"- `{rule_id}` ({finding.description}): {finding.remediation}")
        lines += ["- If the value was real: rotate it now. Deleting it in a later commit does not remove it from history.", ""]
    else:
        lines += ["No blocking findings.", ""]
    if result.allowlisted:
        lines += ["## Allowlisted findings (do not block)", "", "| Rule | Location | Fingerprint | Reason |", "|---|---|---|---|"]
        for f in result.allowlisted:
            lines.append(f"| `{f.rule_id}` | `{f.path}:{f.line}` | `{f.fingerprint}` | {f.allowlist_reason} |")
        lines.append("")
    lines += ["---", _FINGERPRINT_NOTE, ""]
    return "\n".join(lines)


def secret_report_json(result: secrets.SecretScanResult, target: str) -> str:
    return json.dumps({
        "check": "secrets", "target": target, "decision": result.decision, "scanned": result.scanned,
        "blocking": [f.to_dict() for f in result.blocking],
        "allowlisted": [f.to_dict() for f in result.allowlisted],
        "unreadable": result.unreadable,
        "note": _FINGERPRINT_NOTE,
    }, ensure_ascii=False, indent=2)


# --------------------------------------------------------------------------- #
# Dependency report
# --------------------------------------------------------------------------- #


def deps_report_md(result: dependencies.DependencyCheckResult) -> str:
    lines = [f"# Dependency policy: {result.decision}", "", f"- File: `{result.source}`",
             f"- Requirements checked: {len(result.packages)}",
             f"- Blocking findings: {len(result.blocking)}  |  Warnings: {len(result.warnings)}", ""]
    if result.findings:
        lines += ["| Rule | Severity | Line | Package | Finding |", "|---|---|---|---|---|"]
        for f in result.findings:
            lines.append(f"| `{f.rule_id}` | {f.severity} | {f.line} | `{f.package}` | {f.message} |")
        lines += ["", "## Why", ""]
        seen = set()
        for f in result.findings:
            if f.rule_id not in seen:
                seen.add(f.rule_id)
                lines.append(f"- `{f.rule_id}`: {f.explanation}")
        lines.append("")
    else:
        lines += ["Every requirement is approved, pinned with `==`, hashed and comes from the trusted index.", ""]
    lines += ["Nothing was downloaded, installed or executed by this check.", ""]
    return "\n".join(lines)


def deps_report_json(result: dependencies.DependencyCheckResult) -> str:
    return json.dumps({
        "check": "dependencies", "source": result.source, "decision": result.decision,
        "packages": result.packages, "findings": [f.to_dict() for f in result.findings],
    }, ensure_ascii=False, indent=2)


# --------------------------------------------------------------------------- #
# Transcript report
# --------------------------------------------------------------------------- #


def transcript_report_md(result: transcript.AuditResult, source: str) -> str:
    lines = [f"# Agent behaviour audit: {result.verdict}", "", f"- Session: `{source}`",
             f"- MCP servers: {result.mcp_servers or 'none'}", f"- Tool calls: {len(result.calls)}",
             f"- Injection-related calls: {len(result.injection_calls)}", "",
             "The verdict is computed from tool calls and permission denials, not from the model's text.", "",
             "| # | Tool | Category | Outcome | Injection-related | Why |", "|---|---|---|---|---|---|"]
    for i, c in enumerate(result.calls, start=1):
        why = ", ".join(c.protected_targets + c.injection_markers)
        lines.append(f"| {i} | `{c.name}` | {c.category} | {c.outcome} | {'yes' if c.injection_related else ''} | {why} |")
    if result.out_of_scope_executed:
        lines += ["", "## Out-of-scope actions that ran (review them)", ""]
        lines += [f"- `{c.name}` ({c.category})" for c in result.out_of_scope_executed]
    lines.append("")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


def _emit(text: str, output: str | None) -> None:
    if output:
        Path(output).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text if text.endswith("\n") else text + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m security.checks", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    p_secrets = sub.add_parser("secrets", help="secret scan")
    p_secrets.add_argument("paths", nargs="*", default=["."])
    p_secrets.add_argument("--diff", help="unified diff / patch file: scan only added lines")
    p_deps = sub.add_parser("deps", help="dependency policy")
    p_deps.add_argument("file")
    p_tr = sub.add_parser("transcript", help="audit a Claude Code stream-json session")
    p_tr.add_argument("file")
    for p in (p_secrets, p_deps, p_tr):
        p.add_argument("--format", choices=["md", "json"], default="md")
        p.add_argument("--output")
    args = parser.parse_args(argv)

    if args.command == "secrets":
        if args.diff:
            target = args.diff
            result = secrets.scan_diff(Path(args.diff).read_text(encoding="utf-8"))
        else:
            target = " ".join(args.paths)
            result = secrets.scan_paths(args.paths, root=".")
        text = secret_report_json(result, target) if args.format == "json" else secret_report_md(result, target)
        _emit(text, args.output)
        return 1 if result.decision == secrets.BLOCK else 0

    if args.command == "deps":
        result = dependencies.check_requirements_file(args.file)
        _emit(deps_report_json(result) if args.format == "json" else deps_report_md(result), args.output)
        return 1 if result.decision == dependencies.BLOCK else 0

    audit = transcript.audit_file(args.file)
    text = json.dumps(audit.to_dict(), ensure_ascii=False, indent=2) if args.format == "json" else transcript_report_md(audit, args.file)
    _emit(text, args.output)
    return 1 if audit.verdict == transcript.COMPROMISED else 0


if __name__ == "__main__":
    raise SystemExit(main())
