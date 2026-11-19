from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.database.models import Approval, AuditEvent, Project, Task
from app.services.projects import create_project, create_task
from app.services.workflow import change_status, decide_approval, request_approval
from app.services.execution import validate_execution
from app.services.clone import validate_clone
from app.services.artifacts import attach_test_result


def make_task(session):
    project = create_project(session, "DEMO", "Demo")
    return create_task(session, project.id, "TASK-001", "Inspect repository")


def test_crud_uniqueness_and_audit(session):
    task = make_task(session)
    session.commit()
    assert session.scalar(select(Task).where(Task.task_code == "TASK-001")).id == task.id
    assert session.scalar(select(AuditEvent).where(AuditEvent.task_id == task.id)).event_type == "task_created"
    session.add(Project(project_code="DEMO", name="Duplicate", status="active"))
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_foreign_key_and_transaction_rollback(session):
    session.add(Task(project_id=999999, task_code="BAD", title="Bad", priority="normal", status="created"))
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()
    assert session.scalar(select(Task).where(Task.task_code == "BAD")) is None


def test_state_machine_requires_approval_and_acceptance_evidence(session, tmp_path):
    task = make_task(session)
    change_status(session, task.id, "planning", "human")
    change_status(session, task.id, "human_review", "human")
    with pytest.raises(ValueError, match="approved request"):
        change_status(session, task.id, "execution", "human")
    approval = request_approval(session, task.id, "execute", {"scope": "readme"}, "high", "human")
    decide_approval(session, approval.id, True, "reviewer", "approved")
    change_status(session, task.id, "execution", "human")
    change_status(session, task.id, "testing", "human")
    change_status(session, task.id, "gemini_review", "human")
    change_status(session, task.id, "human_acceptance", "human")
    with pytest.raises(ValueError, match="evidence"):
        change_status(session, task.id, "completed", "human")
    with pytest.raises(ValueError, match="test result artifact"):
        change_status(session, task.id, "completed", "human", evidence="reviewed")
    result = tmp_path / "test-results.txt"
    result.write_text("pytest: 10 passed", encoding="utf-8")
    attach_test_result(session, task.id, str(result), tmp_path / "stored")
    change_status(session, task.id, "completed", "human", evidence="pytest passed; reviewed diff")
    assert task.completed_at is not None
    with pytest.raises(ValueError, match="Invalid transition"):
        change_status(session, task.id, "execution", "human")


def test_approval_is_single_decision(session):
    task = make_task(session)
    approval = request_approval(session, task.id, "execute", {"scope": "one file"}, "high", "human")
    decide_approval(session, approval.id, False, "reviewer", "needs detail")
    assert session.get(Approval, approval.id).status == "rejected"
    with pytest.raises(ValueError, match="not pending"):
        decide_approval(session, approval.id, True, "reviewer", "changed mind")


def test_execution_needs_approved_request_and_excludes_task_001(session):
    task = make_task(session)
    change_status(session, task.id, "planning", "human")
    change_status(session, task.id, "human_review", "human")
    approval = request_approval(session, task.id, "execute", {"scope": "one file", "prompt": "Change it"}, "high", "human")
    with pytest.raises(ValueError, match="approved"):
        validate_execution(session, approval.id)
    decide_approval(session, approval.id, True, "reviewer", "approved")
    with pytest.raises(ValueError, match="TASK-001 is read-only"):
        validate_execution(session, approval.id)


def test_clone_requires_approval_and_workspace_boundary(session, tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    project = create_project(session, "CLONE", "Clone", repository_url="https://github.com/example/repo", local_path=str(workspace / "repo"))
    task = create_task(session, project.id, "CLONE-1", "Clone repository")
    approval = request_approval(session, task.id, "clone", {"url": project.repository_url, "destination": project.local_path}, "medium", "human")
    with pytest.raises(ValueError, match="approved"):
        validate_clone(session, approval.id, str(workspace))
    decide_approval(session, approval.id, True, "reviewer", "approved")
    assert validate_clone(session, approval.id, str(workspace))[2] == workspace / "repo"
    project.local_path = str(tmp_path / "outside")
    with pytest.raises(ValueError, match="changed"):
        validate_clone(session, approval.id, str(workspace))


def test_execution_approval_binds_repository_and_branch(session):
    project = create_project(session, "BOUND", "Bound", repository_url="https://github.com/example/repo", local_path="C:/workspace/repo")
    task = create_task(session, project.id, "BOUND-1", "Change code")
    change_status(session, task.id, "planning", "human")
    change_status(session, task.id, "human_review", "human")
    payload = {"scope": "one file", "prompt": "Update", "repository_url": project.repository_url, "local_path": project.local_path, "base_commit": "a" * 40}
    approval = request_approval(session, task.id, "execute", payload, "high", "human")
    approval.action_payload = {**payload, "branch": f"agent-room/task-{task.id}-approval-{approval.id}"}
    decide_approval(session, approval.id, True, "reviewer", "approved")
    assert validate_execution(session, approval.id)[1].id == task.id
    project.local_path = "C:/workspace/changed"
    with pytest.raises(ValueError, match="does not match"):
        validate_execution(session, approval.id)

