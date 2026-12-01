"""Read-only Git inspection with fixed argument vectors."""
from __future__ import annotations

import subprocess
from pathlib import Path

from app.core.security import redact, repository_path


def _git(repo: Path, git_executable: str, *args: str) -> str:
    result = subprocess.run(
        [git_executable, "--no-optional-locks", "-c", "core.fsmonitor=false", "-C", str(repo), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15, shell=False, check=False,
    )
    if result.returncode:
        raise RuntimeError(redact(result.stderr.strip() or "Git command failed"))
    return redact(result.stdout.strip())


def repository_root(path: str, workspace: str, git_executable: str = "git") -> Path:
    repo = repository_path(path, workspace)
    if _git(repo, git_executable, "rev-parse", "--show-prefix"):
        raise ValueError("Choose the repository root inside the configured workspace")
    return repo


def inspect_repository(path: str, workspace: str, git_executable: str = "git") -> dict[str, str]:
    repo = repository_root(path, workspace, git_executable)
    return {
        "branch": _git(repo, git_executable, "branch", "--show-current"),
        "commit": _git(repo, git_executable, "rev-parse", "HEAD"),
        "status": _git(repo, git_executable, "status", "--short"),
        "recent": _git(repo, git_executable, "log", "-5", "--oneline"),
        "diff_stat": _git(repo, git_executable, "diff", "--no-ext-diff", "--no-textconv", "--stat"),
        "diff": _git(repo, git_executable, "diff", "--no-ext-diff", "--no-textconv", "--"),
    }

