"""Qt desktop interface for projects, tasks, handoffs, approvals and diagnostics."""
from __future__ import annotations

import json
import logging
import shutil
import threading
import webbrowser
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QThread, Signal, Qt
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
    QFrame, QGridLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget,
    QMainWindow, QMessageBox, QPlainTextEdit, QPushButton, QStackedWidget,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)
from sqlalchemy import inspect, select
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import APP_HOME, database_url, load_settings, save_settings
from app.core.security import redact
from app.database.connection import make_engine, make_session_factory, session_scope, test_connection
from app.database.models import AgentRun, Approval, Artifact, Project, RepositorySnapshot, Task, AuditEvent
from app.database.migrate import migrate
from app.integrations.codex_adapter import probe, run_readonly
from app.integrations.git_service import inspect_repository
from app.integrations.online_status import service_reachable
from app.services.handoff import OFFICIAL_URLS, create_handoff, record_response
from app.services.projects import create_project, create_task, dashboard_counts
from app.services.execution import execute_approved
from app.services.clone import clone_approved
from app.services.artifacts import attach_test_result
from app.services.workflow import TRANSITIONS, change_status, decide_approval, request_approval

logger = logging.getLogger(__name__)

STATUS_LABELS = {
    "created": "Mới tạo", "planning": "Lập kế hoạch", "human_review": "Chờ duyệt",
    "execution": "Đang thực hiện", "testing": "Đang kiểm thử", "gemini_review": "Gemini đánh giá",
    "human_acceptance": "Chờ nghiệm thu", "paused": "Tạm dừng", "failed": "Thất bại",
    "completed": "Hoàn thành", "cancelled": "Đã hủy", "pending": "Chờ duyệt",
    "approved": "Đã duyệt", "rejected": "Đã từ chối", "used": "Đã sử dụng",
    "waiting": "Chờ phản hồi", "active": "Đang hoạt động",
}
PRIORITY_LABELS = {"low": "Thấp", "normal": "Bình thường", "high": "Cao", "critical": "Khẩn cấp"}


def label_for(value: object, labels: dict[str, str] | None = None) -> str:
    text = str(value)
    return (labels or STATUS_LABELS).get(text, text)


class Worker(QThread):
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, action: Callable[[], object], parent: QWidget):
        super().__init__(parent)
        self.action = action

    def run(self) -> None:
        try:
            self.succeeded.emit(self.action())
        except Exception as exc:
            self.failed.emit(redact(str(exc)))


def button(label: str, handler: Callable[[], None], layout: QHBoxLayout | QVBoxLayout) -> QPushButton:
    control = QPushButton(label)
    control.clicked.connect(handler)
    layout.addWidget(control)
    return control


def page(title: str, description: str = "") -> tuple[QWidget, QVBoxLayout]:
    widget = QWidget()
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(28, 24, 28, 24)
    layout.setSpacing(14)
    heading = QLabel(title)
    heading.setObjectName("heading")
    layout.addWidget(heading)
    if description:
        subtitle = QLabel(description)
        subtitle.setObjectName("subtitle")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)
    return widget, layout


def table(headers: list[str]) -> QTableWidget:
    view = QTableWidget(0, len(headers))
    view.setHorizontalHeaderLabels(headers)
    view.horizontalHeader().setStretchLastSection(True)
    view.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    view.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    view.setAlternatingRowColors(True)
    view.setShowGrid(False)
    view.verticalHeader().setVisible(False)
    view.setMinimumHeight(220)
    return view


def searchable_combo(combo: QComboBox, placeholder: str = "Nhập để tìm…") -> None:
    combo.setEditable(True)
    combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
    combo.completer().setFilterMode(Qt.MatchFlag.MatchContains)
    combo.completer().setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
    combo.lineEdit().setPlaceholderText(placeholder)


def filter_rows(view: QTableWidget, query: str) -> None:
    needle = query.casefold().strip()
    view.setProperty("filterQuery", query)
    for row in range(view.rowCount()):
        matches = not needle or any(
            needle in (view.item(row, column).text().casefold() if view.item(row, column) else "")
            for column in range(view.columnCount())
        )
        view.setRowHidden(row, not matches)


def fill(view: QTableWidget, rows: list[list[str]]) -> None:
    view.setRowCount(len(rows))
    for row_index, row in enumerate(rows):
        for column_index, value in enumerate(row):
            view.setItem(row_index, column_index, QTableWidgetItem(str(value)))
    filter_rows(view, str(view.property("filterQuery") or ""))


def selected_id(view: QTableWidget) -> int | None:
    row = view.currentRow()
    if row < 0 or view.item(row, 0) is None:
        return None
    return int(view.item(row, 0).text())


class EntryDialog(QDialog):
    def __init__(self, title: str, fields: list[tuple[str, str]], parent: QWidget):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(520)
        form = QFormLayout(self)
        self.inputs: dict[str, QWidget] = {}
        for key, label in fields:
            if key in {"description", "prompt", "scope", "note"}:
                control = QPlainTextEdit()
                control.setMinimumHeight(100 if key == "description" else 150)
            else:
                control = QLineEdit()
            if key == "local_path":
                row = QWidget()
                row_layout = QHBoxLayout(row)
                row_layout.setContentsMargins(0, 0, 0, 0)
                row_layout.addWidget(control, 1)
                browse = QPushButton("Chọn thư mục…")
                browse.clicked.connect(lambda _checked=False, field=control: self._browse_directory(field))
                row_layout.addWidget(browse)
                form.addRow(label, row)
            else:
                form.addRow(label, control)
            self.inputs[key] = control
        controls = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        controls.accepted.connect(self.accept)
        controls.rejected.connect(self.reject)
        form.addRow(controls)

    def values(self) -> dict[str, str]:
        return {
            key: (control.toPlainText() if isinstance(control, QPlainTextEdit) else control.text()).strip()
            for key, control in self.inputs.items()
        }

    def _browse_directory(self, field: QLineEdit) -> None:
        directory = QFileDialog.getExistingDirectory(self, "Chọn thư mục repository", field.text() or str(Path.home()))
        if directory:
            field.setText(directory)

    def set_value(self, key: str, value: object) -> None:
        control = self.inputs[key]
        if isinstance(control, QPlainTextEdit):
            control.setPlainText(str(value or ""))
        else:
            control.setText(str(value or ""))


