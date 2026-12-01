from __future__ import annotations

from pathlib import Path
import sys
import threading
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.core.security import redact, repository_path
from app.integrations.codex_adapter import run_process, run_readonly


def test_repository_path_blocks_traversal(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    repository = workspace / "repo"
    repository.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    assert repository_path(str(repository), str(workspace)) == repository.resolve()
    with pytest.raises(ValueError):
        repository_path(str(outside), str(workspace))


def test_redaction(monkeypatch):
    monkeypatch.setenv("AI_AGENT_ROOM_DB_PASSWORD", "a-very-secret-password")
    assert "a-very-secret-password" not in redact("a-very-secret-password password=hello")
    assert "hello" not in redact("password=hello")


def test_codex_run_uses_read_only_sandbox(tmp_path):
    repository = tmp_path / "repo"
    repository.mkdir()
    calls = []

    def fake_run(args, **kwargs):
        calls.append((args, kwargs))
        return SimpleNamespace(returncode=0, stdout="Analysis", stderr="")

    with patch("app.integrations.codex_adapter.probe", return_value=(True, "version")), patch("app.integrations.codex_adapter.repository_root", return_value=repository.resolve()), patch("app.integrations.codex_adapter.shutil.which", return_value="codex"), patch("app.integrations.codex_adapter.run_process", side_effect=lambda command, prompt, timeout, cancel: fake_run(command, shell=False)):
        assert run_readonly("Inspect", str(repository), str(tmp_path)) == "Analysis"
    assert calls[0][0][2:4] == ["--sandbox", "read-only"]
    assert calls[0][1]["shell"] is False


def test_codex_analysis_uses_configured_git_for_repository_validation(tmp_path):
    result = SimpleNamespace(returncode=0, stdout="Analysis", stderr="")
    with patch("app.integrations.git_service._git", return_value="") as git, \
            patch("app.integrations.codex_adapter.probe", return_value=(True, "version")), \
            patch("app.integrations.codex_adapter.run_process", return_value=result):
        assert run_readonly("Inspect", str(tmp_path), str(tmp_path), git_executable="configured-git") == "Analysis"
    git.assert_called_once_with(tmp_path.resolve(), "configured-git", "rev-parse", "--show-prefix")


def test_process_runner_can_cancel():
    cancelled = threading.Event()
    cancelled.set()
    with pytest.raises(RuntimeError, match="cancelled"):
        run_process([sys.executable, "-c", "import time; time.sleep(10)"], "", 15, cancelled)


def test_process_runner_returns_output():
    result = run_process([sys.executable, "-c", "print('ready')"], "", 10)
    assert result.returncode == 0
    assert result.stdout.strip() == "ready"

