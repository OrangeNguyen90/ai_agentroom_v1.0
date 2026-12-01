"""Exercise background operation persistence and the visible recovery state."""
from __future__ import annotations

from unittest.mock import patch

import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.database.connection import session_scope
from app.database.models import AgentRun, Approval, Task
from app.services.projects import create_project, create_task
from app.services.workflow import decide_approval, request_approval
from app.ui.main_window import MainWindow, label_for


@pytest.fixture
def execution_window(session, qtbot, tmp_path):
    project = create_project(session, "UI-RUN", "UI execution", local_path=str(tmp_path))
    task = create_task(session, project.id, "UI-RUN-1", "Review a repository")
    task.status = "human_review"
    approval = request_approval(session, task.id, "execute", {"scope": "README"}, "high", "human")
    decide_approval(session, approval.id, True, "reviewer", "Reviewed")
    session.commit()
    factory = sessionmaker(bind=session.get_bind(), expire_on_commit=False)
    settings = {"workspace": str(tmp_path), "git_path": "unit-git", "codex_path": "unit-codex"}
    with patch("app.ui.main_window.MainWindow._connect_database"), \
            patch("app.ui.main_window.load_settings", return_value=settings):
        window = MainWindow()
    qtbot.addWidget(window)
    window.factory = factory
    window._set_database_ready(True)
    window.refresh_all()
    window.room_task.setCurrentIndex(window.room_task.findData(task.id))
    window.prompt.setPlainText("Inspect the current task")
    window.approvals.setCurrentCell(0, 0)
    window.tasks.setCurrentCell(0, 0)
    yield window, factory, task.id, approval.id
    qtbot.waitUntil(lambda: not window.workers, timeout=10000)
    window.close()


@pytest.mark.parametrize("cancelled", [False, True])
def test_analysis_failure_is_persisted_before_showing_error(execution_window, qtbot, cancelled):
    window, factory, task_id, _ = execution_window
    states_at_error = []

    def capture_error(_message):
        with factory() as connection:
            run = connection.scalar(select(AgentRun).where(AgentRun.task_id == task_id))
            states_at_error.append(run.status)

    def fail_analysis(*_args, **kwargs):
        if cancelled:
            kwargs["cancel"].set()
        raise RuntimeError("Analysis stopped")

    with patch.object(window, "_error", side_effect=capture_error), \
            patch("app.ui.main_window.run_readonly", side_effect=fail_analysis):
        window.codex_analysis()
        qtbot.waitUntil(lambda: not window.workers and window.codex_cancel is None, timeout=10000)
    with factory() as connection:
        run = connection.scalar(select(AgentRun).where(AgentRun.task_id == task_id))
        assert run.status == ("cancelled" if cancelled else "failed")
        assert run.finished_at is not None
    assert states_at_error == ["cancelled" if cancelled else "failed"]


@pytest.mark.parametrize("database_available", [True, False])
def test_analysis_result_survives_persistence_failure(execution_window, qtbot, database_available):
    window, factory, task_id, _ = execution_window
    original_run_db = window._run_db

    def persist(action):
        if action.__name__ == "save" and not database_available:
            return None  # The same unsuccessful result returned by _run_db after a database outage.
        return original_run_db(action)

    response = "Kết quả phân tích tiếng Việt"
    with patch.object(window, "_run_db", side_effect=persist), \
            patch("app.ui.main_window.run_readonly", return_value=response) as analysis:
        window.codex_analysis()
        qtbot.waitUntil(lambda: not window.workers and window.codex_cancel is None, timeout=10000)
    assert analysis.call_args.kwargs["git_executable"] == "unit-git"
    assert response in window.git_output.toPlainText()
    with factory() as connection:
        run = connection.scalar(select(AgentRun).where(AgentRun.task_id == task_id))
        if database_available:
            assert run.status == "completed"
            assert run.response_text == response
            assert run.finished_at is not None
        else:
            assert run.status == "running"
            assert window.navigation.currentRow() == 4
            assert "chưa lưu PostgreSQL" in window.statusBar().currentMessage()


def test_execution_failure_refreshes_consumed_approval_and_task(execution_window, qtbot):
    window, factory, task_id, approval_id = execution_window

    def fail_execution(*_args):
        with session_scope(factory) as connection:
            connection.get(Task, task_id).status = "paused"
            connection.get(Approval, approval_id).status = "used"
        raise RuntimeError("Execution cancelled")

    with patch.object(window, "_error"), \
            patch("app.ui.main_window.execute_approved", side_effect=fail_execution):
        window.execute_selected_approval()
        qtbot.waitUntil(lambda: not window.workers and window.codex_cancel is None, timeout=10000)
    assert window.tasks.item(0, 5).text() == label_for("paused")
    assert window.approvals.item(0, 4).text() == label_for("used")
