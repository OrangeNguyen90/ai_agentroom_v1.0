"""Regression coverage for approval gates and durable acceptance evidence."""
from __future__ import annotations

import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import threading
from unittest.mock import patch

import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.database.models import AgentRun, Approval, AuditEvent, Task
from app.services.execution import execute_approved
from app.services.artifacts import attach_test_result
from app.services.projects import create_project, create_task
from app.services.workflow import TRANSITIONS, change_status, decide_approval, request_approval
from app.integrations.codex_adapter import run_process, run_readonly
from app.integrations.git_service import inspect_repository


def task_at(session, status):
    project = create_project(session, "RELIABLE", "Reliable project")
    task = create_task(session, project.id, "RELIABLE-1", "Verify results")
    task.status = status
    session.flush()
    return task


@pytest.mark.parametrize("status", ["paused", "failed"])
def test_resuming_execution_requires_approval(session, status):
    task = task_at(session, status)
    with pytest.raises(ValueError, match="approved request"):
        change_status(session, task.id, "execution", "human")
    assert task.status == status
    assert "human_review" in TRANSITIONS[status]


@pytest.mark.parametrize("damage", ["missing", "modified"])
def test_acceptance_requires_available_matching_test_evidence(session, tmp_path, damage):
    task = task_at(session, "human_acceptance")
    source = tmp_path / "pytest.txt"
    source.write_text("20 passed", encoding="utf-8")
    artifact = attach_test_result(session, task.id, str(source), tmp_path / "stored")
    stored = Path(artifact.file_path)
    if damage == "missing":
        stored.unlink()
    else:
        stored.write_text("changed after attachment", encoding="utf-8")
    with pytest.raises(ValueError, match="test result artifact"):
        change_status(session, task.id, "completed", "human", evidence="Reviewed test output")
    assert task.status == "human_acceptance"
    assert task.completed_at is None


def test_reattaching_result_repairs_corrupted_stored_copy(session, tmp_path):
    task = task_at(session, "human_acceptance")
    source = tmp_path / "pytest.txt"
    source.write_text("20 passed", encoding="utf-8")
    first = attach_test_result(session, task.id, str(source), tmp_path / "stored")
    Path(first.file_path).write_text("corrupted", encoding="utf-8")
    repaired = attach_test_result(session, task.id, str(source), tmp_path / "stored")
    assert hashlib.sha256(Path(repaired.file_path).read_bytes()).hexdigest() == repaired.checksum
    change_status(session, task.id, "completed", "human", evidence="Reviewed restored evidence")
    assert task.status == "completed"


def test_cancelled_process_does_not_start_external_command():
    cancelled = threading.Event()
    cancelled.set()
    with patch("app.integrations.codex_adapter.subprocess.Popen") as popen:
        with pytest.raises(RuntimeError, match="cancelled"):
            run_process(["unused-command"], "", 10, cancelled)
    popen.assert_not_called()


def test_process_runner_preserves_utf8_prompt_and_response():
    text = "Tiếng Việt: kiểm thử ✓"
    result = run_process([sys.executable, "-c", "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())"], text, 10)
    assert result.stdout == text


@pytest.fixture
def git_repository(tmp_path):
    git = shutil.which("git")
    if git is None:
        pytest.skip("Git is required for the read-only repository boundary regression")
    repository = tmp_path / "repo"
    repository.mkdir()

    def run_git(*args):
        return subprocess.run([git, "-C", str(repository), *args], capture_output=True,
                              text=True, encoding="utf-8", check=True)

    run_git("init")
    run_git("config", "user.name", "Unit test")
    run_git("config", "user.email", "unit@example.invalid")
    (repository / ".gitattributes").write_text("*.txt diff=review\n", encoding="utf-8")
    (repository / "result.txt").write_text("before\n", encoding="utf-8")
    run_git("add", "--", ".gitattributes", "result.txt")
    run_git("-c", "core.hooksPath=/dev/null", "commit", "-m", "test fixture")
    return repository, run_git, git


@pytest.mark.parametrize("callback", ["textconv", "fsmonitor"])
def test_repository_inspection_does_not_run_repository_callbacks(tmp_path, git_repository, callback):
    repository, run_git, git = git_repository
    marker = tmp_path / "callback-ran.txt"
    helper = tmp_path / "callback.py"
    helper.write_text(f"from pathlib import Path\nPath({str(marker)!r}).write_text('called')\n", encoding="utf-8")
    callback_command = f'"{Path(sys.executable).as_posix()}" "{helper.as_posix()}"'
    if callback == "textconv":
        run_git("config", "diff.review.textconv", callback_command)
    else:
        run_git("config", "core.fsmonitor", callback_command)
    (repository / "result.txt").write_text("after\n", encoding="utf-8")
    snapshot = inspect_repository(str(repository), str(tmp_path), git)
    assert "-before" in snapshot["diff"]
    assert "+after" in snapshot["diff"]
    assert not marker.exists(), "Read-only inspection must not execute repository-configured programs"


