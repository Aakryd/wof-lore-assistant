"""Cross-platform GitHub sync helper for switching between computers.

Usage from project root (Windows, macOS, or Linux):
    python -m wof_assistant.sync status
    python -m wof_assistant.sync push -m "checkpoint before switching PCs"
    python -m wof_assistant.sync pull
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from wof_assistant.config import find_project_root

_ALLOWED_ENV_TEMPLATES = frozenset({".env.example", ".env.sample", ".env.template"})
_FORBIDDEN_SUFFIXES = (
    ".db",
    ".db-journal",
    ".db-wal",
    ".db-shm",
    ".sqlite",
    ".sqlite3",
    ".sqlite-wal",
    ".sqlite-shm",
    ".pem",
    ".key",
    ".pfx",
    ".p12",
)
_FORBIDDEN_PARTS = frozenset({".venv", "venv"})


def resolve_git_executable() -> str:
    """Find `git` on PATH, falling back to standard Windows install paths."""
    found = shutil.which("git")
    if found:
        return found

    windows_candidates = (
        Path(r"C:\Program Files\Git\cmd\git.exe"),
        Path(r"C:\Program Files (x86)\Git\cmd\git.exe"),
    )
    for candidate in windows_candidates:
        if candidate.is_file():
            return str(candidate)

    raise FileNotFoundError(
        "Could not find `git` executable. Install Git or add it to PATH."
    )


def find_forbidden_staged_files(staged_paths: Sequence[str]) -> list[str]:
    """Return any staged file paths that must NEVER be pushed to GitHub."""
    violations: list[str] = []
    for raw in staged_paths:
        norm = raw.replace("\\", "/").strip("/")
        p = Path(norm)
        name_lower = p.name.lower()
        parts_lower = {part.lower() for part in p.parts}

        is_secret_env = name_lower == ".env" or (
            name_lower.startswith(".env.") and name_lower not in _ALLOWED_ENV_TEMPLATES
        )
        is_secret_json = name_lower.endswith(".json") and (
            "service-account" in name_lower or "credentials" in name_lower
        )
        if (
            is_secret_env
            or is_secret_json
            or name_lower.endswith(_FORBIDDEN_SUFFIXES)
            or any(part in _FORBIDDEN_PARTS for part in parts_lower)
        ):
            violations.append(raw)
    return violations


def _run_git(
    repo_root: Path,
    args: Sequence[str],
    *,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    git_bin = resolve_git_executable()
    return subprocess.run(
        [git_bin, "-C", str(repo_root), *args],
        text=True,
        capture_output=True,
        check=check,
    )


def _run_pytest(repo_root: Path) -> int:
    print("Running pytest verification...")
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q"],
        cwd=str(repo_root),
    )
    return proc.returncode


def cmd_status(repo_root: Path) -> int:
    branch = _run_git(repo_root, ["status", "-sb"]).stdout.strip()
    print(branch)
    env_exists = (repo_root / ".env").is_file()
    print(f"Local .env configured: {'yes' if env_exists else 'NO (copy .env.example to .env)'}")
    return 0


def cmd_push(
    repo_root: Path,
    *,
    message: str | None = None,
    remote: str = "origin",
    branch: str = "main",
    skip_tests: bool = False,
) -> int:
    if not skip_tests:
        if _run_pytest(repo_root) != 0:
            print("Aborting sync push: pytest failed (fix tests or pass --skip-tests).")
            return 1

    _run_git(repo_root, ["add", "-A"])
    staged_out = _run_git(repo_root, ["diff", "--cached", "--name-only"]).stdout
    staged_files = [line.strip() for line in staged_out.splitlines() if line.strip()]

    forbidden = find_forbidden_staged_files(staged_files)
    if forbidden:
        _run_git(repo_root, ["reset"])
        print(f"SECURITY BLOCK: Refusing to commit forbidden path(s): {forbidden}")
        return 2

    if staged_files:
        commit_msg = message or f"chore: multi-PC sync checkpoint ({datetime.now():%Y-%m-%d %H:%M})"
        commit_res = _run_git(repo_root, ["commit", "-m", commit_msg])
        print(commit_res.stdout.strip())
    else:
        print("Working tree already clean—checking if commits need pushing...")

    print(f"Pushing {branch} to {remote}...")
    push_res = _run_git(repo_root, ["push", remote, branch], check=False)
    if push_res.returncode != 0:
        print(push_res.stderr.strip() or push_res.stdout.strip())
        return push_res.returncode

    print(push_res.stderr.strip() or push_res.stdout.strip() or "Up to date with remote.")
    print("Sync push complete! Ready to switch computers.")
    return 0


def cmd_pull(
    repo_root: Path,
    *,
    remote: str = "origin",
    branch: str = "main",
    skip_tests: bool = False,
) -> int:
    print(f"Pulling latest {branch} from {remote}...")
    pull_res = _run_git(repo_root, ["pull", "--ff-only", remote, branch], check=False)
    if pull_res.returncode != 0:
        print(pull_res.stderr.strip() or pull_res.stdout.strip())
        return pull_res.returncode

    print(pull_res.stdout.strip() or "Already up to date.")

    if not (repo_root / ".env").is_file():
        print(
            "\n[Reminder] No local `.env` file found on this machine yet.\n"
            "Copy `.env.example` to `.env` and set `GEMINI_API_KEY` for live Gemini RAG."
        )

    if not skip_tests:
        return _run_pytest(repo_root)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="wof-sync",
        description="Sync the Wings of Fire Lore Assistant cleanly across computers.",
    )
    sub = parser.add_subparsers(dest="action", required=True)

    sub.add_parser("status", help="Show Git sync status and local .env check")

    p_push = sub.add_parser("push", help="Run tests, stage safe changes, commit, and push")
    p_push.add_argument("-m", "--message", default=None, help="Custom Git commit message")
    p_push.add_argument("--remote", default="origin", help="Git remote name (default: origin)")
    p_push.add_argument("--branch", default="main", help="Git branch name (default: main)")
    p_push.add_argument("--skip-tests", action="store_true", help="Skip running pytest first")

    p_pull = sub.add_parser("pull", help="Fast-forward pull from GitHub and run pytest")
    p_pull.add_argument("--remote", default="origin", help="Git remote name (default: origin)")
    p_pull.add_argument("--branch", default="main", help="Git branch name (default: main)")
    p_pull.add_argument("--skip-tests", action="store_true", help="Skip running pytest after pull")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    repo_root = find_project_root()

    if args.action == "status":
        return cmd_status(repo_root)
    if args.action == "push":
        return cmd_push(
            repo_root,
            message=args.message,
            remote=args.remote,
            branch=args.branch,
            skip_tests=args.skip_tests,
        )
    if args.action == "pull":
        return cmd_pull(
            repo_root,
            remote=args.remote,
            branch=args.branch,
            skip_tests=args.skip_tests,
        )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
