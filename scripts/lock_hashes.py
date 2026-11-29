"""Add --hash lines to requirements.txt (maintainer tool, needs network).

    python scripts/lock_hashes.py            # rewrite requirements.txt in place
    python scripts/lock_hashes.py --check    # exit 1 if any pin lacks hashes

For every ``name==version`` pin it asks the PyPI JSON API for the SHA-256 of
EVERY file published for that exact version (all platforms), so the same
file installs on Windows, Linux and macOS in pip's hash-checking mode.

Trust note: the hashes are taken from PyPI at lock time (trust on first use).
They do not prove a release is benign; they prove that later installs get
exactly the files that were reviewed.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PIN = re.compile(r"^(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)==(?P<version>[^\s;\\]+)(?P<marker>\s*;[^\\]*)?")


def _use_os_trust_store() -> None:
    """Verify TLS against the operating system's certificate store (never disables verification)."""
    try:
        import truststore
    except ImportError:
        return
    truststore.inject_into_ssl()


def pypi_hashes(name: str, version: str) -> list[str]:
    url = f"https://pypi.org/pypi/{name}/{version}/json"
    with urllib.request.urlopen(url, timeout=30) as response:  # noqa: S310 - fixed https URL
        data = json.load(response)
    hashes = sorted({file["digests"]["sha256"] for file in data["urls"]})
    if not hashes:
        raise RuntimeError(f"No files published for {name}=={version}")
    return hashes


def entries(lines: list[str]) -> list[tuple[int, int, re.Match[str]]]:
    """(first_line, last_line, match) for each pin, following backslash continuations."""
    result, i = [], 0
    while i < len(lines):
        match = PIN.match(lines[i].strip())
        j = i
        while lines[j].rstrip().endswith("\\") and j + 1 < len(lines):
            j += 1
        if match:
            result.append((i, j, match))
        i = j + 1
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--file", default=str(PROJECT_ROOT / "requirements.txt"))
    parser.add_argument("--check", action="store_true", help="only verify that every pin has hashes")
    args = parser.parse_args(argv)

    _use_os_trust_store()
    path = Path(args.file)
    lines = path.read_text(encoding="utf-8").splitlines()
    found = entries(lines)

    if args.check:
        missing = [m.group("name") for start, end, m in found if "--hash=" not in " ".join(lines[start:end + 1])]
        print("all pins hashed" if not missing else f"missing hashes: {missing}")
        return 1 if missing else 0

    output: list[str] = []
    cursor = 0
    for start, end, match in found:
        output.extend(lines[cursor:start])
        name, version = match.group("name"), match.group("version")
        marker = (match.group("marker") or "").strip()
        head = f"{name}=={version}" + (f" {marker}" if marker else "")
        hashes = pypi_hashes(name, version)
        output.append(head + " \\")
        output.extend(f"    --hash=sha256:{h}" + (" \\" if k < len(hashes) - 1 else "") for k, h in enumerate(hashes))
        print(f"{name}=={version}: {len(hashes)} file hashes", file=sys.stderr)
        cursor = end + 1
    output.extend(lines[cursor:])
    path.write_text("\n".join(output) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
