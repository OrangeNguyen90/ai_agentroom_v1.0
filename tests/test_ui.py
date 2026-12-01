from __future__ import annotations

import threading
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QPlainTextEdit
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.database.models import AgentRun, Artifact, AuditEvent, Task
from app.services.projects import create_project, create_task
from app.services.workflow import change_status
from app.ui.main_window import (
    DetailDialog, EntryDialog, MainWindow, TaskDialog, Worker, choice_id, fill,
    filter_rows, refill_combo, searchable_combo, selected_id, table,
)


@pytest.fixture
def window(qtbot, tmp_path, session):
    settings = {"workspace": str(tmp_path), "db_host": "127.0.0.1", "db_port": "5432", "db_name": "unit_test", "db_user": "unit_user"}
    with patch("app.ui.main_window.load_settings", return_value=settings), patch.object(MainWindow, "_connect_database"):
        window = MainWindow()
    qtbot.addWidget(window)
    window.factory = sessionmaker(bind=session.get_bind(), expire_on_commit=False)
    window._set_database_ready(True)
    with patch.object(window, "_error"):
        yield window
        qtbot.waitUntil(lambda: not window.workers, timeout=10000)
        window.close()


def seed_task(session, code="TASK-002", *, project_code="DEMO", title="Kiểm tra giao diện", status="created", local_path=""):
    project = create_project(session, project_code, f"Dự án {project_code}", local_path=local_path)
    task = create_task(session, project.id, code, title, "Mục tiêu và tiêu chí hoàn thành")
    task.status = status
    session.commit()
    return task


def test_window_starts_with_postgres_offline_and_nine_pages(qtbot, tmp_path):
    with patch("app.ui.main_window.load_settings", return_value={"workspace": str(tmp_path)}), patch("app.ui.main_window.test_connection", return_value=(False, "test unavailable")):
        window = MainWindow()
        qtbot.addWidget(window)
        qtbot.waitUntil(lambda: not window.connection_running, timeout=10000)
        qtbot.waitUntil(lambda: not window.workers, timeout=10000)
    assert "Ngoại tuyến" in window.db_status.text()
    assert window.navigation.count() == window.stack.count() == 9
    assert window.factory is None
    assert all(not control.isEnabled() for control in window.database_buttons)
    assert window.save_settings_button.isEnabled()
    assert window.migration_button.isEnabled()
    window.close()


def test_constructor_returns_while_connection_check_is_still_running(qtbot, tmp_path):
    release = threading.Event()
    entered = threading.Event()

    def slow_connection(_engine):
        entered.set()
        if not release.wait(5):
            raise RuntimeError("Test did not release connection worker")
        return False, "offline"

    with patch("app.ui.main_window.load_settings", return_value={"workspace": str(tmp_path)}), patch("app.ui.main_window.test_connection", side_effect=slow_connection):
        window = MainWindow()
        qtbot.addWidget(window)
        try:
            qtbot.waitUntil(entered.is_set)
            assert window.connection_running
            assert not window.save_settings_button.isEnabled()
            window.navigation.setCurrentRow(8)
            assert window.stack.currentIndex() == 8
        finally:
            release.set()
            qtbot.waitUntil(lambda: not window.workers, timeout=10000)
            window.close()


def test_table_refresh_keeps_identity_and_filter_removes_selection(qtbot):
    view = table(["ID", "Tên"])
    qtbot.addWidget(view)
    fill(view, [[1, "Một"], [2, "Hai"]])
    view.setCurrentCell(1, 1)
    fill(view, [[3, "Ba"], [1, "Một"], [2, "Hai cập nhật"]])
    assert selected_id(view) == 2
    assert view.currentRow() == 2
    filter_rows(view, "Một")
    assert selected_id(view) is None
    fill(view, [[1, "Một"], [2, "Hai"]])
    assert view.isRowHidden(1)
    assert selected_id(view) is None


def test_searchable_combo_preserves_identity_and_rejects_unselected_text(qtbot):
    combo = QComboBox()
    searchable_combo(combo)
    qtbot.addWidget(combo)
    refill_combo(combo, [(1, "A"), (2, "B")])
    combo.setCurrentIndex(1)
    refill_combo(combo, [(3, "C"), (2, "B đổi tên"), (1, "A")])
    assert choice_id(combo) == 2
    assert combo.currentText() == "B đổi tên"
    combo.setEditText("không có dự án này")
    assert choice_id(combo) is None


