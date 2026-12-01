"""Run bundled Alembic migrations from source or PyInstaller onedir."""
from __future__ import annotations

import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect
from sqlalchemy.engine import Engine

from app.core.config import database_url
from app.database.models import Base


def migration_config() -> Config:
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "app" / "database" / "migrations"))
    return config


def schema_ready(engine: Engine) -> bool:
    """An Alembic table alone does not prove the application schema is ready."""
    inspector = inspect(engine)
    if not set(Base.metadata.tables).issubset(inspector.get_table_names()):
        return False
    with engine.connect() as connection:
        current = set(MigrationContext.configure(connection).get_current_heads())
    return current == set(ScriptDirectory.from_config(migration_config()).get_heads())


def migrate(settings: dict | None = None) -> None:
    config = migration_config()
    if settings is not None:
        config.attributes["database_url"] = database_url(settings)
    command.upgrade(config, "head")

