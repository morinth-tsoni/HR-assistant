from pathlib import Path

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import text

from hr_platform.database import Base, create_database_engine
from foundation_checks import verify_populated_migration


def test_product_foundation_migration_preserves_populated_history() -> None:
    backend_dir = Path(__file__).resolve().parents[1]
    engine = create_database_engine("sqlite+pysqlite:///:memory:")
    try:
        verify_populated_migration(engine, Config(str(backend_dir / "alembic.ini")))
    finally:
        engine.dispose()


def test_migrations_match_the_model_metadata() -> None:
    backend_dir = Path(__file__).resolve().parents[1]
    config = Config(str(backend_dir / "alembic.ini"))
    engine = create_database_engine("sqlite+pysqlite:///:memory:")
    with engine.connect() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
        changes = compare_metadata(MigrationContext.configure(connection, opts={"compare_type": True}), Base.metadata)
    engine.dispose()

    assert changes == []


def test_public_collection_migration_preserves_existing_drafts() -> None:
    backend_dir = Path(__file__).resolve().parents[1]
    config = Config(str(backend_dir / "alembic.ini"))
    engine = create_database_engine("sqlite+pysqlite:///:memory:")
    with engine.connect() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "0002_hr_access_and_surveys")
        connection.execute(text("INSERT INTO hr_users (id, email, password_hash, is_active, created_at) VALUES ('test-hr', 'synthetic@example.test', 'test-only', 1, CURRENT_TIMESTAMP)"))
        connection.execute(text("INSERT INTO surveys (id, created_by_id, title, scenario, status, questions, created_at, updated_at) VALUES ('test-survey', 'test-hr', 'Existing synthetic draft', 'pulse', 'draft', '[]', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"))
        connection.commit()
        command.upgrade(config, "head")
        row = connection.execute(text("SELECT title, status, public_token, published_at FROM surveys")).one()
        assert row == ("Existing synthetic draft", "draft", None, None)
        command.downgrade(config, "0002_hr_access_and_surveys")
        assert connection.scalar(text("SELECT title FROM surveys")) == "Existing synthetic draft"
        command.upgrade(config, "head")
    engine.dispose()
