"""Qt desktop interface for projects, tasks, handoffs, approvals and diagnostics."""
from __future__ import annotations

import logging
import shutil
import threading
import webbrowser
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
    QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QMainWindow,
    QMessageBox, QPlainTextEdit, QPushButton, QStackedWidget, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)
from sqlalchemy import inspect, select
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import APP_HOME, database_url, load_settings, save_settings
from app.core.security import redact
from app.database.connection import make_engine, make_session_factory, session_scope, test_connection
from app.database.models import AgentRun, Approval, Project, RepositorySnapshot, Task, AuditEvent
from app.database.migrate import migrate
from app.integrations.codex_adapter import probe, run_readonly
from app.integrations.git_service import inspect_repository
from app.integrations.online_status import service_reachable
from app.services.handoff import OFFICIAL_URLS, ROLES, create_handoff, record_response
from app.services.projects import create_project, create_task, dashboard_counts
from app.services.execution import execute_approved
from app.services.clone import clone_approved
from app.services.artifacts import attach_test_result
from app.services.workflow import TRANSITIONS, change_status, decide_approval, request_approval

logger = logging.getLogger(__name__)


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


def page(title: str) -> tuple[QWidget, QVBoxLayout]:
    widget = QWidget()
    layout = QVBoxLayout(widget)
    heading = QLabel(title)
    heading.setObjectName("heading")
    layout.addWidget(heading)
    return widget, layout


def table(headers: list[str]) -> QTableWidget:
    view = QTableWidget(0, len(headers))
    view.setHorizontalHeaderLabels(headers)
    view.horizontalHeader().setStretchLastSection(True)
    view.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    view.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    return view


def fill(view: QTableWidget, rows: list[list[str]]) -> None:
    view.setRowCount(len(rows))
    for row_index, row in enumerate(rows):
        for column_index, value in enumerate(row):
            view.setItem(row_index, column_index, QTableWidgetItem(str(value)))


def selected_id(view: QTableWidget) -> int | None:
    row = view.currentRow()
    if row < 0 or view.item(row, 0) is None:
        return None
    return int(view.item(row, 0).text())