def test_entry_dialog_keeps_long_description_when_required_field_is_missing(qtbot, window):
    dialog = EntryDialog("Dự án", [("code", "Mã"), ("name", "Tên"), ("description", "Mục tiêu")], window)
    qtbot.addWidget(dialog)
    dialog.inputs["description"].setPlainText("Bối cảnh cần giữ nguyên khi nhập sai.")
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert "không được để trống" in dialog.validation.text()
    assert dialog.values()["description"] == "Bối cảnh cần giữ nguyên khi nhập sai."
    dialog.set_value("code", "DEMO")
    dialog.set_value("name", "Dự án mẫu")
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted


def test_task_dialog_validates_project_and_preserves_description(qtbot, window):
    dialog = TaskDialog([(1, "DEMO · Dự án")], window)
    qtbot.addWidget(dialog)
    dialog.code.setText("TASK-003")
    dialog.title.setText("Tiêu đề")
    dialog.description.setPlainText("Không mất mô tả")
    dialog.project.setEditText("Không có trong danh sách")
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert "dự án hợp lệ" in dialog.validation.text()
    assert dialog.description.toPlainText() == "Không mất mô tả"


def test_edit_task_dialog_displays_its_actual_project(qtbot, window, session):
    task = seed_task(session, project_code="SECOND")
    dialog = TaskDialog([(task.project_id + 1, "FIRST · Khác"), (task.project_id, "SECOND · Đúng")], window, task)
    qtbot.addWidget(dialog)
    assert dialog.project.currentData() == task.project_id
    assert not dialog.project.isEnabled()


def test_add_task_persists_selected_assignee(window, session):
    project = create_project(session, "DEMO", "Dự án")
    session.commit()

    def accept_task(dialog):
        dialog.project.setCurrentIndex(dialog.project.findData(project.id))
        dialog.code.setText("UI-ASSIGNED")
        dialog.title.setText("Có người phụ trách")
        dialog.assigned_agent.setCurrentIndex(dialog.assigned_agent.findData("Gemini"))
        return QDialog.DialogCode.Accepted

    with patch.object(TaskDialog, "exec", accept_task):
        window.add_task()
    task = session.scalar(select(Task).where(Task.task_code == "UI-ASSIGNED"))
    assert task.assigned_agent == "Gemini"
    assert selected_id(window.tasks) == task.id
    assert window.navigation.currentRow() == 2


def test_task_filters_combine_project_state_and_text_and_keep_selection(window, session):
    first = seed_task(session, "ALPHA-1", project_code="ALPHA", title="Phân tích A", status="planning")
    second = seed_task(session, "BETA-1", project_code="BETA", title="Phân tích B", status="created")
    window.refresh_all()
    window._select_task(first.id)
    window.task_project_filter.setCurrentIndex(window.task_project_filter.findData(first.project_id))
    window.task_status_filter.setCurrentIndex(window.task_status_filter.findData("planning"))
    window.search_inputs[window.tasks].setText("Phân tích")
    window.refresh_all()
    assert selected_id(window.tasks) == first.id
    visible_ids = {int(window.tasks.item(row, 0).text()) for row in range(window.tasks.rowCount()) if not window.tasks.isRowHidden(row)}
    assert visible_ids == {first.id}
    window.search_inputs[window.tasks].setText(second.task_code)
    assert selected_id(window.tasks) is None
    assert "Không có công việc khớp" in window.tasks_empty.text()


def test_prompt_drafts_follow_task_selection_and_survive_refresh(window, session):
    first = seed_task(session, "DRAFT-A", project_code="A")
    second = seed_task(session, "DRAFT-B", project_code="B")
    window.refresh_all()
    window.room_task.setCurrentIndex(window.room_task.findData(first.id))
    window.prompt.setPlainText("Bản nháp A")
    window.room_task.setCurrentIndex(window.room_task.findData(second.id))
    assert window.prompt.toPlainText() == ""
    window.prompt.setPlainText("Bản nháp B")
    window.room_task.setCurrentIndex(window.room_task.findData(first.id))
    assert window.prompt.toPlainText() == "Bản nháp A"
    window.refresh_all()
    assert choice_id(window.room_task) == first.id
    assert window.prompt.toPlainText() == "Bản nháp A"


