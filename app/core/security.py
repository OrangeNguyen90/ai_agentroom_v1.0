"""Boundaries for repository paths and diagnostic text."""
from __future__ import annotations

import os
import re
from pathlib import Path


def repository_path(path: str, workspace: str) -> Path:
    root = Path(workspace).expanduser().resolve(strict=True)
    candidate = Path(path).expanduser().resolve(strict=True)
    if not candidate.is_dir() or not candidate.is_relative_to(root):
        raise ValueError("Repository must be a directory inside the configured workspace")
    return candidate


def redact(value: str) -> str:
    for name in ("AI_AGENT_ROOM_DB_PASSWORD", "PGPASSWORD", "GITHUB_TOKEN", "OPENAI_API_KEY"):
        secret = os.getenv(name)
        if secret:
            value = value.replace(secret, "[REDACTED]")
    value = re.sub(r"(?i)(password|token|api[_-]?key)\s*[:=]\s*\S+", r"\1=[REDACTED]", value)
    return value

