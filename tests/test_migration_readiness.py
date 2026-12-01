"""Check schema readiness locally and migration settings without a live database."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from alembic.config import Config
from alembic.script import ScriptDirectory
import pytest
from sqlalchemy import create_engine, text

from app.database.migrate import migrate, migration_config, schema_ready
from app.database.models import Base


@pytest.fixture
def engine():
    connection_engine = create_engine("sqlite+pysqlite:///:memory:")
    try:
        yield connection_engine
    finally:
        connection_engine.dispose()


@pytest.fixture
def current_head():
    heads = ScriptDirectory.from_config(migration_config()).get_heads()
    assert len(heads) == 1, "The bundled application currently has one migration head"
    return heads[0]


def stamp_revision(engine, *revisions: str) -> None:
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)"))
        for revision in revisions:
            connection.execute(text("INSERT INTO alembic_version (version_num) VALUES (:revision)"), {"revision": revision})


def test_empty_database_is_not_ready(engine):
    assert schema_ready(engine) is False


def test_alembic_version_table_alone_is_not_ready(engine, current_head):
    stamp_revision(engine, current_head)
    assert schema_ready(engine) is False


def test_application_tables_without_a_migration_revision_are_not_ready(engine):
    Base.metadata.create_all(engine)
    assert schema_ready(engine) is False


def test_complete_current_schema_is_ready_and_allows_extra_tables(engine, current_head):
    Base.metadata.create_all(engine)
    stamp_revision(engine, current_head)
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE unrelated_reporting_table (id INTEGER)"))
    assert schema_ready(engine) is True


@pytest.mark.parametrize("missing_table", sorted(Base.metadata.tables))
def test_any_missing_application_table_blocks_readiness(engine, current_head, missing_table):
    Base.metadata.create_all(engine)
    stamp_revision(engine, current_head)
    Base.metadata.tables[missing_table].drop(engine)
    assert schema_ready(engine) is False


@pytest.mark.parametrize("revision", ["previous_revision", "unknown_future_revision"])
def test_stale_or_unknown_revision_is_not_ready(engine, revision):
    Base.metadata.create_all(engine)
    stamp_revision(engine, revision)
    assert schema_ready(engine) is False


def test_unexpected_additional_revision_is_not_ready(engine, current_head):
    Base.metadata.create_all(engine)
    stamp_revision(engine, current_head, "unexpected_branch")
    assert schema_ready(engine) is False


def test_migrate_passes_current_settings_and_special_character_password(monkeypatch):
    monkeypatch.setenv("AI_AGENT_ROOM_DB_PASSWORD", "test-only:@/% pấssword")
    settings = {"db_host": "db.internal.example", "db_port": "5544", "db_name": "workspace_test", "db_user": "reviewer"}
    config = Config()
    with patch("app.database.migrate.migration_config", return_value=config), patch("app.core.config.load_dotenv"), patch("app.database.migrate.command.upgrade") as upgrade:
        migrate(settings)
    upgrade.assert_called_once_with(config, "head")
    url = config.attributes["database_url"]
    assert url.drivername == "postgresql+psycopg"
    assert url.host == "db.internal.example"
    assert url.port == 5544
    assert url.database == "workspace_test"
    assert url.username == "reviewer"
    assert url.password == "test-only:@/% pấssword"
    assert settings == {"db_host": "db.internal.example", "db_port": "5544", "db_name": "workspace_test", "db_user": "reviewer"}


def test_migrate_without_settings_preserves_alembic_environment_resolution():
    config = Config()
    with patch("app.database.migrate.migration_config", return_value=config), patch("app.database.migrate.database_url") as resolve_url, patch("app.database.migrate.command.upgrade") as upgrade:
        migrate()
    resolve_url.assert_not_called()
    assert "database_url" not in config.attributes
    upgrade.assert_called_once_with(config, "head")


def test_migration_failure_is_reported_to_the_caller():
    with patch("app.database.migrate.migration_config", return_value=Config()), patch("app.database.migrate.command.upgrade", side_effect=RuntimeError("migration did not finish")):
        with pytest.raises(RuntimeError, match="migration did not finish"):
            migrate()


def test_migration_config_resolves_bundled_scripts(tmp_path, monkeypatch):
    monkeypatch.setattr("app.database.migrate.sys._MEIPASS", str(tmp_path), raising=False)
    config = migration_config()
    assert Path(config.config_file_name) == tmp_path / "alembic.ini"
    assert Path(config.get_main_option("script_location")) == tmp_path / "app" / "database" / "migrations"
