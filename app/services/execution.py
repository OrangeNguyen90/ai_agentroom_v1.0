"""Approved Codex execution on an isolated branch, with repository locking."""
from __future__ import annotations

import subprocess
import threading
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.orm import Session, sessionmaker

from app.core.security import redact, repository_path
from app.database.connection import session_scope
from app.database.models import AgentRun, Approval, Project, RepositorySnapshot, Task
from app.integrations.codex_adapter import check_cancelled, probe, run_process
from app.integrations.git_service import inspect_repository
from app.services.workflow import change_status, record

_locks_guard = threading.Lock()
_locks: dict[str, threading.Lock] = {}


def _repo_lock(path: Path) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(str(path).casefold(), threading.Lock())


def validate_execution(session: Session, approval_id: int) -> tuple[Approval, Task, Project]:
    approval = session.get(Approval, approval_id, with_for_update=True)
    if approval is None or approval.status != "approved" or approval.requested_action != "execute":
        raise ValueError("An approved, unused execution request is required")
    task = session.get(Task, approval.task_id, with_for_update=True)
    if task is None or task.status != "human_review" or task.task_code == "TASK-001":
        raise ValueError("Task must await human review; TASK-001 is read-only")
    project = session.get(Project, task.project_id)
    if project is None or not project.local_path:
        raise ValueError("Project must have a local repository")
    if not approval.action_payload.get("prompt") or not approval.action_payload.get("scope"):
        raise ValueError("Approval must include prompt and change scope")
    expected_branch = f"agent-room/task-{task.id}-approval-{approval.id}"
    if (approval.action_payload.get("repository_url") != project.repository_url
            or approval.action_payload.get("local_path") != project.local_path
            or approval.action_payload.get("branch") != expected_branch
            or not approval.action_payload.get("base_commit")):
        raise ValueError("Approved repository, branch or base commit does not match")
    return approval, task, project


def _git(path: Path, executable: str, *args: str) -> str:
    result = subprocess.run(
        [executable, "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "-C", str(path), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20, check=False, shell=False,
    )
    if result.returncode:
        raise RuntimeError(redact(result.stderr.strip() or "Git operation failed"))
    return result.stdout.strip()


def execute_approved(factory: sessionmaker[Session], approval_id: int, workspace: str, git_executable: str = "git", codex_executable: str = "codex", cancel: threading.Event | None = None) -> dict[str, str]:
    check_cancelled(cancel)
    with session_scope(factory) as session:
        approval, task, project = validate_execution(session, approval_id)
        path = repository_path(project.local_path or "", workspace)
        task_id, project_id, prompt = task.id, project.id, str(approval.action_payload["prompt"])
        approved_commit = str(approval.action_payload["base_commit"])
        branch = str(approval.action_payload["branch"])
    lock = _repo_lock(path)
    if not lock.acquire(blocking=False):
        raise RuntimeError("Another execution is using this repository")
    run_id = None
    try:
        okay, detail = probe(codex_executable)
        if not okay:
            raise RuntimeError(detail)
        before = inspect_repository(str(path), workspace, git_executable)
        if before["status"]:
            raise RuntimeError("Repository has uncommitted changes; execution requires a clean tree")
        if before["commit"] != approved_commit:
            raise RuntimeError("Repository HEAD changed after approval")
        check_cancelled(cancel)
        with session_scope(factory) as session:
            approval, task, _ = validate_execution(session, approval_id)
            change_status(session, task_id, "execution", "system")
            approval.status = "used"
            session.add(RepositorySnapshot(project_id=project_id, branch_name=before["branch"], commit_sha=before["commit"], working_tree_status=before["status"]))
            run = AgentRun(task_id=task_id, agent_name="Codex", execution_mode="workspace-write", prompt_text=prompt, status="running")
            session.add(run)
            session.flush()
            run_id = run.id
            record(session, task_id, "execution_started", "system", {"approval_id": approval_id, "branch": branch, "base_commit": before["commit"]})
        check_cancelled(cancel)
        _git(path, git_executable, "switch", "-c", branch)
        result = run_process([codex_executable, "exec", "--sandbox", "workspace-write", "-C", str(path), "-"], prompt, 900, cancel)
        after = inspect_repository(str(path), workspace, git_executable)
        with session_scope(factory) as session:
            run = session.get(AgentRun, run_id)
            run.response_text = redact(result.stdout)
            run.finished_at = datetime.now(timezone.utc)
            run.status = "completed" if result.returncode == 0 else "failed"
            run.error_message = redact(result.stderr) if result.returncode else None
            session.add(RepositorySnapshot(project_id=project_id, branch_name=after["branch"], commit_sha=after["commit"], working_tree_status=after["status"]))
            record(session, task_id, "execution_finished", "system", {"return_code": result.returncode, "branch": branch, "working_tree_status": after["status"]})
            change_status(session, task_id, "testing" if result.returncode == 0 else "failed", "system")
        if result.returncode:
            raise RuntimeError(redact(result.stderr.strip() or "Codex execution failed"))
        return {"branch": branch, "output": redact(result.stdout), "diff": _git(path, git_executable, "diff", "--no-ext-diff", "--no-textconv", "--stat")}
    except Exception as exc:
        if run_id is not None:
            with session_scope(factory) as session:
                run = session.get(AgentRun, run_id)
                if run and run.status == "running":
                    cancelled = "cancelled" in str(exc).lower()
                    run.status = "cancelled" if cancelled else "failed"
                    run.finished_at = datetime.now(timezone.utc)
                    run.error_message = redact(str(exc))
                    task = session.get(Task, task_id, with_for_update=True)
                    if task is not None and task.status == "execution":
                        change_status(session, task_id, "paused" if cancelled else "failed", "system")
                    record(session, task_id, "execution_failed", "system", {
                        "approval_id": approval_id, "run_id": run_id,
                        "cancelled": cancelled, "error": redact(str(exc)),
                    })
        raise
    finally:
        lock.release()

