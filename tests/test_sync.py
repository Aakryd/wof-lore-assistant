"""Tests for the multi-PC Git sync safety guards and push/pull orchestration."""

from __future__ import annotations

import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest

import wof_assistant.sync as sync_mod
from wof_assistant.sync import (
    cmd_pull,
    cmd_push,
    find_forbidden_staged_files,
    resolve_git_executable,
)


def test_forbidden_staged_file_guard_blocks_secrets_and_dbs() -> None:
    staged = [
        "src/wof_assistant/rag.py",
        "MISTAKES.md",
        "DEBUGGING.txt",
        ".env",
        "data/wof_lore.db",
        ".venv/pyvenv.cfg",
    ]
    blocked = find_forbidden_staged_files(staged)
    assert blocked == [".env", "data/wof_lore.db", ".venv/pyvenv.cfg"]


def test_cmd_push_commits_safe_files_and_pushes_to_remote(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorded_git_calls: list[tuple[str, ...]] = []

    def fake_run_git(
        repo_root: Path,
        args: Sequence[str],
        *,
        check: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        recorded_git_calls.append(tuple(args))
        if tuple(args) == ("diff", "--cached", "--name-only"):
            stdout = "MISTAKES.md\nDEBUGGING.txt\nsrc/wof_assistant/rag.py\n"
        elif args[0] == "commit":
            stdout = "[main abc1234] handoff to laptop\n"
        else:
            stdout = ""
        return subprocess.CompletedProcess(args=list(args), returncode=0, stdout=stdout, stderr="")

    monkeypatch.setattr(sync_mod, "_run_git", fake_run_git)
    monkeypatch.setattr(sync_mod, "_run_pytest", lambda _root: 0)

    rc = cmd_push(tmp_path, message="handoff to laptop")
    assert rc == 0
    assert recorded_git_calls == [
        ("add", "-A"),
        ("diff", "--cached", "--name-only"),
        ("commit", "-m", "handoff to laptop"),
        ("push", "origin", "main"),
    ]


def test_cmd_pull_warns_when_env_missing_and_runs_pytest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    recorded_git_calls: list[tuple[str, ...]] = []

    def fake_run_git(
        repo_root: Path,
        args: Sequence[str],
        *,
        check: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        recorded_git_calls.append(tuple(args))
        return subprocess.CompletedProcess(
            args=list(args), returncode=0, stdout="Fast-forward\n", stderr=""
        )

    pytest_called = False

    def fake_pytest(_root: Path) -> int:
        nonlocal pytest_called
        pytest_called = True
        return 0

    monkeypatch.setattr(sync_mod, "_run_git", fake_run_git)
    monkeypatch.setattr(sync_mod, "_run_pytest", fake_pytest)

    rc = cmd_pull(tmp_path)
    out = capsys.readouterr().out

    assert rc == 0
    assert pytest_called is True
    assert recorded_git_calls == [("pull", "--ff-only", "origin", "main")]
    assert "No local `.env` file found" in out


def test_sync_push_aborts_and_unstages_if_secret_env_is_staged(tmp_path: Path) -> None:
    git_bin = resolve_git_executable()
    repo = tmp_path / "unsafe_repo"
    repo.mkdir()
    subprocess.run([git_bin, "init", "-b", "main", str(repo)], check=True)
    for key, val in (("user.name", "Test Dragon"), ("user.email", "dragon@example.com")):
        subprocess.run([git_bin, "-C", str(repo), "config", key, val], check=True)

    # No .gitignore here -> .env would get staged by `git add -A`, triggering the hard block!
    (repo / ".env").write_text("GEMINI_API_KEY=top_secret\n", encoding="utf-8")
    rc = cmd_push(repo, message="should block", skip_tests=True)
    assert rc == 2
