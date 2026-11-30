"""Project and task CRUD operations."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models import Project, Task
from app.services.workflow import record


def create_project(session: Session, code: str, name: str, description: str = "", repository_url: str = "", local_path: str = "") -> Project:
    if not code.strip() or not name.strip():
        raise ValueError("Project code and name are required")
    project = Project(project_code=code.strip(), name=name.strip(), description=description, repository_url=repository_url or None, local_path=local_path or None, status="active")
    session.add(project)
    session.flush()
    record(session, None, "project_created", "human", {"project_id": project.id, "code": code})
    return project


def create_task(session: Session, project_id: int, code: str, title: str, description: str = "", priority: str = "normal") -> Task:
    if priority not in {"low", "normal", "high", "critical"}:
        raise ValueError("Invalid priority")
    if not code.strip() or not title.strip() or session.get(Project, project_id) is None:
        raise ValueError("Valid project, task code and title are required")
    task = Task(project_id=project_id, task_code=code.strip(), title=title.strip(), description=description, priority=priority, status="created")
    session.add(task)
    session.flush()
    record(session, task.id, "task_created", "human", {"code": code})
    return task


def dashboard_counts(session: Session) -> dict[str, int]:
    result = {"projects": session.scalar(select(func.count(Project.id))) or 0, "tasks": session.scalar(select(func.count(Task.id))) or 0}
    for status in ("created", "planning", "execution", "human_review", "testing", "gemini_review", "human_acceptance", "paused", "completed", "failed", "cancelled"):
        result[status] = session.scalar(select(func.count(Task.id)).where(Task.status == status)) or 0
    return result