class TaskDialog(QDialog):
    def __init__(self, projects: list[tuple[int, str]], parent: QWidget, task: Task | None = None):
        super().__init__(parent)
        self.setWindowTitle("Chỉnh sửa công việc" if task else "Tạo công việc")
        self.setMinimumWidth(540)
        form = QFormLayout(self)
        self.project = QComboBox()
        searchable_combo(self.project, "Tìm dự án theo mã hoặc tên…")
        for project_id, label in projects:
            self.project.addItem(label, project_id)
        self.project.setEnabled(task is None)
        self.code = QLineEdit(task.task_code if task else "")
        self.code.setPlaceholderText("Ví dụ: TASK-002")
        self.code.setEnabled(task is None)
        self.title = QLineEdit(task.title if task else "")
        self.title.setPlaceholderText("Tên công việc ngắn gọn, dễ tìm")
        self.description = QPlainTextEdit(task.description if task else "")
        self.description.setPlaceholderText("Mục tiêu, phạm vi và tiêu chí hoàn thành")
        self.description.setMinimumHeight(120)
        self.priority = QComboBox()
        for value, label in PRIORITY_LABELS.items():
            self.priority.addItem(label, value)
        self.priority.setCurrentIndex(max(0, self.priority.findData(task.priority if task else "normal")))
        self.assigned_agent = QComboBox()
        self.assigned_agent.addItem("Chưa phân công", None)
        for agent, label in (("ChatGPT", "ChatGPT"), ("Claude", "Claude"), ("Codex", "Codex"), ("Gemini", "Gemini"), ("Human", "Người dùng")):
            self.assigned_agent.addItem(label, agent)
        if task and task.assigned_agent:
            index = self.assigned_agent.findData(task.assigned_agent)
            if index < 0:
                self.assigned_agent.addItem(task.assigned_agent, task.assigned_agent)
                index = self.assigned_agent.count() - 1
            self.assigned_agent.setCurrentIndex(index)
        form.addRow("Dự án", self.project)
        form.addRow("Mã công việc", self.code)
        form.addRow("Tiêu đề", self.title)
        form.addRow("Mô tả", self.description)
        form.addRow("Ưu tiên", self.priority)
        form.addRow("Người phụ trách", self.assigned_agent)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def values(self) -> dict[str, object]:
        return {
            "project_id": self.project.currentData(),
            "code": self.code.text().strip(),
            "title": self.title.text().strip(),
            "description": self.description.toPlainText().strip(),
            "priority": self.priority.currentData(),
            "assigned_agent": self.assigned_agent.currentData(),
        }