def test_repository_inspection_rejects_parent_repository_outside_workspace(git_repository):
    repository, _, git = git_repository
    workspace = repository / "allowed-workspace"
    workspace.mkdir()
    with pytest.raises(ValueError, match="repository root"):
        inspect_repository(str(workspace), str(workspace), git)


def test_readonly_analysis_rejects_parent_repository_outside_workspace(git_repository):
    repository, _, _ = git_repository
    workspace = repository / "allowed-workspace"
    workspace.mkdir()
    result = subprocess.CompletedProcess(["unused-codex"], 0, "Analysis", "")
    with patch("app.integrations.codex_adapter.probe", return_value=(True, "version")), \
            patch("app.integrations.codex_adapter.run_process", return_value=result) as runner:
        with pytest.raises(ValueError, match="repository root"):
            run_readonly("Inspect", str(workspace), str(workspace))
    runner.assert_not_called()


@pytest.mark.parametrize("mode", ["read-only", "manual"])
def test_reviewed_analysis_can_proceed_without_code_execution(session, mode):
    task = task_at(session, "human_review")
    task.task_code = "TASK-001"
    session.add(AgentRun(task_id=task.id, agent_name="Codex" if mode == "read-only" else "Claude",
                         execution_mode=mode, prompt_text="Inspect repository", response_text="Analysis findings",
                         status="completed"))
    with pytest.raises(ValueError, match="review evidence"):
        change_status(session, task.id, "testing", "human")
    change_status(session, task.id, "testing", "human", evidence="Reviewed findings; validate analysis output")
    assert task.status == "testing"


@pytest.mark.parametrize("mode,status,response", [
    ("workspace-write", "completed", "Changed files"),
    ("read-only", "failed", "Partial output"),
    ("manual", "waiting", None),
    ("read-only", "completed", "   "),
])
def test_analysis_review_requires_completed_readable_result(session, mode, status, response):
    task = task_at(session, "human_review")
    session.add(AgentRun(task_id=task.id, agent_name="Codex", execution_mode=mode,
                         prompt_text="Inspect repository", response_text=response, status=status))
    with pytest.raises(ValueError, match="analysis result"):
        change_status(session, task.id, "testing", "human", evidence="Reviewed")
    assert task.status == "human_review"


def approved_execution(session, tmp_path):
    project = create_project(session, "EXEC", "Execution", local_path=str(tmp_path))
    task = create_task(session, project.id, "EXEC-1", "Approved change")
    task.status = "human_review"
    payload = {"prompt": "Apply an approved change", "scope": "README", "local_path": str(tmp_path),
               "repository_url": None, "base_commit": "a" * 40}
    approval = request_approval(session, task.id, "execute", payload, "high", "human")
    approval.action_payload = {**payload, "branch": f"agent-room/task-{task.id}-approval-{approval.id}"}
    decide_approval(session, approval.id, True, "reviewer", "Reviewed exact scope")
    session.commit()
    return task.id, approval.id, sessionmaker(bind=session.get_bind(), expire_on_commit=False)


def test_cancelled_execution_pauses_task_and_preserves_retry_path(session, tmp_path):
    task_id, approval_id, factory = approved_execution(session, tmp_path)
    snapshot = {"branch": "main", "commit": "a" * 40, "status": ""}
    with patch("app.services.execution.probe", return_value=(True, "version")), \
            patch("app.services.execution.inspect_repository", return_value=snapshot), \
            patch("app.services.execution._git", return_value=""), \
            patch("app.services.execution.run_process", side_effect=RuntimeError("Codex run cancelled")):
        with pytest.raises(RuntimeError, match="cancelled"):
            execute_approved(factory, approval_id, str(tmp_path))
    session.expire_all()
    assert session.get(Task, task_id).status == "paused"
    assert session.get(Approval, approval_id).status == "used"
    run = session.scalar(select(AgentRun).where(AgentRun.task_id == task_id))
    assert run.status == "cancelled"
    assert run.finished_at is not None
    assert session.scalar(select(AuditEvent).where(AuditEvent.event_type == "execution_failed")) is not None


def test_pre_cancelled_execution_preserves_approval_and_repository(session, tmp_path):
    task_id, approval_id, factory = approved_execution(session, tmp_path)
    cancel = threading.Event()
    cancel.set()
    snapshot = {"branch": "main", "commit": "a" * 40, "status": ""}
    with patch("app.services.execution.probe", return_value=(True, "version")), \
            patch("app.services.execution.inspect_repository", return_value=snapshot), \
            patch("app.services.execution._git", return_value="") as git, \
            patch("app.services.execution.run_process", side_effect=RuntimeError("Codex run cancelled")):
        with pytest.raises(RuntimeError, match="cancelled"):
            execute_approved(factory, approval_id, str(tmp_path), cancel=cancel)
    session.expire_all()
    assert session.get(Task, task_id).status == "human_review"
    assert session.get(Approval, approval_id).status == "approved"
    git.assert_not_called()
