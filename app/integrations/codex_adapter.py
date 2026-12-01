"""Local Codex CLI adapter; execution defaults to enforced read-only sandbox."""
from __future__ import annotations

import shutil
import subprocess
import threading
import time

from app.core.security import redact
from app.integrations.git_service import repository_root


def probe(executable: str = "codex") -> tuple[bool, str]:
    found = shutil.which(executable)
    if not found:
        return False, "Codex CLI not found. Set its path in Settings."
    try:
        version = subprocess.run([found, "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10, check=False)
        help_result = subprocess.run([found, "exec", "--help"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, redact(str(exc))
    help_text = help_result.stdout + help_result.stderr
    if version.returncode or help_result.returncode or "--sandbox" not in help_text:
        return False, "Codex CLI does not expose the required exec --sandbox option."
    return True, redact(version.stdout.strip())


def check_cancelled(cancel: threading.Event | None) -> None:
    if cancel is not None and cancel.is_set():
        raise RuntimeError("Operation cancelled")


def run_process(command: list[str], prompt: str, timeout: int, cancel: threading.Event | None = None) -> subprocess.CompletedProcess[str]:
    check_cancelled(cancel)
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               text=True, encoding="utf-8", errors="replace", shell=False)
    started = time.monotonic()
    pending_input: str | None = prompt
    try:
        while True:
            if cancel is not None and cancel.is_set():
                process.terminate()
                try:
                    process.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.communicate()
                raise RuntimeError("Codex run cancelled")
            if time.monotonic() - started > timeout:
                process.kill()
                process.communicate()
                raise RuntimeError("Codex run timed out")
            try:
                stdout, stderr = process.communicate(input=pending_input, timeout=0.5)
                return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)
            except subprocess.TimeoutExpired:
                pending_input = None
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate()


def run_readonly(prompt: str, path: str, workspace: str, executable: str = "codex", timeout: int = 300, cancel: threading.Event | None = None, *, git_executable: str = "git") -> str:
    check_cancelled(cancel)
    repo = repository_root(path, workspace, git_executable)
    okay, detail = probe(executable)
    if not okay:
        raise RuntimeError(detail)
    command = [shutil.which(executable) or executable, "exec", "--sandbox", "read-only", "-C", str(repo), "-"]
    result = run_process(command, prompt, timeout, cancel)
    if result.returncode:
        raise RuntimeError(redact(result.stderr.strip() or "Codex run failed"))
    return redact(result.stdout)