class ApprovalReviewDialog(QDialog):
    def __init__(self, details: str, parent: QWidget):
        super().__init__(parent)
        self.setWindowTitle("Xem xét yêu cầu phê duyệt")
        self.setMinimumSize(720, 620)
        self.approved: bool | None = None
        layout = QVBoxLayout(self)
        intro = QLabel("Đọc kỹ phạm vi, prompt, repository và nhánh trước khi quyết định.")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setPlainText(details)
        layout.addWidget(self.details, 1)
        form = QFormLayout()
        self.reviewer = QLineEdit()
        self.reviewer.setPlaceholderText("Tên người chịu trách nhiệm phê duyệt")
        self.note = QPlainTextEdit()
        self.note.setPlaceholderText("Lý do, điều kiện hoặc lưu ý khi thực hiện (không bắt buộc)")
        self.note.setMaximumHeight(90)
        form.addRow("Người phê duyệt", self.reviewer)
        form.addRow("Ghi chú", self.note)
        layout.addLayout(form)
        self.validation = QLabel("")
        self.validation.setStyleSheet("color: #e06c75")
        layout.addWidget(self.validation)
        buttons = QDialogButtonBox()
        approve = buttons.addButton("Phê duyệt", QDialogButtonBox.ButtonRole.AcceptRole)
        reject = buttons.addButton("Từ chối", QDialogButtonBox.ButtonRole.DestructiveRole)
        cancel = buttons.addButton(QDialogButtonBox.StandardButton.Cancel)
        approve.clicked.connect(lambda: self._finish(True))
        reject.clicked.connect(lambda: self._finish(False))
        cancel.clicked.connect(self.reject)
        layout.addWidget(buttons)

    def _finish(self, approved: bool) -> None:
        if not self.reviewer.text().strip():
            self.validation.setText("Nhập tên người phê duyệt để lưu quyết định.")
            self.reviewer.setFocus()
            return
        self.approved = approved
        self.accept()

    def values(self) -> tuple[bool, str, str]:
        return bool(self.approved), self.reviewer.text().strip(), self.note.toPlainText().strip()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("AI Agent Room · Điều phối dự án AI")
        self.setMinimumSize(1040, 700)
        self.resize(1320, 840)
        self.settings = load_settings()
        self.engine = None
        self.factory = None
        self.workers: list[Worker] = []
        self.codex_cancel: threading.Event | None = None
        self.tool_check_running = False
        self.online_status: dict[str, bool] = {}
        self.search_inputs: dict[QTableWidget, QLineEdit] = {}
        shell = QWidget()
        self.setCentralWidget(shell)
        layout = QHBoxLayout(shell)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.nav_panel = QWidget()
        self.nav_panel.setObjectName("navigationPanel")
        self.nav_panel.setFixedWidth(236)
        nav_layout = QVBoxLayout(self.nav_panel)
        nav_layout.setContentsMargins(16, 24, 12, 18)
        brand = QLabel("AI AGENT ROOM")
        brand.setObjectName("brand")
        nav_layout.addWidget(brand)
        nav_hint = QLabel("Điều phối dự án và AI")
        nav_hint.setObjectName("navHint")
        nav_layout.addWidget(nav_hint)
        self.navigation = QListWidget()
        self.navigation.setObjectName("navigation")
        nav_layout.addWidget(self.navigation, 1)
        self.nav_database = QLabel("Đang kiểm tra PostgreSQL…")
        self.nav_database.setObjectName("navHint")
        self.nav_database.setWordWrap(True)
        nav_layout.addWidget(self.nav_database)
        self.stack = QStackedWidget()
        layout.addWidget(self.nav_panel)
        layout.addWidget(self.stack, 1)
        self._build_dashboard()
        self._build_projects()
        self._build_tasks()
        self._build_room()
        self._build_git()
        self._build_approvals()
        self._build_logs()
        self._build_settings()
        self.navigation.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.navigation.setCurrentRow(0)
        self.statusBar().showMessage("Đang kiểm tra kết nối PostgreSQL…")
        self.environment.setText("Để kiểm tra Git, Codex và dịch vụ web, mở Cài đặt rồi chọn Kiểm tra công cụ.")
        self._connect_database()
        self.apply_theme()

    def _add_page(self, title: str, description: str = "") -> QVBoxLayout:
        widget, layout = page(title, description)
        self.navigation.addItem(title)
        self.stack.addWidget(widget)
        return layout

    def _search(self, placeholder: str, target: QTableWidget, layout: QHBoxLayout) -> None:
        search = QLineEdit()
        search.setPlaceholderText(placeholder)
        search.setClearButtonEnabled(True)
        search.setMaximumWidth(360)
        target.setProperty("filterQuery", "")
        self.search_inputs[target] = search
        search.textChanged.connect(lambda value: self.filter_table(target, value))
        layout.addWidget(search, 1)

    @staticmethod
    def filter_table(view: QTableWidget, query: str) -> None:
        filter_rows(view, query)

    def _metric_card(self, title: str, key: str, layout: QGridLayout, row: int, column: int) -> QLabel:
        card = QFrame()
        card.setObjectName("metricCard")
        card_layout = QVBoxLayout(card)
        label = QLabel(title)
        label.setObjectName("metricLabel")
        value = QLabel("—")
        value.setObjectName("metricValue")
        setattr(self, f"metric_{key}", value)
        card_layout.addWidget(label)
        card_layout.addWidget(value)
        layout.addWidget(card, row, column)
        return value

    def _run_db(self, action: Callable[[object], object]) -> object | None:
        if self.factory is None:
            self._error("PostgreSQL chưa sẵn sàng. Hãy cấu hình kết nối trong Cài đặt và chạy migration.")
            return None
        try:
            with session_scope(self.factory) as session:
                return action(session)
        except (SQLAlchemyError, ValueError, RuntimeError) as exc:
            logger.exception("Database operation failed")
            self._error(redact(str(exc)))
            return None

    def _error(self, message: str) -> None:
        QMessageBox.warning(self, "AI Agent Room", message)

    def _start_worker(self, action: Callable[[], object], done: Callable[[object], None]) -> Worker:
        worker = Worker(action, self)
        self.workers.append(worker)
        worker.succeeded.connect(done)
        worker.failed.connect(self._error)
        worker.finished.connect(lambda: self.workers.remove(worker))
        worker.start()
        return worker

    def closeEvent(self, event) -> None:
        if any(worker.isRunning() for worker in self.workers):
            self.cancel_codex()
            self.statusBar().showMessage("Đang chờ các thao tác nền dừng trước khi đóng ứng dụng…")
            event.ignore()
        else:
            if self.engine is not None:
                self.engine.dispose()
            event.accept()

    def _connect_database(self) -> None:
        try:
            if self.engine is not None:
                self.engine.dispose()
            self.engine = make_engine(database_url(self.settings))
            okay, detail = test_connection(self.engine)
            if not okay:
                self.factory = None
                self._clear_database_views()
                self.db_status.setText(f"PostgreSQL: Ngoại tuyến · {detail}")
                self.nav_database.setText("● PostgreSQL ngoại tuyến")
                self.setup_hint.setVisible(True)
                self.statusBar().showMessage("PostgreSQL ngoại tuyến · Hãy cấu hình kết nối trong Cài đặt")
                return
            if not inspect(self.engine).has_table("alembic_version"):
                self.factory = None
                self._clear_database_views()
                self.db_status.setText("PostgreSQL: Đã kết nối · Cần chạy migration")
                self.nav_database.setText("● Đã kết nối · Cần migration")
                self.setup_hint.setText("Kết nối đã sẵn sàng. Chọn Cài đặt → Chạy migration để tạo cấu trúc dữ liệu, sau đó khởi động lại kết nối.")
                self.setup_hint.setVisible(True)
                self.statusBar().showMessage("Đã kết nối PostgreSQL · Hãy chạy migration trong Cài đặt")
                return
            self.factory = make_session_factory(self.engine)
            self.db_status.setText("PostgreSQL: Đã kết nối")
            self.nav_database.setText("● PostgreSQL đã kết nối")
            self.setup_hint.setVisible(False)
            self.statusBar().showMessage("Đã kết nối PostgreSQL")
            self.refresh_all()
        except Exception as exc:
            self.factory = None
            self._clear_database_views()
            self.db_status.setText(f"PostgreSQL: Ngoại tuyến · {redact(str(exc))}")
            self.nav_database.setText("● PostgreSQL ngoại tuyến")
            self.setup_hint.setVisible(True)
            self.statusBar().showMessage("Không thể kết nối PostgreSQL")

    def _clear_database_views(self) -> None:
        for view in (self.projects, self.tasks, self.recent_tasks, self.room_history, self.approvals, self.audit):
            fill(view, [])
        self.git_project.clear()
        self.room_task.clear()
        for key in ("projects", "tasks", "execution", "reviews", "completed", "blocked"):
            getattr(self, f"metric_{key}").setText("—")
        self.counts.setText("Dữ liệu tổng quan sẽ hiển thị khi PostgreSQL sẵn sàng.")
        self.recent_hint.setVisible(False)

    def _build_dashboard(self) -> None:
        layout = self._add_page("Tổng quan", "Theo dõi tiến độ và tiếp tục công việc gần đây.")
        self.db_status = QLabel("PostgreSQL: Đang kiểm tra")
        self.db_status.setObjectName("connectionStatus")
        self.db_status.setWordWrap(True)
        self.environment = QLabel("")
        self.environment.setWordWrap(True)
        self.counts = QLabel("Chưa có kết nối cơ sở dữ liệu")
        self.counts.setWordWrap(True)
        self.counts.setObjectName("emptyState")
        self.setup_hint = QLabel(
            "Để bắt đầu, cấu hình PostgreSQL trong Cài đặt, kiểm tra kết nối rồi chạy migration. "
            "Sau đó tạo dự án và thêm công việc đầu tiên."
        )
        self.setup_hint.setObjectName("setupHint")
        self.setup_hint.setWordWrap(True)
        self.setup_hint.setVisible(False)
        metrics = QGridLayout()
        metrics.setSpacing(12)
        self._metric_card("DỰ ÁN", "projects", metrics, 0, 0)
        self._metric_card("TỔNG CÔNG VIỆC", "tasks", metrics, 0, 1)
        self._metric_card("ĐANG THỰC HIỆN", "execution", metrics, 0, 2)
        self._metric_card("CHỜ DUYỆT / NGHIỆM THU", "reviews", metrics, 0, 3)
        self._metric_card("HOÀN THÀNH", "completed", metrics, 1, 0)
        self._metric_card("TẠM DỪNG / THẤT BẠI", "blocked", metrics, 1, 1)
        metrics.setColumnStretch(2, 1)
        metrics.setColumnStretch(3, 1)
        recent_title = QLabel("Công việc cập nhật gần đây")
        recent_title.setObjectName("sectionTitle")
        self.recent_tasks = table(["ID", "Mã", "Tiêu đề", "Dự án", "Trạng thái", "Cập nhật"])
        self.recent_tasks.setColumnHidden(0, True)
        self.recent_tasks.setMinimumHeight(160)
        self.recent_tasks.doubleClicked.connect(lambda _index: self.open_recent_task())
        self.recent_hint = QLabel("Chưa có công việc. Tạo dự án và công việc đầu tiên để bắt đầu.")
        self.recent_hint.setObjectName("emptyState")
        self.recent_hint.setVisible(False)
        layout.addWidget(self.db_status)
        layout.addLayout(metrics)
        layout.addWidget(self.setup_hint)
        layout.addWidget(self.counts)
        layout.addWidget(self.environment)
        controls = QHBoxLayout()
        button("＋ Tạo dự án", self.add_project, controls)
        button("＋ Tạo công việc", self.add_task, controls)
        button("Mở Cài đặt", lambda: self.navigation.setCurrentRow(7), controls)
        button("Làm mới", self.refresh_all, controls)
        layout.addLayout(controls)
        layout.addWidget(recent_title)
        layout.addWidget(self.recent_tasks, 1)
        layout.addWidget(self.recent_hint)
        layout.addStretch()

    def _build_projects(self) -> None:
        layout = self._add_page("Dự án", "Quản lý repository, đường dẫn làm việc và thông tin từng dự án.")
        self.projects = table(["ID", "Mã", "Tên dự án", "Trạng thái", "Repository", "Thư mục cục bộ"])
        layout.addWidget(self.projects)
        controls = QHBoxLayout()
        self._search("Tìm theo mã, tên hoặc repository…", self.projects, controls)
        button("＋ Tạo dự án", self.add_project, controls)
        button("Sửa dự án", self.edit_project, controls)
        button("Làm mới", self.refresh_projects, controls)
        layout.addLayout(controls)

    def _build_tasks(self) -> None:
        layout = self._add_page("Công việc", "Theo dõi trạng thái, mức ưu tiên, người phụ trách và bằng chứng kiểm thử.")
        self.tasks = table(["ID", "Mã", "Tiêu đề", "Dự án", "Ưu tiên", "Trạng thái", "Phụ trách"])
        layout.addWidget(self.tasks)
        search_row = QHBoxLayout()
        self._search("Tìm theo mã, tiêu đề, dự án hoặc trạng thái…", self.tasks, search_row)
        layout.addLayout(search_row)
        controls = QHBoxLayout()
        button("＋ Tạo công việc", self.add_task, controls)
        button("Sửa", self.edit_task, controls)
        button("Đổi trạng thái", self.change_task_status, controls)
        button("Đính kèm kết quả test", self.attach_test_evidence, controls)
        button("Lịch sử", self.task_history, controls)
        button("Làm mới", self.refresh_tasks, controls)
        layout.addLayout(controls)

    def _build_room(self) -> None:
        layout = self._add_page("Phòng AI", "Tạo prompt bàn giao thủ công hoặc chạy Codex ở chế độ chỉ đọc.")
        role_hint = QLabel("ChatGPT: yêu cầu · Claude: lập kế hoạch · Codex: phân tích chỉ đọc · Gemini: đánh giá độc lập")
        role_hint.setWordWrap(True)
        layout.addWidget(role_hint)
        self.room_task = QComboBox()
        searchable_combo(self.room_task, "Tìm công việc theo mã hoặc tiêu đề…")
        self.room_agent = QComboBox()
        self.room_agent.addItems(["ChatGPT", "Claude", "Gemini"])
        self.room_online = QLabel("Dịch vụ web: chưa kiểm tra")
        self.prompt = QPlainTextEdit()
        self.prompt.setPlaceholderText("Nhập mục tiêu, bối cảnh, giới hạn và định dạng kết quả mong muốn…")
        self.prompt.setMinimumHeight(110)
        layout.addWidget(QLabel("Công việc"))
        layout.addWidget(self.room_task)
        layout.addWidget(QLabel("Tác nhân AI"))
        layout.addWidget(self.room_agent)
        layout.addWidget(self.room_online)
        layout.addWidget(self.prompt)
        controls = QHBoxLayout()
        button("Sao chép prompt & tạo bàn giao", self.handoff, controls)
        button("Mở website chính thức", self.open_agent_website, controls)
        button("Lưu phản hồi", self.complete_handoff, controls)
        button("Chạy Codex chỉ đọc", self.codex_analysis, controls)
        button("Hủy tác vụ đang chạy", self.cancel_codex, controls)
        layout.addLayout(controls)
        self.room_history = table(["Lần chạy", "Công việc", "Tác nhân", "Chế độ", "Trạng thái", "Bắt đầu"])
        self.room_history.setMinimumHeight(160)
        layout.addWidget(self.room_history)

    def _build_git(self) -> None:
        layout = self._add_page("Repository", "Kiểm tra trạng thái Git chỉ đọc hoặc yêu cầu phê duyệt thao tác clone.")
        self.git_project = QComboBox()
        searchable_combo(self.git_project, "Tìm dự án…")
        layout.addWidget(self.git_project)
        controls = QHBoxLayout()
        button("Kiểm tra repository", self.inspect_git, controls)
        button("Yêu cầu duyệt clone", self.ask_clone, controls)
        layout.addLayout(controls)
        self.git_output = QPlainTextEdit()
        self.git_output.setReadOnly(True)
        self.git_output.setPlaceholderText("Kết quả kiểm tra repository hoặc thực thi đã duyệt sẽ hiển thị ở đây.")
        layout.addWidget(self.git_output)

    def _build_approvals(self) -> None:
        layout = self._add_page("Phê duyệt", "Xem phạm vi và rủi ro trước khi phê duyệt thao tác có thể thay đổi repository.")
        self.approvals = table(["ID", "Công việc", "Thao tác", "Rủi ro", "Trạng thái", "Người duyệt"])
        layout.addWidget(self.approvals)
        search_row = QHBoxLayout()
        self._search("Lọc theo công việc, thao tác hoặc trạng thái…", self.approvals, search_row)
        layout.addLayout(search_row)
        controls = QHBoxLayout()
        button("Yêu cầu thực thi", self.ask_execution, controls)
        button("Xem & quyết định", self.review_approval, controls)
        button("Thực thi đã duyệt", self.execute_selected_approval, controls)
        button("Làm mới", self.refresh_approvals, controls)
        layout.addLayout(controls)

    def _build_logs(self) -> None:
        layout = self._add_page("Nhật ký", "Lịch sử thao tác được lưu để truy vết và kiểm tra lại.")
        self.audit = table(["ID", "Công việc", "Sự kiện", "Người thực hiện", "Thời gian"])
        layout.addWidget(self.audit)
        controls = QHBoxLayout()
        self._search("Lọc theo sự kiện, người thực hiện hoặc mã công việc…", self.audit, controls)
        button("Làm mới", self.refresh_audit, controls)
        layout.addLayout(controls)

    def _build_settings(self) -> None:
        layout = self._add_page("Cài đặt", "Cấu hình PostgreSQL và công cụ cục bộ. Mật khẩu chỉ đọc từ biến môi trường.")
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self.setting_inputs: dict[str, QLineEdit] = {}
        for key, label, default in (
            ("db_host", "Máy chủ PostgreSQL", "127.0.0.1"),
            ("db_port", "Cổng PostgreSQL", "5432"),
            ("db_name", "Tên database", "ai_agent_room"),
            ("db_user", "Tài khoản", "ai_agent_user"),
            ("workspace", "Thư mục workspace", str(Path.home())),
            ("git_path", "Đường dẫn Git", "git"),
            ("codex_path", "Đường dẫn Codex", "codex"),
            ("log_dir", "Thư mục log", str(APP_HOME / "logs")),
        ):
            control = QLineEdit(str(self.settings.get(key, default)))
            self.setting_inputs[key] = control
            form.addRow(label, control)
        self.theme = QComboBox()
        self.theme.addItem("Tối", "dark")
        self.theme.addItem("Sáng", "light")
        self.theme.setCurrentIndex(max(0, self.theme.findData(self.settings.get("theme", "dark"))))
        form.addRow("Giao diện", self.theme)
        layout.addLayout(form)
        secret_hint = QLabel("Đặt AI_AGENT_ROOM_DB_PASSWORD trong môi trường khởi chạy. Mật khẩu không được lưu trong tệp cài đặt.")
        secret_hint.setObjectName("setupHint")
        secret_hint.setWordWrap(True)
        layout.addWidget(secret_hint)
        controls = QHBoxLayout()
        button("Chọn thư mục workspace", self.browse_workspace, controls)
        button("Lưu & kiểm tra kết nối", self.save_and_test, controls)
        button("Chạy migration", self.run_migrations, controls)
        button("Kiểm tra công cụ", self.check_tools, controls)
        layout.addLayout(controls)
        self.tool_status = QLabel("Chưa kiểm tra. Chọn ‘Kiểm tra công cụ’ để dò Git, Codex và dịch vụ web.")
        self.tool_status.setWordWrap(True)
        layout.addWidget(self.tool_status)
        layout.addStretch()

    def browse_workspace(self) -> None:
        directory = QFileDialog.getExistingDirectory(self, "Chọn thư mục workspace", self.setting_inputs["workspace"].text())
        if directory:
            self.setting_inputs["workspace"].setText(directory)

    def save_and_test(self) -> None:
        self.settings = {key: value.text().strip() for key, value in self.setting_inputs.items()}
        self.settings["theme"] = self.theme.currentData()
        save_settings(self.settings)
        self._connect_database()
        self.check_tools()
        self.apply_theme()

    def run_migrations(self) -> None:
        self.statusBar().showMessage("Đang chạy migration PostgreSQL…")
        def done(_result):
            self._connect_database()
            self.statusBar().showMessage("Đã chạy migration")
        self._start_worker(migrate, done)

    def check_tools(self) -> None:
        if self.tool_check_running:
            return
        self.tool_check_running = True
        git_path = self.setting_inputs["git_path"].text()
        codex_path = self.setting_inputs["codex_path"].text()
        git = shutil.which(git_path)
        self.tool_status.setText(f"Git: {'sẵn sàng' if git else 'chưa tìm thấy'} · Codex: đang kiểm tra…")
        def done(result):
            codex_detail, online = result
            self.online_status = online
            status_text = " · ".join(f"{name}: {'trực tuyến' if available else 'ngoại tuyến'}" for name, available in online.items())
            self.tool_status.setText(f"Git: {'sẵn sàng' if git else 'chưa tìm thấy'} · Codex: {codex_detail} · {status_text}")
            self.environment.setText(self.tool_status.text())
            self.room_online.setText(status_text)
        def action():
            codex_detail = probe(codex_path)[1]
            online = {name: service_reachable(host) for name, host in (("GitHub", "github.com"), ("ChatGPT", "chatgpt.com"), ("Claude", "claude.ai"), ("Gemini", "gemini.google.com"))}
            return codex_detail, online
        worker = self._start_worker(action, done)
        worker.finished.connect(lambda: setattr(self, "tool_check_running", False))

    def apply_theme(self) -> None:
        dark = self.settings.get("theme", "dark") != "light"
        if dark:
            colors = {
                "window": "#111827", "panel": "#172033", "surface": "#1f2a3d", "surface_alt": "#26344b",
                "text": "#edf2fa", "muted": "#a7b4c8", "border": "#34445f", "accent": "#6ea8fe",
                "accent_hover": "#8dbaff", "selection": "#284b79",
            }
        else:
            colors = {
                "window": "#f4f6fa", "panel": "#ffffff", "surface": "#ffffff", "surface_alt": "#f1f5fb",
                "text": "#182230", "muted": "#5b6878", "border": "#d6deea", "accent": "#1769d2",
                "accent_hover": "#0d56b5", "selection": "#dbeafe",
            }
        self.setStyleSheet(f"""
            QWidget {{ background: {colors['window']}; color: {colors['text']}; font-size: 10pt; }}
            QWidget#navigationPanel {{ background: {colors['panel']}; border-right: 1px solid {colors['border']}; }}
            QLabel#brand {{ color: {colors['accent']}; font-size: 14pt; font-weight: 800; letter-spacing: 1px; }}
            QLabel#navHint, QLabel#subtitle {{ color: {colors['muted']}; }}
            QLabel#subtitle {{ font-size: 10pt; padding-bottom: 4px; }}
            QLabel#heading {{ font-size: 22pt; font-weight: 700; }}
            QLabel#sectionTitle {{ font-size: 12pt; font-weight: 650; padding-top: 4px; }}
            QLabel#connectionStatus {{ background: {colors['surface']}; border: 1px solid {colors['border']}; border-radius: 8px; padding: 12px; font-weight: 600; }}
            QLabel#setupHint {{ background: {colors['selection']}; border-radius: 8px; padding: 12px; }}
            QLabel#emptyState {{ color: {colors['muted']}; }}
            QFrame#metricCard {{ background: {colors['surface']}; border: 1px solid {colors['border']}; border-radius: 10px; }}
            QLabel#metricLabel {{ color: {colors['muted']}; font-size: 9pt; font-weight: 600; }}
            QLabel#metricValue {{ color: {colors['accent']}; font-size: 23pt; font-weight: 700; }}
            QListWidget#navigation {{ background: transparent; border: 0; outline: 0; padding-top: 18px; }}
            QListWidget#navigation::item {{ padding: 11px 10px; border-radius: 6px; margin: 2px 0; }}
            QListWidget#navigation::item:selected {{ background: {colors['selection']}; color: {colors['accent']}; font-weight: 600; }}
            QListWidget#navigation::item:hover:!selected {{ background: {colors['surface_alt']}; }}
            QLineEdit, QPlainTextEdit, QTableWidget, QComboBox {{ background: {colors['surface']}; border: 1px solid {colors['border']}; border-radius: 6px; padding: 7px; selection-background-color: {colors['selection']}; }}
            QTableWidget {{ alternate-background-color: {colors['surface_alt']}; padding: 4px; }}
            QHeaderView::section {{ background: {colors['surface_alt']}; border: 0; border-bottom: 1px solid {colors['border']}; padding: 8px; font-weight: 600; }}
            QPushButton {{ background: {colors['surface_alt']}; border: 1px solid {colors['border']}; border-radius: 6px; padding: 8px 12px; min-height: 20px; }}
            QPushButton:hover {{ border-color: {colors['accent']}; color: {colors['accent_hover']}; }}
            QPushButton:pressed {{ background: {colors['selection']}; }}
            QStatusBar {{ background: {colors['panel']}; color: {colors['muted']}; }}
            QDialogButtonBox QPushButton {{ min-width: 86px; }}
        """)

    def refresh_all(self) -> None:
        if self.factory is None:
            return
        def load_counts(session):
            counts = dashboard_counts(session)
            self.metric_projects.setText(str(counts["projects"]))
            self.metric_tasks.setText(str(counts["tasks"]))
            self.metric_execution.setText(str(counts["execution"]))
            self.metric_reviews.setText(str(counts["human_review"] + counts["human_acceptance"]))
            self.metric_completed.setText(str(counts["completed"]))
            self.metric_blocked.setText(str(counts.get("paused", 0) + counts["failed"]))
            self.counts.setText(
                f"Mới tạo: {counts['created']} · Lập kế hoạch: {counts['planning']} · "
                f"Kiểm thử: {counts['testing']} · Gemini đánh giá: {counts['gemini_review']} · Đã hủy: {counts['cancelled']}"
            )
        self._run_db(load_counts)
        self.refresh_recent_tasks()
        self.refresh_projects()
        self.refresh_tasks()
        self.refresh_approvals()
        self.refresh_room()
        self.refresh_audit()

    def refresh_recent_tasks(self) -> None:
        def load(session):
            rows = session.execute(
                select(Task, Project.project_code, Project.name)
                .join(Project, Project.id == Task.project_id)
                .order_by(Task.updated_at.desc(), Task.id.desc())
                .limit(8)
            ).all()
            fill(self.recent_tasks, [[task.id, task.task_code, task.title, f"{project_code} · {project_name}", label_for(task.status), task.updated_at] for task, project_code, project_name in rows])
            self.recent_hint.setVisible(not rows)
        self._run_db(load)

    def open_recent_task(self) -> None:
        task_id = selected_id(self.recent_tasks)
        if task_id is None:
            return
        self.navigation.setCurrentRow(2)
        self.search_inputs[self.tasks].clear()
        for row in range(self.tasks.rowCount()):
            if self.tasks.item(row, 0) and self.tasks.item(row, 0).text() == str(task_id):
                self.tasks.setCurrentCell(row, 1)
                self.tasks.scrollToItem(self.tasks.item(row, 1))
                break

    def refresh_projects(self) -> None:
        def action(session):
            projects = session.scalars(select(Project).order_by(Project.id.desc())).all()
            fill(self.projects, [[p.id, p.project_code, p.name, label_for(p.status), p.repository_url or "", p.local_path or ""] for p in projects])
            self.git_project.clear()
            for p in projects:
                self.git_project.addItem(f"{p.project_code}: {p.name}", p.id)
        self._run_db(action)

    def add_project(self) -> None:
        dialog = EntryDialog("Tạo dự án", [("code", "Mã dự án"), ("name", "Tên dự án"), ("repository_url", "Repository URL"), ("local_path", "Đường dẫn repository"), ("description", "Mô tả / mục tiêu")], self)
        dialog.inputs["code"].setPlaceholderText("Ví dụ: AI-ROOM")
        dialog.inputs["name"].setPlaceholderText("Tên dễ nhận biết")
        dialog.inputs["local_path"].setPlaceholderText("Đường dẫn nằm bên trong workspace đã cấu hình")
        if dialog.exec() == QDialog.DialogCode.Accepted:
            values = dialog.values()
            self._run_db(lambda s: create_project(s, values["code"], values["name"], values["description"], values["repository_url"], values["local_path"]))
            self.refresh_projects()
            self.refresh_all()

    def edit_project(self) -> None:
        project_id = selected_id(self.projects)
        if project_id is None:
            self._error("Chọn một dự án trong bảng trước.")
            return
        dialog = EntryDialog("Chỉnh sửa dự án", [("name", "Tên dự án"), ("repository_url", "Repository URL"), ("local_path", "Đường dẫn repository"), ("description", "Mô tả / mục tiêu")], self)
        def prepare(session):
            project = session.get(Project, project_id)
            if project:
                for key in dialog.inputs:
                    dialog.set_value(key, getattr(project, key) or "")
        self._run_db(prepare)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            values = dialog.values()
            def update(session):
                project = session.get(Project, project_id)
                if project:
                    for key, value in values.items():
                        setattr(project, key, value or None if key != "name" else value)
            self._run_db(update)
            self.refresh_projects()

    def refresh_tasks(self) -> None:
        def action(session):
            pairs = session.execute(select(Task, Project.project_code, Project.name).join(Project, Project.id == Task.project_id).order_by(Task.id.desc())).all()
            fill(self.tasks, [[t.id, t.task_code, t.title, f"{project_code} · {project_name}", label_for(t.priority, PRIORITY_LABELS), label_for(t.status), t.assigned_agent or ""] for t, project_code, project_name in pairs])
            for row, (task, _project_code, _project_name) in enumerate(pairs):
                self.tasks.item(row, 5).setData(Qt.ItemDataRole.UserRole, task.status)
            self.room_task.clear()
            for task, _project_code, _project_name in pairs:
                self.room_task.addItem(f"{task.task_code}: {task.title}", task.id)
        self._run_db(action)

    def _project_choices(self) -> list[tuple[int, str]]:
        return self._run_db(lambda session: [
            (project.id, f"{project.project_code} · {project.name}")
            for project in session.scalars(select(Project).order_by(Project.project_code)).all()
        ]) or []

    def _task_choices(self, project_id: int | None = None) -> list[tuple[int, str]]:
        def load(session):
            query = select(Task, Project.project_code, Project.name).join(Project, Project.id == Task.project_id).order_by(Task.id.desc())
            if project_id is not None:
                query = query.where(Task.project_id == project_id)
            return [(task.id, f"{task.task_code} · {task.title} ({project_code} · {project_name})") for task, project_code, project_name in session.execute(query).all()]
        return self._run_db(load) or []

    def _choose_task(self, title: str, project_id: int | None = None) -> int | None:
        choices = self._task_choices(project_id)
        if not choices:
            self._error("Chưa có công việc phù hợp. Hãy tạo công việc trước rồi thử lại.")
            return None
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        form = QFormLayout(dialog)
        task_combo = QComboBox()
        searchable_combo(task_combo, "Tìm theo mã, tiêu đề hoặc dự án…")
        for task_id, label in choices:
            task_combo.addItem(label, task_id)
        form.addRow("Công việc", task_combo)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        return task_combo.currentData() if dialog.exec() == QDialog.DialogCode.Accepted else None

    def add_task(self) -> None:
        projects = self._project_choices()
        if not projects:
            self._error("Hãy tạo dự án trước khi thêm công việc.")
            self.navigation.setCurrentRow(1)
            return
        dialog = TaskDialog(projects, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            values = dialog.values()
            if not values["project_id"] or not values["code"] or not values["title"]:
                self._error("Hãy chọn dự án và nhập mã cùng tiêu đề công việc.")
                return
            self._run_db(lambda s: create_task(s, int(values["project_id"]), str(values["code"]), str(values["title"]), str(values["description"]), str(values["priority"])))
            self.refresh_all()

    def edit_task(self) -> None:
        task_id = selected_id(self.tasks)
        if task_id is None:
            self._error("Chọn một công việc trong bảng trước.")
            return
        task = self._run_db(lambda session: session.get(Task, task_id))
        if task is None:
            return
        dialog = TaskDialog(self._project_choices(), self, task)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            values = dialog.values()
            if not values["title"]:
                self._error("Tiêu đề công việc không được để trống.")
                return
            def update(session):
                task = session.get(Task, task_id)
                if task:
                    task.title = str(values["title"])
                    task.description = str(values["description"])
                    task.priority = str(values["priority"])
                    task.assigned_agent = values["assigned_agent"]
            self._run_db(update)
            self.refresh_tasks()

    def change_task_status(self) -> None:
        task_id = selected_id(self.tasks)
        if task_id is None:
            self._error("Chọn một công việc trong bảng trước.")
            return
        old = self.tasks.item(self.tasks.currentRow(), 5).data(Qt.ItemDataRole.UserRole)
        choices = sorted(TRANSITIONS.get(old, set()))
        if not choices:
            self._error("Công việc này không còn trạng thái tiếp theo khả dụng.")
            return
        display_choices = [label_for(value) for value in choices]
        target_label, accepted = QInputDialog.getItem(self, "Đổi trạng thái công việc", f"Trạng thái hiện tại: {label_for(old)}", display_choices, 0, False)
        if not accepted:
            return
        target = choices[display_choices.index(target_label)]
        evidence = ""
        if target == "completed":
            has_test_result = self._run_db(lambda session: session.scalar(select(Artifact.id).where(Artifact.task_id == task_id, Artifact.artifact_type == "test_result").limit(1)) is not None)
            if not has_test_result:
                self._error("Hãy đính kèm tệp kết quả kiểm thử trước khi chuyển công việc sang Hoàn thành.")
                return
            evidence, accepted = QInputDialog.getMultiLineText(self, "Ghi chú nghiệm thu", "Tóm tắt kết quả kiểm thử và quyết định nghiệm thu")
            if not accepted:
                return
        self._run_db(lambda s: change_status(s, task_id, target, "human", evidence=evidence))
        self.refresh_all()

    def task_history(self) -> None:
        task_id = selected_id(self.tasks)
        if task_id is None:
            self._error("Chọn một công việc trong bảng trước.")
            return
        def action(session):
            events = session.scalars(select(AuditEvent).where(AuditEvent.task_id == task_id).order_by(AuditEvent.id)).all()
            QMessageBox.information(self, "Lịch sử công việc", "\n".join(f"{e.created_at} · {e.event_type}: {e.event_payload}" for e in events) or "Chưa có sự kiện nào.")
        self._run_db(action)

    def attach_test_evidence(self) -> None:
        task_id = selected_id(self.tasks)
        if task_id is None:
            self._error("Chọn một công việc trong bảng trước.")
            return
        path, _filter = QFileDialog.getOpenFileName(self, "Chọn tệp kết quả kiểm thử", "", "Tệp báo cáo (*.txt *.log *.json *.xml *.html *.md *.pdf);;Tất cả tệp (*.*)")
        if path:
            artifact = self._run_db(lambda s: attach_test_result(s, task_id, path))
            if artifact:
                self.statusBar().showMessage(f"Đã lưu bằng chứng kiểm thử · SHA-256: {artifact.checksum}")

    def refresh_room(self) -> None:
        def load(session):
            rows = session.execute(select(AgentRun, Task.task_code).join(Task, Task.id == AgentRun.task_id).order_by(AgentRun.id.desc()).limit(100)).all()
            fill(self.room_history, [[run.id, task_code, run.agent_name, label_for(run.execution_mode, {"manual": "Bàn giao thủ công", "read-only": "Chỉ đọc"}), label_for(run.status), run.started_at] for run, task_code in rows])
        self._run_db(load)

    def handoff(self) -> None:
        task_id = self.room_task.currentData()
        if task_id is None:
            self._error("Hãy tạo hoặc chọn công việc trước khi bàn giao cho AI.")
            return
        prompt = self.prompt.toPlainText().strip()
        agent = self.room_agent.currentText()
        if not prompt:
            self._error("Nhập prompt trước khi tạo bàn giao.")
            return
        result = self._run_db(lambda s: create_handoff(s, task_id, agent, prompt))
        if result:
            QApplication.clipboard().setText(prompt)
            self.refresh_room()
            self.statusBar().showMessage(f"Đã sao chép prompt cho {agent} · Lần chạy #{result.id} đang chờ phản hồi")

    def open_agent_website(self) -> None:
        webbrowser.open(OFFICIAL_URLS[self.room_agent.currentText()])

    def complete_handoff(self) -> None:
        run_id = selected_id(self.room_history)
        if run_id is None:
            self._error("Chọn một lần bàn giao trong lịch sử trước.")
            return
        run_state = self._run_db(lambda session: (run.execution_mode, run.status) if (run := session.get(AgentRun, run_id)) else None)
        if run_state != ("manual", "waiting"):
            self._error("Chỉ lưu được phản hồi cho lần bàn giao thủ công đang chờ.")
            return
        response, accepted = QInputDialog.getMultiLineText(self, "Lưu phản hồi AI", "Dán phản hồi của tác nhân AI")
        if accepted and response.strip():
            self._run_db(lambda s: record_response(s, run_id, response))
            self.refresh_room()

    def codex_analysis(self) -> None:
        if self.codex_cancel is not None:
            self._error("Đang có một thao tác AI hoặc repository chạy. Hãy chờ hoặc hủy trước khi chạy tiếp.")
            return
        task_id = self.room_task.currentData()
        prompt = self.prompt.toPlainText().strip()
        if not task_id or not prompt:
            self._error("Chọn công việc và nhập prompt trước khi chạy Codex.")
            return
        def lookup(session):
            task = session.get(Task, task_id)
            if task is None:
                raise ValueError("Không tìm thấy công việc đã chọn.")
            project = session.get(Project, task.project_id)
            if project is None:
                raise ValueError("Không tìm thấy dự án của công việc.")
            return project.local_path
        path = self._run_db(lookup)
        if not path:
            self._error("Dự án cần có đường dẫn repository cục bộ trong mục Dự án.")
            return
        workspace = self.settings.get("workspace", str(Path.home()))
        executable = self.settings.get("codex_path", "codex")
        self.statusBar().showMessage("Codex đang phân tích ở chế độ chỉ đọc…")
        cancel_event = threading.Event()
        self.codex_cancel = cancel_event
        def done(response):
            def save(session):
                run = AgentRun(task_id=task_id, agent_name="Codex", execution_mode="read-only", prompt_text=prompt, response_text=response, status="completed")
                session.add(run)
            self._run_db(save)
            self.refresh_room()
            self.git_output.setPlainText(response)
            self.statusBar().showMessage("Codex đã hoàn tất phân tích chỉ đọc")
        worker = self._start_worker(lambda: run_readonly(prompt, path, workspace, executable, cancel=cancel_event), done)
        worker.finished.connect(lambda: setattr(self, "codex_cancel", None))

    def cancel_codex(self) -> None:
        if self.codex_cancel is not None:
            self.codex_cancel.set()
            self.statusBar().showMessage("Đang yêu cầu hủy tác vụ…")

    def inspect_git(self) -> None:
        project_id = self.git_project.currentData()
        if project_id is None:
            self._error("Tạo và chọn dự án có repository trước khi kiểm tra.")
            return
        path = self._run_db(lambda s: (project.local_path if (project := s.get(Project, project_id)) else None))
        if not path:
            self._error("Dự án cần có đường dẫn repository cục bộ trong mục Dự án.")
            return
        self.git_output.setPlainText("Đang kiểm tra repository…")
        workspace = self.settings.get("workspace", str(Path.home()))
        git_path = self.settings.get("git_path", "git")
        def done(snapshot):
            labels = {"branch": "Nhánh", "commit": "Commit", "status": "Thay đổi chưa commit"}
            self.git_output.setPlainText("\n".join(f"{labels.get(key, key)}: {value}" for key, value in snapshot.items()))
            self._run_db(lambda s: s.add(RepositorySnapshot(project_id=project_id, branch_name=snapshot["branch"], commit_sha=snapshot["commit"], working_tree_status=snapshot["status"])))
        self._start_worker(lambda: inspect_repository(path, workspace, git_path), done)

    def ask_clone(self) -> None:
        project_id = self.git_project.currentData()
        if project_id is None:
            self._error("Tạo dự án và chọn repository trước khi yêu cầu clone.")
            return
        task_id = self._choose_task("Chọn công việc liên quan đến yêu cầu clone", project_id)
        if task_id is None:
            return
        def action(session):
            project = session.get(Project, project_id)
            task = session.get(Task, task_id)
            if project is None or task is None or task.project_id != project_id or not project.repository_url or not project.local_path:
                raise ValueError("Công việc, URL repository và thư mục đích phải thuộc cùng một dự án.")
            request_approval(session, task_id, "clone", {"url": project.repository_url, "destination": project.local_path}, "medium", "human")
        self._run_db(action)
        self.refresh_approvals()

    def refresh_approvals(self) -> None:
        def load(session):
            rows = session.execute(select(Approval, Task.task_code).join(Task, Task.id == Approval.task_id).order_by(Approval.id.desc())).all()
            fill(self.approvals, [[a.id, code, label_for(a.requested_action, {"execute": "Thực thi", "clone": "Clone"}), label_for(a.risk_level, {"low": "Thấp", "medium": "Trung bình", "high": "Cao"}), label_for(a.status), a.reviewer or ""] for a, code in rows])
        self._run_db(load)

    def ask_execution(self) -> None:
        task_id = self._choose_task("Chọn công việc cần yêu cầu thực thi")
        if task_id is None:
            return
        dialog = EntryDialog("Chi tiết yêu cầu thực thi", [("scope", "Phạm vi thay đổi"), ("prompt", "Hướng dẫn chính xác cho Codex")], self)
        dialog.inputs["scope"].setPlaceholderText("Repository, nhánh dự kiến, tệp liên quan và giới hạn thay đổi…")
        dialog.inputs["prompt"].setPlaceholderText("Mô tả kết quả cần đạt, yêu cầu kiểm tra và tiêu chí hoàn tất…")
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        values = dialog.values()
        scope, prompt = values["scope"], values["prompt"]
        if not scope or not prompt:
            self._error("Cả phạm vi và hướng dẫn thực thi đều cần được điền.")
            return
        def lookup(session):
            task = session.get(Task, task_id)
            if task is None or task.task_code == "TASK-001":
                raise ValueError("Không tìm thấy công việc hoặc công việc này được cấu hình chỉ đọc.")
            project = session.get(Project, task.project_id)
            if not project or not project.local_path:
                raise ValueError("Dự án cần có repository cục bộ.")
            return project.local_path, project.repository_url
        project_info = self._run_db(lookup)
        if not project_info:
            return
        path, repository_url = project_info
        workspace = self.settings.get("workspace", str(Path.home()))
        git_path = self.settings.get("git_path", "git")
        def done(snapshot):
            if snapshot["status"]:
                self._error("Repository đang có thay đổi chưa commit. Hãy lưu hoặc xử lý các thay đổi rồi yêu cầu lại.")
                return
            def save(session):
                payload = {"scope": scope, "prompt": prompt, "local_path": path, "repository_url": repository_url, "base_commit": snapshot["commit"]}
                approval = request_approval(session, task_id, "execute", payload, "high", "human")
                approval.action_payload = {**payload, "branch": f"agent-room/task-{task_id}-approval-{approval.id}"}
            self._run_db(save)
            self.refresh_approvals()
        self._start_worker(lambda: inspect_repository(path, workspace, git_path), done)

    def execute_selected_approval(self) -> None:
        if self.codex_cancel is not None:
            self._error("Đang có một thao tác AI hoặc repository chạy. Hãy chờ hoặc hủy trước khi chạy tiếp.")
            return
        approval_id = selected_id(self.approvals)
        if approval_id is None:
            self._error("Chọn một yêu cầu trong bảng trước.")
            return
        if self.factory is None:
            return
        action_status = self._run_db(lambda s: (approval.requested_action, approval.status) if (approval := s.get(Approval, approval_id)) else None)
        if not action_status or action_status[1] != "approved":
            self._error("Chỉ có thể thực thi yêu cầu đã được phê duyệt.")
            return
        action = action_status[0]
        if action not in {"execute", "clone"}:
            self._error("Yêu cầu này không có thao tác thực thi tự động.")
            return
        self.statusBar().showMessage(f"Đang chạy thao tác đã duyệt: {label_for(action, {'execute': 'thực thi', 'clone': 'clone'})}…")
        cancel_event = threading.Event()
        self.codex_cancel = cancel_event
        def done(result):
            if action == "clone":
                self.git_output.setPlainText("\n".join(f"{key}: {value}" for key, value in result.items()))
            else:
                self.git_output.setPlainText(f"Branch: {result['branch']}\n\n{result['diff']}\n\n{result['output']}")
            self.refresh_all()
            self.statusBar().showMessage("Đã hoàn tất · Hãy xem lại kết quả trước khi nghiệm thu")
        if action == "clone":
            worker = self._start_worker(lambda: clone_approved(self.factory, approval_id, self.settings.get("workspace", str(Path.home())), self.settings.get("git_path", "git"), cancel_event), done)
        else:
            worker = self._start_worker(lambda: execute_approved(self.factory, approval_id, self.settings.get("workspace", str(Path.home())), self.settings.get("git_path", "git"), self.settings.get("codex_path", "codex"), cancel_event), done)
        worker.finished.connect(lambda: setattr(self, "codex_cancel", None))

    def review_approval(self) -> None:
        approval_id = selected_id(self.approvals)
        if approval_id is None:
            self._error("Chọn một yêu cầu trong bảng trước.")
            return
        def show(session):
            row = session.execute(select(Approval, Task.task_code).join(Task, Task.id == Approval.task_id).where(Approval.id == approval_id)).first()
            if row is None:
                return None
            approval, task_code = row
            details = (
                f"Công việc: {task_code}\n"
                f"Thao tác: {label_for(approval.requested_action, {'execute': 'Thực thi', 'clone': 'Clone'})}\n"
                f"Mức rủi ro: {label_for(approval.risk_level, {'low': 'Thấp', 'medium': 'Trung bình', 'high': 'Cao'})}\n"
                f"Trạng thái: {label_for(approval.status)}\n\n"
                f"{json.dumps(approval.action_payload, ensure_ascii=False, indent=2, default=str)}"
            )
            return approval.status, details
        review_data = self._run_db(show)
        if not review_data:
            return
        status, details = review_data
        if status != "pending":
            self._error("Yêu cầu này đã được xử lý, không thể đưa ra quyết định lần nữa.")
            return
        dialog = ApprovalReviewDialog(details, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        approved, reviewer, note = dialog.values()
        self._run_db(lambda s: decide_approval(s, approval_id, approved, reviewer, note))
        self.refresh_approvals()

    def refresh_audit(self) -> None:
        def load(session):
            rows = session.execute(select(AuditEvent, Task.task_code).outerjoin(Task, Task.id == AuditEvent.task_id).order_by(AuditEvent.id.desc()).limit(300)).all()
            fill(self.audit, [[event.id, task_code or "—", event.event_type, event.actor, event.created_at] for event, task_code in rows])
        self._run_db(load)

