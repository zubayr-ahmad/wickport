from pathlib import Path
from shutil import copytree

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text

from gateway.config import Settings
from gateway.database import create_database


def test_initial_migration_creates_an_empty_model_catalog(tmp_path):
    settings = Settings(
        _env_file=None, database_url=f"sqlite:///{tmp_path.as_posix()}/database/fresh.db"
    )
    config = Config("alembic.ini")
    config.attributes["settings"] = settings
    command.upgrade(config, "head")
    command.check(config)

    engine = create_database(settings)
    try:
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT count(*) FROM models")) == 0
            assert connection.scalar(text("SELECT version_num FROM alembic_version")) == "001"
    finally:
        engine.dispose()


def test_failed_migration_rolls_back_schema_and_revision(engine, tmp_path):
    migrations = tmp_path / "migrations"
    copytree(Path("migrations"), migrations)
    (migrations / "versions" / "test_failure.py").write_text(
        "import sqlalchemy as sa\n"
        "from alembic import op\n"
        'revision = "test_failure"\n'
        'down_revision = "001"\n'
        "def upgrade():\n"
        '    op.add_column("models", sa.Column("must_rollback", sa.Integer()))\n'
        '    raise RuntimeError("simulated migration failure")\n'
        "def downgrade():\n"
        '    op.drop_column("models", "must_rollback")\n',
        encoding="utf-8",
    )
    config = Config("alembic.ini")
    config.set_main_option("script_location", migrations.as_posix())
    with pytest.raises(RuntimeError, match="simulated migration failure"):
        command.upgrade(config, "head")
    assert "must_rollback" not in {
        column["name"] for column in inspect(engine).get_columns("models")
    }
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == "001"
