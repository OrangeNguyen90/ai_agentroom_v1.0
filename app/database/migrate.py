"""Run bundled Alembic migrations from source or PyInstaller onedir."""
from __future__ import annotations

import sys
from pathlib import Path

from alembic import command
from alembic.config import Config


def migrate() -> None:
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "app" / "database" / "migrations"))
    command.upgrade(config, "head")

