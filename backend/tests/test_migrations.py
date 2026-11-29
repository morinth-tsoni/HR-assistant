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


def test_v2_unlinks_an_existing_named_task_and_its_event():
    from datetime import UTC, datetime
    from sqlalchemy import MetaData, Table, inspect, select

    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    engine = create_database_engine("sqlite+pysqlite:///:memory:")
    with engine.connect() as db:
        config.attributes["connection"] = db
        command.upgrade(config, "0012_demo_showcase")
        meta = MetaData()
        meta.reflect(db)
        def add(table, **values):
            db.execute(meta.tables[table].insert().values(**values))
        now = datetime.now(UTC)
        add("hr_users",id="author",email="hr@example.test",password_hash="fixture",is_active=True,created_at=now)
        add("surveys",id="survey",created_by_id="author",title="First week",scenario="onboarding",status="closed",
            questions=[],collection_kind="personal",created_at=now,updated_at=now)
        add("survey_cases",id="case",case_type="onboarding",person_name="Fixture Person",event_date=now.date(),
            created_by_id="author",created_at=now,updated_at=now)
        add("survey_invitations",id="invite",survey_id="survey",case_id="case",completed_at=now,created_at=now)
        add("survey_responses",id="response",survey_id="survey",invitation_id="invite",language="ru",answers={},submitted_at=now)
        source=dict(person_name="Fixture Person",kind="response")
        add("hr_actions",id="action",survey_id="survey",response_id="response",case_id="case",source_kind="response",
            source_snapshot=source,description="Check equipment",status="in_progress",owner="HR",expected_result="",
            observed_result="",cancellation_note="",effect_state="not_assessed",revision=1,created_at=now,updated_at=now)
        add("hr_action_events",id="event",action_id="action",revision=1,kind="created",created_at=now,
            snapshot=dict(source_snapshot=source,case_id="case",response_id="response",source_kind="response"))
        db.commit()
        command.upgrade(config,"head")
        assert "invitation_id" not in {c["name"] for c in inspect(db).get_columns("survey_responses")}
        action=db.execute(select(meta.tables["hr_actions"])).mappings().one()
        assert (action["owner"],action["status"],action["source_kind"])==("HR","in_progress","survey")
        assert action["case_id"] is None and action["response_id"] is None
        history=db.scalar(select(meta.tables["hr_action_events"].c.snapshot))
        assert history["source_snapshot"]=={"kind":"survey","survey_title":"First week"}
        assert history["response_id"] is None and history["case_id"] is None