def test_prompt_template_is_only_a_draft_until_handoff(window, session):
    task = seed_task(session)
    window.refresh_all()
    window.room_task.setCurrentIndex(window.room_task.findData(task.id))
    QApplication.clipboard().setText("Existing clipboard")
    window.generate_prompt("Codex")
    assert "Vai trò Codex" in window.prompt.toPlainText()
    assert "Không sửa tệp hay tạo commit" in window.prompt.toPlainText()
    assert QApplication.clipboard().text() == "Existing clipboard"
    assert session.scalar(select(func.count(AgentRun.id))) == 0


def test_run_details_show_saved_prompt_response_and_failure(window, session):
    task = seed_task(session)
    run = AgentRun(task_id=task.id, agent_name="Claude", execution_mode="manual", prompt_text="Prompt đã lưu", response_text="Phản hồi đã lưu", status="completed", error_message="Chi tiết lỗi cũ")
    session.add(run)
    session.commit()
    window.refresh_all()
    window._select_run(run.id)
    captured = []

    def inspect_dialog(dialog):
        captured.extend(editor.toPlainText() for editor in dialog.findChildren(QPlainTextEdit))
        return QDialog.DialogCode.Accepted

    with patch.object(DetailDialog, "exec", inspect_dialog):
        window.show_run_details()
    assert "Prompt đã lưu" in captured
    assert "Phản hồi đã lưu" in captured
    assert any("Chi tiết lỗi cũ" in section for section in captured)


def test_export_report_saves_context_inert_content_and_redacts_secrets(window, session, tmp_path, monkeypatch):
    monkeypatch.setenv("AI_AGENT_ROOM_DB_PASSWORD", "report-test-secret")
    task = seed_task(session)
    task.description = "## Nội dung do người dùng nhập\nreport-test-secret"
    session.commit()
    window.refresh_all()
    window._select_task(task.id)
    destination = tmp_path / "báo cáo.md"
    with patch("app.ui.main_window.QFileDialog.getSaveFileName", return_value=(str(destination), "Markdown")):
        window.export_task_report()
    report = destination.read_text(encoding="utf-8")
    assert task.task_code in report
    assert "    ## Nội dung do người dùng nhập" in report
    assert "report-test-secret" not in report
    assert "[REDACTED]" in report
    assert "## Kết quả AI" in report
    assert "## Bằng chứng" in report


@pytest.mark.parametrize("outcome", ["success", "failure", "cancelled"])
def test_readonly_run_persists_result_or_failure_and_resets_controls(window, session, tmp_path, qtbot, outcome):
    task = seed_task(session, local_path=str(tmp_path))
    window.refresh_all()
    window.prompt.setPlainText("Phân tích không sửa tệp")

    def analysis(*_args, **kwargs):
        if outcome == "cancelled":
            kwargs["cancel"].set()
            raise RuntimeError("cancelled by user")
        if outcome == "failure":
            raise RuntimeError("Codex unavailable")
        return "Kết quả đã phân tích"

    with patch("app.ui.main_window.run_readonly", side_effect=analysis):
        window.codex_analysis()
        qtbot.waitUntil(lambda: not window.workers, timeout=10000)
    with window.factory() as saved:
        run = saved.scalar(select(AgentRun).where(AgentRun.task_id == task.id))
        assert run.execution_mode == "read-only"
        assert run.finished_at is not None
        if outcome == "success":
            assert run.status == "completed"
            assert run.response_text == "Kết quả đã phân tích"
            assert selected_id(window.room_history) == run.id
        else:
            assert run.status == ("cancelled" if outcome == "cancelled" else "failed")
            assert run.error_message
        assert saved.scalar(select(func.count(AuditEvent.id)).where(AuditEvent.task_id == task.id)) >= 3
    assert window.codex_cancel is None
    assert not window.cancel_button.isEnabled()


@pytest.mark.parametrize(("setting", "invalid"), [("db_port", "text"), ("db_port", "70000"), ("db_host", ""), ("workspace", "Z:/definitely-not-a-real-workspace")])
def test_invalid_settings_do_not_overwrite_saved_configuration(window, setting, invalid):
    original = dict(window.settings)
    window.setting_inputs[setting].setText(invalid)
    with patch("app.ui.main_window.save_settings") as save:
        assert window._persist_settings() is False
    save.assert_not_called()
    assert window.settings == original
    window._error.assert_called_once()


