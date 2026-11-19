"""Preserve test evidence with a checksum outside the install directory."""
from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.config import APP_HOME
from app.database.models import Artifact, Task
from app.services.workflow import record


def attach_test_result(session: Session, task_id: int, file_path: str, store_dir: Path | None = None) -> Artifact:
    if session.get(Task, task_id) is None:
        raise ValueError("Task not found")
    source = Path(file_path).expanduser().resolve(strict=True)
    if not source.is_file() or source.stat().st_size > 10 * 1024 * 1024:
        raise ValueError("Test result must be a file of at most 10 MB")
    checksum = hashlib.sha256(source.read_bytes()).hexdigest()
    destination_dir = store_dir or APP_HOME / "artifacts"
    destination_dir.mkdir(parents=True, exist_ok=True)
    destination = destination_dir / f"task-{task_id}-{checksum}{source.suffix.lower()}"
    if not destination.exists():
        shutil.copyfile(source, destination)
    artifact = Artifact(task_id=task_id, artifact_type="test_result", file_path=str(destination), checksum=checksum)
    session.add(artifact)
    session.flush()
    record(session, task_id, "test_result_attached", "human", {"artifact_id": artifact.id, "checksum": checksum})
    return artifact

