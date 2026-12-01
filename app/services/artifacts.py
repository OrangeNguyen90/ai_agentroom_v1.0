"""Preserve test evidence with a checksum outside the install directory."""
from __future__ import annotations

import hashlib
import tempfile
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.config import APP_HOME
from app.database.models import Artifact, Task
from app.services.evidence import MAX_TEST_RESULT_BYTES
from app.services.workflow import record


def attach_test_result(session: Session, task_id: int, file_path: str, store_dir: Path | None = None) -> Artifact:
    if session.get(Task, task_id) is None:
        raise ValueError("Task not found")
    source = Path(file_path).expanduser().resolve(strict=True)
    if not source.is_file():
        raise ValueError("Test result must be a file of at most 10 MB")
    with source.open("rb") as result_file:
        content = result_file.read(MAX_TEST_RESULT_BYTES + 1)
    if len(content) > MAX_TEST_RESULT_BYTES:
        raise ValueError("Test result must be a file of at most 10 MB")
    checksum = hashlib.sha256(content).hexdigest()
    destination_dir = store_dir or APP_HOME / "artifacts"
    destination_dir.mkdir(parents=True, exist_ok=True)
    destination = destination_dir / f"task-{task_id}-{checksum}{source.suffix.lower()}"
    # Hash and preserve the same bytes, publishing a complete copy atomically.
    # Reattaching also restores a copy that was removed or modified on disk.
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(dir=destination_dir, prefix=".test-result-", delete=False) as stored:
            temporary_path = Path(stored.name)
            stored.write(content)
        temporary_path.replace(destination)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
    artifact = Artifact(task_id=task_id, artifact_type="test_result", file_path=str(destination), checksum=checksum)
    session.add(artifact)
    session.flush()
    record(session, task_id, "test_result_attached", "human", {"artifact_id": artifact.id, "checksum": checksum})
    return artifact

