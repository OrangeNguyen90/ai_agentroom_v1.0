"""Approved GitHub clone into a configured workspace."""
from __future__ import annotations

import re
import threading
from pathlib import Path
from urllib.parse import urlsplit

from sqlalchemy.orm import Session, sessionmaker

from app.core.security import redact
from app.database.connection import session_scope
from app.database.models import Approval, Project, RepositorySnapshot, Task
from app.integrations.codex_adapter import check_cancelled, run_process
from app.integrations.git_service import inspect_repository
from app.services.workflow import record


def validate_clone(session: Session, approval_id: int, workspace: str) -> tuple[Approval, Project, Path]:
    approval = session.get(Approval, approval_id, with_for_update=True)
    if approval is None or approval.status != "approved" or approval.requested_action != "clone":
        raise ValueError("An approved, unused clone request is required")
    task = session.get(Task, approval.task_id)
    project = session.get(Project, task.project_id) if task else None
    if project is None or not project.repository_url or not project.local_path:
        raise ValueError("Project must have a repository URL and destination")
    parsed = urlsplit(project.repository_url)
    if parsed.scheme != "https" or parsed.hostname != "github.com" or parsed.port or parsed.username or parsed.password or parsed.query or parsed.fragment or not re.fullmatch(r"/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:\.git)?/?", parsed.path):
        raise ValueError("Only public HTTPS GitHub repository URLs are supported")
    if approval.action_payload.get("url") != project.repository_url or approval.action_payload.get("destination") != project.local_path:
        raise ValueError("Project settings changed since approval")
    root = Path(workspace).expanduser().resolve(strict=True)
    destination = Path(project.local_path).expanduser()
    parent = destination.parent.resolve(strict=True)
    destination = parent / destination.name
    if not parent.is_relative_to(root) or destination.exists():
        raise ValueError("Clone destination must be new and inside workspace")
    return approval, project, destination


def clone_approved(factory: sessionmaker[Session], approval_id: int, workspace: str, git_executable: str = "git", cancel: threading.Event | None = None) -> dict[str, str]:
    check_cancelled(cancel)
    with session_scope(factory) as session:
        approval, project, destination = validate_clone(session, approval_id, workspace)
        url, project_id, task_id = project.repository_url, project.id, approval.task_id
        approval.status = "used"
        record(session, task_id, "clone_started", "system", {"approval_id": approval_id, "destination": str(destination)})
    try:
        result = run_process([git_executable, "clone", "--", url, str(destination)], "", 600, cancel)
        if result.returncode:
            raise RuntimeError(redact(result.stderr.strip() or "Git clone failed"))
        snapshot = inspect_repository(str(destination), workspace, git_executable)
        with session_scope(factory) as session:
            session.add(RepositorySnapshot(project_id=project_id, branch_name=snapshot["branch"], commit_sha=snapshot["commit"], working_tree_status=snapshot["status"]))
            record(session, task_id, "clone_finished", "system", {"commit": snapshot["commit"], "branch": snapshot["branch"]})
        return snapshot
    except Exception as exc:
        with session_scope(factory) as session:
            record(session, task_id, "clone_failed", "system", {"error": redact(str(exc))})
        raise