@pytest.mark.parametrize("same_database", [True, False])
def test_reconnect_preserves_only_drafts_from_the_same_database(window, session, qtbot, same_database):
    task = seed_task(session)
    window.refresh_all()
    window.prompt.setPlainText("Bản nháp riêng của database A")
    window.connected_database_identity = tuple(str(window.settings.get(key, "")) for key in ("db_host", "db_port", "db_name", "db_user"))
    if not same_database:
        window.settings["db_name"] = "other_database_test"
    with patch("app.ui.main_window.test_connection", return_value=(False, "offline")):
        window._connect_database()
        qtbot.waitUntil(lambda: not window.workers, timeout=10000)
    refill_combo(window.room_task, [(task.id, "ID reused in current database")])
    window.on_room_task_changed()
    assert window.prompt.toPlainText() == ("Bản nháp riêng của database A" if same_database else "")


def test_fast_failed_readonly_worker_saves_failure_and_releases_operation(window, session, tmp_path):
    task = seed_task(session, local_path=str(tmp_path))
    window.refresh_all()
    window.prompt.setPlainText("Phân tích chỉ đọc")

    def finish_before_start_returns(worker):
        # Reproduce an action that finishes before the caller regains control.
        worker.run()
        worker.finished.emit()

    with patch.object(Worker, "start", finish_before_start_returns), patch("app.ui.main_window.run_readonly", side_effect=RuntimeError("CLI missing")):
        window.codex_analysis()
    with window.factory() as saved:
        run = saved.scalar(select(AgentRun).where(AgentRun.task_id == task.id))
        assert run.status == "failed"
        assert run.error_message == "CLI missing"
    assert window.codex_cancel is None
    assert not window.cancel_button.isEnabled()


def test_analysis_workflow_from_handoff_through_acceptance_and_export(window, session, tmp_path):
    """Isolated SQLite UI/service scenario; this is not PostgreSQL desktop E2E."""
    task = seed_task(session, "ANALYSIS-E2E", title="Phân tích yêu cầu và nghiệm thu")
    change_status(session, task.id, "planning", "reviewer")
    change_status(session, task.id, "human_review", "reviewer")
    session.commit()
    window.refresh_all()
    window._select_task(task.id)
    window.open_task_room()
    window.prompt.setPlainText("Đánh giá yêu cầu, chỉ phân tích và không sửa mã.")
    window.handoff()
    run = session.scalar(select(AgentRun).where(AgentRun.task_id == task.id))
    assert run.status == "waiting"
    window._select_run(run.id)
    with patch("app.ui.main_window.QInputDialog.getMultiLineText", return_value=("Đã kiểm tra các yêu cầu, nêu giới hạn và đề xuất nghiệm thu.", True)):
        window.complete_handoff()

    next_states = [
        ("Kiểm thử kết quả phân tích (không sửa mã)", True),
        ("Gemini đánh giá", True),
        ("Chờ nghiệm thu", True),
        ("Hoàn thành", True),
    ]
    notes = [("Đã xem kết quả phân tích; không yêu cầu sửa mã.", True), ("Đã kiểm tra báo cáo và đồng ý nghiệm thu.", True)]
    with patch("app.ui.main_window.QInputDialog.getItem", side_effect=next_states), patch("app.ui.main_window.QInputDialog.getMultiLineText", side_effect=notes):
        for _step in range(3):
            window.change_task_status()
        evidence_file = tmp_path / "analysis-review.txt"
        evidence_file.write_text("Kiểm tra thủ công: đối chiếu từng yêu cầu; không kiểm thử mã hay gọi dịch vụ AI thật.", encoding="utf-8")
        with patch("app.ui.main_window.QFileDialog.getOpenFileName", return_value=(str(evidence_file), "Text")), patch("app.services.artifacts.APP_HOME", tmp_path / "app-data"):
            window.attach_test_evidence()
        window.change_task_status()

    session.expire_all()
    completed = session.get(Task, task.id)
    artifact = session.scalar(select(Artifact).where(Artifact.task_id == task.id))
    assert completed.status == "completed"
    assert completed.completed_at is not None
    assert len(artifact.checksum) == 64
    assert "Đã nghiệm thu" in window.task_summary.text()
    assert window.metric_completed.text() == "1"
    report_file = tmp_path / "analysis-accepted.md"
    with patch("app.ui.main_window.QFileDialog.getSaveFileName", return_value=(str(report_file), "Markdown")):
        window.export_task_report()
    report = report_file.read_text(encoding="utf-8")
    assert "Hoàn thành" in report
    assert "Đã kiểm tra các yêu cầu" in report
    assert "Đã kiểm tra báo cáo và đồng ý nghiệm thu" in report
    assert artifact.checksum in report
    window._error.assert_not_called()

