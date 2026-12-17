from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

from backend.db import Base


def test_migration_creates_exactly_the_model_tables(tmp_path, monkeypatch):
    monkeypatch.setenv("TRUEAI_DATABASE_URL", f"sqlite:///{tmp_path / 'm.db'}")
    cfg = Config(str(Path(__file__).resolve().parents[1] / "backend" / "alembic.ini"))
    command.upgrade(cfg, "head")
    engine = create_engine(f"sqlite:///{tmp_path / 'm.db'}")
    insp = inspect(engine)
    for t in Base.metadata.sorted_tables:
        assert {c["name"] for c in insp.get_columns(t.name)} == {c.name for c in t.columns}, t.name
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    with engine.connect() as conn:  # types, nullability, indexes and constraints too, not only column names
        assert compare_metadata(MigrationContext.configure(conn), Base.metadata) == []
    engine.dispose()
    command.downgrade(cfg, "base")


def test_settings_from_env_needs_a_secret():
    import pytest

    from backend.config import ConfigError, Settings
    with pytest.raises(ConfigError, match="TRUEAI_SECRET_KEY"):
        Settings.from_env({})
    s = Settings.from_env({"TRUEAI_SECRET_KEY": "k" * 32, "TRUEAI_DATABASE_URL": "sqlite://",
                           "STRIPE_SECRET_KEY": "sk_test_1"})
    assert s.database_url == "sqlite://" and s.stripe_secret_key == "sk_test_1"
