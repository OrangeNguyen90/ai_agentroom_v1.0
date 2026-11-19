"""Run only with AI_AGENT_ROOM_TEST_DATABASE_URL pointed to a dedicated *_test database."""
from __future__ import annotations

import os
import uuid

import pytest
from sqlalchemy.exc import IntegrityError
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.database.models import Project, Task
from app.services.projects import create_project, create_task

pytestmark = pytest.mark.integration


@pytest.fixture
def pg_engine(monkeypatch):
    raw = os.getenv("AI_AGENT_ROOM_TEST_DATABASE_URL")
    if not raw:
        pytest.skip("Dedicated PostgreSQL test database is not configured")
    url = make_url(raw)
    if url.get_backend_name() != "postgresql" or not (url.database or "").endswith("_test"):
        pytest.fail("Test URL must target a dedicated PostgreSQL *_test database")
    monkeypatch.setenv("AI_AGENT_ROOM_DB_HOST", url.host or "127.0.0.1")
    monkeypatch.setenv("AI_AGENT_ROOM_DB_PORT", str(url.port or 5432))
    monkeypatch.setenv("AI_AGENT_ROOM_DB_NAME", url.database)
    monkeypatch.setenv("AI_AGENT_ROOM_DB_USER", url.username or "")
    monkeypatch.setenv("AI_AGENT_ROOM_DB_PASSWORD", url.password or "")
    monkeypatch.setattr("app.core.config.load_settings", lambda: {})
    command.upgrade(Config("alembic.ini"), "head")
    engine = create_engine(url, pool_pre_ping=True)
    yield engine
    engine.dispose()


def test_migration_and_persistent_crud(pg_engine):
    assert inspect(pg_engine).has_table("tasks")
    code = "IT-" + uuid.uuid4().hex[:12]
    with Session(pg_engine) as session:
        project = create_project(session, code, "Integration")
        task = create_task(session, project.id, code + "-TASK", "Persist")
        task_id = task.id
        session.commit()
    with Session(pg_engine) as session:
        assert session.scalar(select(Task).where(Task.id == task_id)).title == "Persist"
        # Clean up only the rows this test created, preserving all unrelated data.
        session.execute(text("DELETE FROM audit_events WHERE task_id = :id OR event_payload->>'code' = :code"), {"id": task_id, "code": code})
        session.execute(text("DELETE FROM tasks WHERE id = :id"), {"id": task_id})
        session.execute(text("DELETE FROM projects WHERE project_code = :code"), {"code": code})
        session.commit()


def test_postgres_constraints_and_rollback(pg_engine):
    with Session(pg_engine) as session:
        session.add(Task(project_id=999999999, task_code="INVALID-FK", title="Invalid", priority="normal", status="created"))
        with pytest.raises(IntegrityError):
            session.flush()
        session.rollback()
        assert session.scalar(select(Task).where(Task.task_code == "INVALID-FK")) is None

