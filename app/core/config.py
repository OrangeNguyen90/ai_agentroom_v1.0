"""Runtime settings. Passwords are read from the environment only."""
from __future__ import annotations

import json
import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy.engine import URL


APP_HOME = Path(os.getenv("LOCALAPPDATA", str(Path.home()))) / "AI-Agent-Room"
SETTINGS_FILE = APP_HOME / "settings.json"


def load_settings() -> dict:
    try:
        return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}


def save_settings(settings: dict) -> None:
    allowed = {"db_host", "db_port", "db_name", "db_user", "workspace", "git_path", "codex_path", "theme", "log_dir"}
    safe = {key: value for key, value in settings.items() if key in allowed}
    APP_HOME.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps(safe, ensure_ascii=False, indent=2), encoding="utf-8")


def database_url(settings: dict | None = None) -> URL:
    load_dotenv()
    settings = settings or load_settings()
    # URL.create quotes special characters in credentials safely.
    return URL.create(
        "postgresql+psycopg",
        username=str(settings.get("db_user") or os.getenv("AI_AGENT_ROOM_DB_USER", "ai_agent_user")),
        password=os.getenv("AI_AGENT_ROOM_DB_PASSWORD") or None,
        host=str(settings.get("db_host") or os.getenv("AI_AGENT_ROOM_DB_HOST", "127.0.0.1")),
        port=int(settings.get("db_port") or os.getenv("AI_AGENT_ROOM_DB_PORT", "5432")),
        database=str(settings.get("db_name") or os.getenv("AI_AGENT_ROOM_DB_NAME", "ai_agent_room")),
    )

