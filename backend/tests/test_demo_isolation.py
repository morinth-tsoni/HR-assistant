from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.orm import Session

from hr_platform.database import Base, InstanceSettings, create_database_engine, get_database_engine, get_database_session
from hr_platform.settings import get_active_database_url


def test_demo_session_writes_only_to_separate_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    standard_path, demo_path = tmp_path / "standard.db", tmp_path / "demo.db"
    standard_url, demo_url = f"sqlite:///{standard_path.as_posix()}", f"sqlite:///{demo_path.as_posix()}"
    for url, mode in ((standard_url, "standard"), (demo_url, "demo")):
        engine = create_database_engine(url)
        Base.metadata.create_all(engine)
        with Session(engine) as database:
            database.add(InstanceSettings(id=1, data_mode=mode))
            database.commit()
        engine.dispose()
    original = standard_path.read_bytes()
    monkeypatch.setenv("APP_DATA_MODE", "demo")
    monkeypatch.setenv("DATABASE_URL", standard_url)
    monkeypatch.setenv("DEMO_DATABASE_URL", demo_url)
    sessions = get_database_session()
    database = next(sessions)
    database.execute(text("CREATE TABLE demo_only (id INTEGER PRIMARY KEY)"))
    database.commit()
    sessions.close()
    get_database_engine().dispose()
    assert standard_path.read_bytes() == original
    engine = create_database_engine(demo_url)
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT COUNT(*) FROM demo_only")) == 0
    engine.dispose()


def test_demo_mode_requires_distinct_database_and_rejects_same_database_with_other_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_DATA_MODE", "demo")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://normal:secret@localhost/hr_platform")
    monkeypatch.delenv("DEMO_DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="DEMO_DATABASE_URL"):
        get_active_database_url()
    monkeypatch.setenv("DEMO_DATABASE_URL", "postgresql://demo:different@127.0.0.1:5432/hr_platform")
    with pytest.raises(RuntimeError, match="separate database"):
        get_active_database_url()
    monkeypatch.setenv("APP_DATA_MODE", "invalid")
    with pytest.raises(RuntimeError, match="APP_DATA_MODE"):
        get_active_database_url()


def test_migration_refuses_to_relabel_existing_standard_data_as_demo(monkeypatch: pytest.MonkeyPatch) -> None:
    backend = Path(__file__).resolve().parents[1]
    config = Config(str(backend / "alembic.ini"))
    engine = create_database_engine("sqlite:///:memory:")
    monkeypatch.setenv("APP_DATA_MODE", "standard")
    with engine.connect() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "0003_public_collection")
        connection.execute(text("INSERT INTO hr_users (id, email, password_hash, is_active, created_at) VALUES ('test', 'demo@example.test', 'test-only', 1, CURRENT_TIMESTAMP)"))
        connection.commit()
        monkeypatch.setenv("APP_DATA_MODE", "demo")
        monkeypatch.setenv("DATABASE_URL", "sqlite:///unused-standard.db")
        monkeypatch.setenv("DEMO_DATABASE_URL", "sqlite:///unused-demo.db")
        with pytest.raises(RuntimeError, match="empty separate database"):
            command.upgrade(config, "head")
        assert connection.scalar(text("SELECT COUNT(*) FROM hr_users")) == 1
    engine.dispose()
