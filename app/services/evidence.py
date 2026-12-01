"""Verify that acceptance evidence is still available and matches its stored digest."""
from __future__ import annotations

import hashlib
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import Artifact

MAX_TEST_RESULT_BYTES = 10 * 1024 * 1024


def has_verified_test_result(session: Session, task_id: int) -> bool:
    artifacts = session.scalars(select(Artifact).where(
        Artifact.task_id == task_id, Artifact.artifact_type == "test_result"
    ))
    for artifact in artifacts:
        try:
            path = Path(artifact.file_path)
            if not path.is_file():
                continue
            with path.open("rb") as source:
                content = source.read(MAX_TEST_RESULT_BYTES + 1)
            if len(content) <= MAX_TEST_RESULT_BYTES and hashlib.sha256(content).hexdigest() == artifact.checksum:
                return True
        except OSError:
            continue
    return False