class EntryDialog(QDialog):
    def __init__(self, title: str, fields: list[tuple[str, str]], parent: QWidget):
        super().__init__(parent)
        self.setWindowTitle(title)
        form = QFormLayout(self)
        self.inputs: dict[str, QLineEdit] = {}
        for key, label in fields:
            control = QLineEdit()
            form.addRow(label, control)
            self.inputs[key] = control
        controls = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        controls.accepted.connect(self.accept)
        controls.rejected.connect(self.reject)
        form.addRow(controls)

    def values(self) -> dict[str, str]:
        return {key: control.text().strip() for key, control in self.inputs.items()}


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("AI Agent Room Desktop")
        self.resize(1150, 760)
        self.settings = load_settings()
        self.engine = None
        self.factory = None
        self.workers: list[Worker] = []
        self.codex_cancel: threading.Event | None = None
        self.tool_check_running = False
        self.online_status: dict[str, bool] = {}
        shell = QWidget()
        self.setCentralWidget(shell)
        layout = QHBoxLayout(shell)
        self.navigation = QListWidget()
        self.navigation.setFixedWidth(180)
        self.stack = QStackedWidget()
        layout.addWidget(self.navigation)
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
        self.statusBar().showMessage("Checking PostgreSQL...")
        self._connect_database()

    def _add_page(self, title: str) -> QVBoxLayout:
        widget, layout = page(title)
        self.navigation.addItem(title)
        self.stack.addWidget(widget)
        return layout

    def _run_db(self, action: Callable[[object], object]) -> object | None:
        if self.factory is None:
            self._error("PostgreSQL is unavailable. Configure the connection in Settings and run migrations.")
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
            self.statusBar().showMessage("Waiting for background operations to stop before closing")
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
                self.db_status.setText(f"PostgreSQL: Offline — {detail}")
                self.statusBar().showMessage("PostgreSQL Offline — configure credentials in Settings")
                return
            if not inspect(self.engine).has_table("alembic_version"):
                self.factory = None
                self.db_status.setText("PostgreSQL: Connected, migrations pending")
                self.statusBar().showMessage("Run: alembic upgrade head")
                return
            self.factory = make_session_factory(self.engine)
            self.db_status.setText("PostgreSQL: Connected")
            self.statusBar().showMessage("PostgreSQL connected")
            self.refresh_all()
        except Exception as exc:
            self.factory = None
            self.db_status.setText(f"PostgreSQL: Offline — {redact(str(exc))}")
            self.statusBar().showMessage("PostgreSQL Offline")

    def _build_dashboard(self) -> None:
        layout = self._add_page("Dashboard")
        self.db_status = QLabel("PostgreSQL: Checking")
        self.environment = QLabel("")
        self.counts = QLabel("No database connection")
        layout.addWidget(self.db_status)
        layout.addWidget(self.environment)
        layout.addWidget(self.counts)
        button("Refresh", self.refresh_all, layout)
        layout.addStretch()

    def _build_projects(self) -> None:
        layout = self._add_page("Projects")
        self.projects = table(["ID", "Code", "Name", "Status", "Repository", "Local path"])
        layout.addWidget(self.projects)
        controls = QHBoxLayout()
        button("Add project", self.add_project, controls)
        button("Edit selected", self.edit_project, controls)
        button("Refresh", self.refresh_projects, controls)
        layout.addLayout(controls)

    def _build_tasks(self) -> None:
        layout = self._add_page("Tasks")
        self.tasks = table(["ID", "Code", "Title", "Project", "Priority", "Status", "Agent"])
        layout.addWidget(self.tasks)
        controls = QHBoxLayout()
        button("Add task", self.add_task, controls)
        button("Edit selected", self.edit_task, controls)
        button("Change status", self.change_task_status, controls)
        button("Attach test result", self.attach_test_evidence, controls)
        button("History", self.task_history, controls)
        button("Refresh", self.refresh_tasks, controls)
        layout.addLayout(controls)

    def _build_room(self) -> None:
        layout = self._add_page("Agent Room")
        layout.addWidget(QLabel("ChatGPT: requirements · Claude: planning · Codex: read-only analysis · Gemini: independent review"))
        self.room_task = QComboBox()
        self.room_agent = QComboBox()
        self.room_agent.addItems(["ChatGPT", "Claude", "Gemini"])
        self.room_online = QLabel("Web services: checking...")
        self.prompt = QPlainTextEdit()
        self.prompt.setPlaceholderText("Prompt for manual handoff")
        layout.addWidget(QLabel("Task"))
        layout.addWidget(self.room_task)
        layout.addWidget(QLabel("Agent"))
        layout.addWidget(self.room_agent)
        layout.addWidget(self.room_online)
        layout.addWidget(self.prompt)
        controls = QHBoxLayout()
        button("Copy prompt and record handoff", self.handoff, controls)
        button("Open official website", self.open_agent_website, controls)
        button("Record response", self.complete_handoff, controls)
        button("Run Codex read-only", self.codex_analysis, controls)
        button("Cancel running operation", self.cancel_codex, controls)
        layout.addLayout(controls)
        self.room_history = table(["Run", "Task", "Agent", "Mode", "Status", "Started"])
        layout.addWidget(self.room_history)

    def _build_git(self) -> None:
        layout = self._add_page("Git Inspector")
        self.git_project = QComboBox()
        layout.addWidget(self.git_project)
        button("Inspect selected repository", self.inspect_git, layout)
        button("Request clone approval", self.ask_clone, layout)
        self.git_output = QPlainTextEdit()
        self.git_output.setReadOnly(True)
        layout.addWidget(self.git_output)

    def _build_approvals(self) -> None:
        layout = self._add_page("Approvals")
        self.approvals = table(["ID", "Task", "Action", "Risk", "Status", "Reviewer"])
        layout.addWidget(self.approvals)
        controls = QHBoxLayout()
        button("Request execution", self.ask_execution, controls)
        button("Review selected", self.review_approval, controls)
        button("Execute approved", self.execute_selected_approval, controls)
        button("Refresh", self.refresh_approvals, controls)
        layout.addLayout(controls)

    def _build_logs(self) -> None:
        layout = self._add_page("Audit Log")
        self.audit = table(["ID", "Task", "Event", "Actor", "Time"])
        layout.addWidget(self.audit)
        button("Refresh", self.refresh_audit, layout)

    def _build_settings(self) -> None:
        layout = self._add_page("Settings")
        form = QFormLayout()
        self.setting_inputs: dict[str, QLineEdit] = {}
        for key, label, default in (
            ("db_host", "PostgreSQL host", "127.0.0.1"),
            ("db_port", "PostgreSQL port", "5432"),
            ("db_name", "Database", "ai_agent_room"),
            ("db_user", "User", "ai_agent_user"),
            ("workspace", "Workspace directory", str(Path.home())),
            ("git_path", "Git executable", "git"),
            ("codex_path", "Codex executable", "codex"),
            ("log_dir", "Log directory", str(APP_HOME / "logs")),
        ):
            control = QLineEdit(str(self.settings.get(key, default)))
            self.setting_inputs[key] = control
            form.addRow(label, control)
        self.theme = QComboBox()
        self.theme.addItems(["dark", "light"])
        self.theme.setCurrentText(self.settings.get("theme", "dark"))
        form.addRow("Theme", self.theme)
        layout.addLayout(form)
        layout.addWidget(QLabel("Set AI_AGENT_ROOM_DB_PASSWORD in the process environment. Passwords are never saved here."))
        controls = QHBoxLayout()
        button("Browse workspace", self.browse_workspace, controls)
        button("Save and test connection", self.save_and_test, controls)
        button("Run database migrations", self.run_migrations, controls)
        button("Check tools", self.check_tools, controls)
        layout.addLayout(controls)
        self.tool_status = QLabel("")
        layout.addWidget(self.tool_status)
        layout.addStretch()

    def browse_workspace(self) -> None:
        directory = QFileDialog.getExistingDirectory(self, "Select workspace", self.setting_inputs["workspace"].text())
        if directory:
            self.setting_inputs["workspace"].setText(directory)

    def save_and_test(self) -> None:
        self.settings = {key: value.text().strip() for key, value in self.setting_inputs.items()}
        self.settings["theme"] = self.theme.currentText()
        save_settings(self.settings)
        self._connect_database()
        self.apply_theme()

    def run_migrations(self) -> None:
        self.statusBar().showMessage("Running PostgreSQL migrations...")
        def done(_result):
            self._connect_database()
            self.statusBar().showMessage("Migrations completed")
        self._start_worker(migrate, done)

    def check_tools(self) -> None:
        if self.tool_check_running:
            return
        self.tool_check_running = True
        git_path = self.setting_inputs["git_path"].text()
        codex_path = self.setting_inputs["codex_path"].text()
        git = shutil.which(git_path)
        self.tool_status.setText(f"Git: {'available' if git else 'missing'} · Codex: checking...")
        def done(result):
            codex_detail, online = result
            self.online_status = online
            status_text = " · ".join(f"{name}: {'Online' if available else 'Offline'}" for name, available in online.items())
            self.tool_status.setText(f"Git: {'available' if git else 'missing'} · Codex: {codex_detail} · {status_text}")
            self.environment.setText(self.tool_status.text())
            self.room_online.setText(status_text)
        def action():
            codex_detail = probe(codex_path)[1]
            online = {name: service_reachable(host) for name, host in (("GitHub", "github.com"), ("ChatGPT", "chatgpt.com"), ("Claude", "claude.ai"), ("Gemini", "gemini.google.com"))}
            return codex_detail, online
        worker = self._start_worker(action, done)
        worker.finished.connect(lambda: setattr(self, "tool_check_running", False))

    def apply_theme(self) -> None:
        if self.settings.get("theme", "dark") == "light":
            self.setStyleSheet("")
        else:
            self.setStyleSheet("QWidget { background: #151b26; color: #e8edf5; } QLineEdit, QPlainTextEdit, QTableWidget, QListWidget, QComboBox { background: #202a39; color: #e8edf5; border: 1px solid #46516a; } QPushButton { background: #2b4268; padding: 6px; border-radius: 4px; } QPushButton:hover { background: #3765a3; } QLabel#heading { font-size: 20px; font-weight: bold; margin: 8px; }")

    def refresh_all(self) -> None:
        self.check_tools()
        self.environment.setText(self.tool_status.text())
        if self.factory is None:
            return
        self._run_db(lambda session: self.counts.setText(" · ".join(f"{key}: {value}" for key, value in dashboard_counts(session).items())))
        self.refresh_projects()
        self.refresh_tasks()
        self.refresh_approvals()
        self.refresh_room()
        self.refresh_audit()

    def refresh_projects(self) -> None:
        def action(session):
            projects = session.scalars(select(Project).order_by(Project.id.desc())).all()
            fill(self.projects, [[p.id, p.project_code, p.name, p.status, p.repository_url or "", p.local_path or ""] for p in projects])
            self.git_project.clear()
            for p in projects:
                self.git_project.addItem(f"{p.project_code}: {p.name}", p.id)
        self._run_db(action)

    def add_project(self) -> None:
        dialog = EntryDialog("New project", [("code", "Code"), ("name", "Name"), ("repository_url", "Repository URL"), ("local_path", "Local path"), ("description", "Description")], self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            values = dialog.values()
            self._run_db(lambda s: create_project(s, values["code"], values["name"], values["description"], values["repository_url"], values["local_path"]))
            self.refresh_projects()
            self.refresh_all()

    def edit_project(self) -> None:
        project_id = selected_id(self.projects)
        if project_id is None:
            return
        dialog = EntryDialog("Edit project", [("name", "Name"), ("repository_url", "Repository URL"), ("local_path", "Local path"), ("description", "Description")], self)
        def prepare(session):
            project = session.get(Project, project_id)
            if project:
                for key in dialog.inputs:
                    dialog.inputs[key].setText(getattr(project, key) or "")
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
            tasks = session.scalars(select(Task).order_by(Task.id.desc())).all()
            fill(self.tasks, [[t.id, t.task_code, t.title, t.project_id, t.priority, t.status, t.assigned_agent or ""] for t in tasks])
            self.room_task.clear()
            for task in tasks:
                self.room_task.addItem(f"{task.task_code}: {task.title}", task.id)
        self._run_db(action)

    def add_task(self) -> None:
        dialog = EntryDialog("New task", [("project_id", "Project ID"), ("code", "Task code"), ("title", "Title"), ("description", "Description"), ("priority", "Priority (low/normal/high/critical)")], self)
        dialog.inputs["priority"].setText("normal")
        if dialog.exec() == QDialog.DialogCode.Accepted:
            values = dialog.values()
            try:
                project_id = int(values["project_id"])
            except ValueError:
                self._error("Project ID must be a number")
                return
            self._run_db(lambda s: create_task(s, project_id, values["code"], values["title"], values["description"], values["priority"]))
            self.refresh_all()

    def edit_task(self) -> None:
        task_id = selected_id(self.tasks)
        if task_id is None:
            return
        dialog = EntryDialog("Edit task", [("title", "Title"), ("description", "Description"), ("priority", "Priority"), ("assigned_agent", "Assigned agent")], self)
        self._run_db(lambda s: [dialog.inputs[k].setText(getattr(s.get(Task, task_id), k) or "") for k in dialog.inputs])
        if dialog.exec() == QDialog.DialogCode.Accepted:
            values = dialog.values()
            if values["priority"] not in {"low", "normal", "high", "critical"} or not values["title"]:
                self._error("Title and valid priority are required")
                return
            def update(session):
                task = session.get(Task, task_id)
                for key, value in values.items():
                    setattr(task, key, value or None if key == "assigned_agent" else value)
            self._run_db(update)
            self.refresh_tasks()

    def change_task_status(self) -> None:
        task_id = selected_id(self.tasks)
        if task_id is None:
            return
        old = self.tasks.item(self.tasks.currentRow(), 5).text()
        choices = sorted(TRANSITIONS.get(old, set()))
        if not choices:
            return
        target, accepted = QInputDialog.getItem(self, "Task status", f"Current: {old}", choices, 0, False)
        if not accepted:
            return
        evidence = ""
        if target == "completed":
            evidence, accepted = QInputDialog.getMultiLineText(self, "Acceptance evidence", "Test results and reviewer decision")
            if not accepted:
                return
        self._run_db(lambda s: change_status(s, task_id, target, "human", evidence=evidence))
        self.refresh_all()

    def task_history(self) -> None:
        task_id = selected_id(self.tasks)
        if task_id is None:
            return
        def action(session):
            events = session.scalars(select(AuditEvent).where(AuditEvent.task_id == task_id).order_by(AuditEvent.id)).all()
            QMessageBox.information(self, "Task history", "\n".join(f"{e.created_at} {e.event_type}: {e.event_payload}" for e in events) or "No events")
        self._run_db(action)

    def attach_test_evidence(self) -> None:
        task_id = selected_id(self.tasks)
        if task_id is None:
            return
        path, _filter = QFileDialog.getOpenFileName(self, "Select test result")
        if path:
            self._run_db(lambda s: attach_test_result(s, task_id, path))

    def refresh_room(self) -> None:
        self._run_db(lambda s: fill(self.room_history, [[r.id, r.task_id, r.agent_name, r.execution_mode, r.status, r.started_at] for r in s.scalars(select(AgentRun).order_by(AgentRun.id.desc()).limit(100)).all()]))

    def handoff(self) -> None:
        task_id = self.room_task.currentData()
        if task_id is None:
            return
        prompt = self.prompt.toPlainText().strip()
        agent = self.room_agent.currentText()
        result = self._run_db(lambda s: create_handoff(s, task_id, agent, prompt))
        if result:
            QApplication.clipboard().setText(prompt)
            self.refresh_room()
            self.statusBar().showMessage(f"{agent} prompt copied; run #{result.id} awaits manual response")

    def open_agent_website(self) -> None:
        webbrowser.open(OFFICIAL_URLS[self.room_agent.currentText()])

    def complete_handoff(self) -> None:
        run_id = selected_id(self.room_history)
        if run_id is None:
            return
        response, accepted = QInputDialog.getMultiLineText(self, "Manual response", "Paste the agent's response")
        if accepted:
            self._run_db(lambda s: record_response(s, run_id, response))
            self.refresh_room()

    def codex_analysis(self) -> None:
        if self.codex_cancel is not None:
            self._error("A Codex run is already active")
            return
        task_id = self.room_task.currentData()
        prompt = self.prompt.toPlainText().strip()
        if not task_id or not prompt:
            self._error("Select a task and enter a prompt")
            return
        def lookup(session):
            task = session.get(Task, task_id)
            return session.get(Project, task.project_id).local_path
        path = self._run_db(lookup)
        if not path:
            self._error("Project needs a local repository path")
            return
        workspace = self.settings.get("workspace", str(Path.home()))
        executable = self.settings.get("codex_path", "codex")
        self.statusBar().showMessage("Codex read-only analysis running...")
        cancel_event = threading.Event()
        self.codex_cancel = cancel_event
        def done(response):
            def save(session):
                run = AgentRun(task_id=task_id, agent_name="Codex", execution_mode="read-only", prompt_text=prompt, response_text=response, status="completed")
                session.add(run)
            self._run_db(save)
            self.refresh_room()
            self.git_output.setPlainText(response)
            self.statusBar().showMessage("Codex read-only analysis completed")
        worker = self._start_worker(lambda: run_readonly(prompt, path, workspace, executable, cancel=cancel_event), done)
        worker.finished.connect(lambda: setattr(self, "codex_cancel", None))

    def cancel_codex(self) -> None:
        if self.codex_cancel is not None:
            self.codex_cancel.set()
            self.statusBar().showMessage("Cancelling Codex...")

    def inspect_git(self) -> None:
        project_id = self.git_project.currentData()
        if project_id is None:
            return
        path = self._run_db(lambda s: s.get(Project, project_id).local_path)
        if not path:
            self._error("Project needs a local repository path")
            return
        self.git_output.setPlainText("Inspecting...")
        workspace = self.settings.get("workspace", str(Path.home()))
        git_path = self.settings.get("git_path", "git")
        def done(snapshot):
            self.git_output.setPlainText("\n".join(f"{key}: {value}" for key, value in snapshot.items()))
            self._run_db(lambda s: s.add(RepositorySnapshot(project_id=project_id, branch_name=snapshot["branch"], commit_sha=snapshot["commit"], working_tree_status=snapshot["status"])))
        self._start_worker(lambda: inspect_repository(path, workspace, git_path), done)

    def ask_clone(self) -> None:
        project_id = self.git_project.currentData()
        if project_id is None:
            return
        task_id, okay = QInputDialog.getInt(self, "Clone approval", "Related task ID", min=1)
        if not okay:
            return
        def action(session):
            project = session.get(Project, project_id)
            task = session.get(Task, task_id)
            if task is None or task.project_id != project_id or not project.repository_url or not project.local_path:
                raise ValueError("Task, repository URL and destination must belong to this project")
            request_approval(session, task_id, "clone", {"url": project.repository_url, "destination": project.local_path}, "medium", "human")
        self._run_db(action)
        self.refresh_approvals()

    def refresh_approvals(self) -> None:
        self._run_db(lambda s: fill(self.approvals, [[a.id, a.task_id, a.requested_action, a.risk_level, a.status, a.reviewer or ""] for a in s.scalars(select(Approval).order_by(Approval.id.desc())).all()]))

    def ask_execution(self) -> None:
        task_id, okay = QInputDialog.getInt(self, "Request execution", "Task ID", min=1)
        if not okay:
            return
        scope, okay = QInputDialog.getMultiLineText(self, "Execution scope", "Describe proposed repository, branch and files")
        if not okay or not scope.strip():
            return
        prompt, okay = QInputDialog.getMultiLineText(self, "Codex prompt", "Exact instructions for the proposed change")
        if not okay or not prompt.strip():
            return
        def lookup(session):
            task = session.get(Task, task_id)
            if task is None or task.task_code == "TASK-001":
                raise ValueError("Task not found or TASK-001 is read-only")
            project = session.get(Project, task.project_id)
            if not project or not project.local_path:
                raise ValueError("Project needs a local repository")
            return project.local_path, project.repository_url
        project_info = self._run_db(lookup)
        if not project_info:
            return
        path, repository_url = project_info
        workspace = self.settings.get("workspace", str(Path.home()))
        git_path = self.settings.get("git_path", "git")
        def done(snapshot):
            if snapshot["status"]:
                self._error("Repository must be clean before requesting execution")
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
            self._error("A Codex run is already active")
            return
        approval_id = selected_id(self.approvals)
        if approval_id is None or self.factory is None:
            return
        action = self._run_db(lambda s: s.get(Approval, approval_id).requested_action)
        if action not in {"execute", "clone"}:
            self._error("This action has no automated executor")
            return
        self.statusBar().showMessage(f"Running approved {action} action...")
        cancel_event = threading.Event()
        self.codex_cancel = cancel_event
        def done(result):
            if action == "clone":
                self.git_output.setPlainText("\n".join(f"{key}: {value}" for key, value in result.items()))
            else:
                self.git_output.setPlainText(f"Branch: {result['branch']}\n\n{result['diff']}\n\n{result['output']}")
            self.refresh_all()
            self.statusBar().showMessage(f"{action.capitalize()} finished; review result before acceptance")
        if action == "clone":
            worker = self._start_worker(lambda: clone_approved(self.factory, approval_id, self.settings.get("workspace", str(Path.home())), self.settings.get("git_path", "git"), cancel_event), done)
        else:
            worker = self._start_worker(lambda: execute_approved(self.factory, approval_id, self.settings.get("workspace", str(Path.home())), self.settings.get("git_path", "git"), self.settings.get("codex_path", "codex"), cancel_event), done)
        worker.finished.connect(lambda: setattr(self, "codex_cancel", None))

    def review_approval(self) -> None:
        approval_id = selected_id(self.approvals)
        if approval_id is None:
            return
        def show(session):
            approval = session.get(Approval, approval_id)
            return f"Task: {approval.task_id}\nAction: {approval.requested_action}\nRisk: {approval.risk_level}\nPayload: {approval.action_payload}"
        details = self._run_db(show)
        if not details:
            return
        choice = QMessageBox.question(self, "Approval review", details + "\n\nApprove this action?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel)
        if choice == QMessageBox.StandardButton.Cancel:
            return
        reviewer, okay = QInputDialog.getText(self, "Reviewer", "Reviewer name")
        if not okay:
            return
        note, okay = QInputDialog.getMultiLineText(self, "Review note", "Reason / conditions")
        if okay:
            self._run_db(lambda s: decide_approval(s, approval_id, choice == QMessageBox.StandardButton.Yes, reviewer, note))
            self.refresh_approvals()

    def refresh_audit(self) -> None:
        self._run_db(lambda s: fill(self.audit, [[e.id, e.task_id or "", e.event_type, e.actor, e.created_at] for e in s.scalars(select(AuditEvent).order_by(AuditEvent.id.desc()).limit(300)).all()]))

