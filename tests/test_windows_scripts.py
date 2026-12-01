"""Execute Windows entry points without installing packages or contacting services."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import venv

import pytest


pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows batch entry points")
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def minimal_venv(tmp_path_factory):
    environment = tmp_path_factory.mktemp("script-interpreter") / ".venv"
    venv.EnvBuilder(with_pip=False).create(environment)
    return environment


@pytest.fixture
def script_project(tmp_path, minimal_venv):
    project = tmp_path / "project with spaces"
    project.mkdir()
    for script in ROOT.glob("*_windows.bat"):
        shutil.copy2(script, project / script.name)
    shutil.copytree(minimal_venv, project / ".venv")
    return project


def run_script(project: Path, script: str, *arguments: str, exit_code: int = 0):
    outside = project.parent / "other working directory"
    outside.mkdir(exist_ok=True)
    command = f'call "{project / script}"'
    if arguments:
        command += " " + subprocess.list2cmdline(arguments)
    environment = os.environ.copy()
    environment["SCRIPT_TEST_EXIT"] = str(exit_code)
    command_interpreter = environment.get("COMSPEC", "cmd.exe")
    return subprocess.run(
        f'"{command_interpreter}" /d /c {command}',
        cwd=outside,
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def install_entry_stub(project: Path, module: str) -> None:
    (project / f"{module}.py").write_text(
        "import json, os, sys\n"
        "from pathlib import Path\n"
        "Path('invocation.json').write_text(json.dumps({'cwd': str(Path.cwd()), 'args': sys.argv[1:]}))\n"
        "raise SystemExit(int(os.environ.get('SCRIPT_TEST_EXIT', '0')))\n",
        encoding="utf-8",
    )


@pytest.mark.parametrize("script", ["run_windows.bat", "test_windows.bat", "build_exe_windows.bat"])
def test_missing_environment_explains_setup(tmp_path, script):
    project = tmp_path / "unconfigured project"
    project.mkdir()
    shutil.copy2(ROOT / script, project / script)
    result = run_script(project, script)
    assert result.returncode == 1
    assert "setup_windows.bat" in result.stdout


@pytest.mark.parametrize(
    ("script", "module", "arguments"),
    [
        ("run_windows.bat", "main", ("--example", "two words")),
        ("test_windows.bat", "pytest", ("-k", "selected_test", "--maxfail=1")),
        ("build_exe_windows.bat", "PyInstaller", ()),
    ],
)
def test_entry_points_resolve_project_and_preserve_arguments(script_project, script, module, arguments):
    install_entry_stub(script_project, module)
    result = run_script(script_project, script, *arguments)
    assert result.returncode == 0, result.stdout + result.stderr
    invocation = json.loads((script_project / "invocation.json").read_text(encoding="utf-8"))
    assert Path(invocation["cwd"]) == script_project
    if module == "PyInstaller":
        data_sources = [invocation["args"][index + 1] for index, value in enumerate(invocation["args"]) if value == "--add-data"]
        assert "alembic.ini;." in data_sources
        assert "app\\database\\migrations;app\\database\\migrations" in data_sources
        assert "entire dist\\AI-Agent-Room folder" in result.stdout
    else:
        assert invocation["args"] == (["-q"] if module == "pytest" else []) + list(arguments)


@pytest.mark.parametrize(
    ("script", "module"),
    [("run_windows.bat", "main"), ("test_windows.bat", "pytest"), ("build_exe_windows.bat", "PyInstaller")],
)
def test_entry_points_preserve_failure_exit_code(script_project, script, module):
    install_entry_stub(script_project, module)
    result = run_script(script_project, script, exit_code=7)
    assert result.returncode == 7
    assert "failed" in result.stdout or "did not pass" in result.stdout
    assert "Build complete" not in result.stdout


def install_pip_stub(project: Path) -> None:
    (project / "pip.py").write_text(
        "import json, os, sys\n"
        "with open('pip-calls.jsonl', 'a', encoding='utf-8') as handle:\n"
        "    handle.write(json.dumps(sys.argv[1:]) + '\\n')\n"
        "raise SystemExit(int(os.environ.get('SCRIPT_TEST_EXIT', '0')))\n",
        encoding="utf-8",
    )


def test_setup_reuses_existing_environment_and_installs_requirements(script_project):
    install_pip_stub(script_project)
    python_exe = script_project / ".venv" / "Scripts" / "python.exe"
    interpreter_timestamp = python_exe.stat().st_mtime_ns
    result = run_script(script_project, "setup_windows.bat")
    assert result.returncode == 0, result.stdout + result.stderr
    calls = [json.loads(line) for line in (script_project / "pip-calls.jsonl").read_text(encoding="utf-8").splitlines()]
    assert calls == [["install", "--upgrade", "pip"], ["install", "-r", "requirements.txt"]]
    assert python_exe.stat().st_mtime_ns == interpreter_timestamp
    assert "Setup complete" in result.stdout


def test_setup_stops_after_failed_dependency_install(script_project):
    install_pip_stub(script_project)
    result = run_script(script_project, "setup_windows.bat", exit_code=8)
    assert result.returncode == 1
    calls = (script_project / "pip-calls.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(calls) == 1
    assert "Dependency installation failed" in result.stdout
    assert "Setup complete" not in result.stdout


def test_setup_reports_missing_python_without_creating_environment(tmp_path, monkeypatch):
    project = tmp_path / "new project"
    project.mkdir()
    shutil.copy2(ROOT / "setup_windows.bat", project)
    monkeypatch.setenv("PATH", str(Path(os.environ["SystemRoot"]) / "System32"))
    result = run_script(project, "setup_windows.bat")
    assert result.returncode == 1
    assert "Python 3.11 or newer was not found" in result.stdout
    assert not (project / ".venv").exists()


def test_setup_uses_python_from_path_when_launcher_is_absent(tmp_path, monkeypatch):
    project = tmp_path / "fresh project with spaces"
    project.mkdir()
    shutil.copy2(ROOT / "setup_windows.bat", project)
    install_pip_stub(project)
    monkeypatch.setenv("PATH", os.pathsep.join([sys.base_prefix, str(Path(os.environ["SystemRoot"]) / "System32")]))
    result = run_script(project, "setup_windows.bat")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Creating .venv with Python from PATH" in result.stdout
    assert (project / ".venv" / "Scripts" / "python.exe").is_file()
    assert len((project / "pip-calls.jsonl").read_text(encoding="utf-8").splitlines()) == 2
