"""Run the CI quality gate locally, the way .github/workflows/quality-gate.yml does.

    python scripts/run_quality_gate_locally.py --head my-branch             # base: main
    python scripts/run_quality_gate_locally.py --base main --head HEAD --install

Both revisions must be COMMITTED. Two temporary worktrees are created outside
the repository: the TRUSTED engine (base) and the CHANGE (head). Gates D, E and
the integrity check run from the trusted copy; the test suite runs in the
change; gates B, C and the final decision run from the trusted copy again.
Reports go to var/ci-local/<head>/ (git-ignored).

Differences from GitHub Actions (this is a preview, not the real check):
* Without --install, Gate A reuses the current interpreter instead of a fresh
  hash-checked install (``pip check`` still runs). With --install a new venv
  is created and requirements.txt is installed exactly like CI.
* It runs on your OS and Python; CI runs ubuntu-24.04 with Python 3.12.
* Only the GitHub check `quality-gate` on the pull request counts for merging.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _git(*args: str, cwd: Path = ROOT) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL).stdout.strip()


def _run(cmd: list[str], cwd: Path) -> int:
    print("$ " + " ".join(cmd[:6]) + (" ..." if len(cmd) > 6 else ""), flush=True)
    return subprocess.run(cmd, cwd=cwd, stdin=subprocess.DEVNULL).returncode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", default="main")
    parser.add_argument("--head", required=True)
    parser.add_argument("--install", action="store_true", help="fresh venv + hash-checked install, like CI")
    parser.add_argument("--out", help="report directory (default var/ci-local/<head>)")
    args = parser.parse_args(argv)

    for ref in (args.base, args.head):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,199}", ref) or ".." in ref:
            parser.error(f"refused ref name: {ref!r}")
    base = _git("rev-parse", "--verify", "--end-of-options", f"{args.base}^{{commit}}")
    head = _git("rev-parse", "--verify", "--end-of-options", f"{args.head}^{{commit}}")
    out = Path(args.out or ROOT / "var" / "ci-local" / re.sub(r"[^A-Za-z0-9._-]", "_", args.head)).resolve()
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)

    tmp = Path(tempfile.mkdtemp(prefix="opsdesk-ci-"))
    trusted, change = tmp / "trusted", tmp / "change"
    try:
        has_engine = subprocess.run(["git", "cat-file", "-e", f"{base}:scripts/quality_gate.py"], cwd=ROOT,
                                    capture_output=True).returncode == 0
        _git("worktree", "add", "--detach", "--quiet", str(trusted), base if has_engine else head)
        _git("worktree", "add", "--detach", "--quiet", str(change), head)
        engine = [sys.executable, "-I", str(trusted / "scripts" / "quality_gate.py")]
        common = ["--repo", str(change), "--base", base, "--head", head, "--out", str(out)]

        _run([*engine, "secrets", *common], tmp)
        deps_exit = _run([*engine, "deps", *common], tmp)
        _run([*engine, "integrity", *common], tmp)

        if deps_exit == 0:
            python = sys.executable
            install_exit = 0
            if args.install:
                _run([sys.executable, "-m", "venv", str(tmp / "venv")], tmp)
                python = str(tmp / "venv" / ("Scripts" if sys.platform == "win32" else "bin") / "python")
                install_exit = _run([python, "-m", "pip", "install", "--quiet", "--require-hashes",
                                     "--only-binary=:all:", "-r", "requirements.txt"], change)
            check_exit = _run([python, "-m", "pip", "check"], change)
            _run([python, "-I", str(trusted / "scripts" / "quality_gate.py"), "environment", "--requirements",
                  str(change / "requirements.txt"), "--install-exit", str(install_exit),
                  "--pip-check-exit", str(check_exit), "--out", str(out)], tmp)
            run_exit = _run([python, "scripts/verify_start_state.py", "--expect", "progress", "--json",
                             str(out / "test-results.json")], change)
            _run([*engine, "tests", "--results", str(out / "test-results.json"), "--run-exit", str(run_exit),
                  "--out", str(out)], tmp)
        else:
            print("Dependency gate blocked: nothing is installed and the tests are not run (as in CI).")
        code = _run([*engine, "decide", "--reports", str(out), "--require-integrity"], tmp)
        decision = json.loads((out / "decision.json").read_text())["decision"]
        print(f"\nLocal preview: {decision}  (reports: {out})")
        if not has_engine:
            print("Note: the base revision has no gate engine; the change's own copy was used.")
        return code
    finally:
        for worktree in (trusted, change):
            subprocess.run(["git", "worktree", "remove", "--force", str(worktree)], cwd=ROOT, capture_output=True)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
