"""Reusable migration check; PostgreSQL runner also exercises real row locks/FKs.

This module is sent over stdin to a disposable API container by verify_delivery.
It does not open the user's running database or write HR text into evidence.
"""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from datetime import UTC, date, datetime, timedelta
import os

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from fastapi import HTTPException
from sqlalchemy import MetaData, Table, delete, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from hr_platform.auth.admin_router import HRUpdate, update_hr_user
from hr_platform.auth.dependencies import AuthenticatedContext
from hr_platform.auth.models import HRSession, HRUser
from hr_platform.auth.security import hash_password
from hr_platform.cases.models import SurveyCase, SurveyInvitation
from hr_platform.database import Base, create_database_engine
from hr_platform.surveys.models import Survey, SurveyResponse
from hr_platform.surveys.router import update_survey
from hr_platform.surveys.schemas import SurveyUpdate


def verify_populated_migration(engine, config):
    with engine.connect() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "0004_reports_and_demo")
        metadata = MetaData()
        users = Table("hr_users", metadata, autoload_with=connection)
        surveys = Table("surveys", metadata, autoload_with=connection)
        responses = Table("survey_responses", metadata, autoload_with=connection)
        now = datetime.now(UTC)
        connection.execute(users.insert().values(id="old-hr", email="historical@example.test", password_hash="not-a-real-password", is_active=True, created_at=now))
        for scenario in ("retention", "department_processes"):
            questions = [{"id": "old-text", "type": "text", "text_ru": "Старый вымышленный вопрос", "text_kk": "Бұрынғы ойдан шығарылған сұрақ", "required": False}]
            connection.execute(surveys.insert().values(id=scenario, created_by_id="old-hr", title=f"Historical {scenario}", scenario=scenario, status="closed", questions=questions, published_questions=questions, public_token=f"old-{scenario}", published_at=now, closed_at=now, created_at=now, updated_at=now, action_plan=[{"id": "local-action", "description": "Сохранить вымышленную историю", "owner": None, "due_date": None, "completed": False}], actions_revision=3, actions_updated_at=now))
            connection.execute(responses.insert().values(id=f"response-{scenario}", survey_id=scenario, answers={"old-text": "Вымышленный старый ответ"}, language="ru", submitted_at=now, is_generated_demo=True, comment_categories={"old-text": "Старая тема"}))
        connection.commit()
        before = {table.name: list(connection.execute(select(table).order_by(table.c.id)).mappings()) for table in (users, surveys, responses)}
        connection.commit()
        command.upgrade(config, "head")
        for table in (users, surveys, responses):
            assert list(connection.execute(select(table).order_by(table.c.id)).mappings()) == before[table.name]
        assert connection.scalar(text("SELECT count(*) FROM hr_users WHERE is_admin")) == 0
        assert connection.scalar(text("SELECT count(*) FROM surveys WHERE revision=1")) == 2
        assert connection.scalar(text("SELECT count(*) FROM survey_responses WHERE invitation_id IS NULL")) == 2
        assert compare_metadata(MigrationContext.configure(connection, opts={"compare_type": True}), Base.metadata) == []
        connection.commit()
        command.downgrade(config, "0004_reports_and_demo")
        for table in (users, surveys, responses):
            assert list(connection.execute(select(table).order_by(table.c.id)).mappings()) == before[table.name]
        connection.commit()
        command.upgrade(config, "head")
    config.attributes.pop("connection", None)


def verify_postgres_constraints(engine):
    def rejected(operation):
        try:
            with database.begin_nested():
                operation()
                database.flush()
        except IntegrityError:
            return
        raise AssertionError("A PostgreSQL integrity constraint accepted invalid data")

    with Session(engine) as database:
        rejected(lambda: database.execute(delete(HRUser).where(HRUser.id == "old-hr")))
        case = SurveyCase(id="case", case_type="exit", person_name="Вымышленный человек", event_date=date(2026, 11, 1), created_by_id="old-hr")
        database.add(case)
        database.flush()
        invitation = SurveyInvitation(id="invite", case_id=case.id, survey_id="retention", token_hash="synthetic-hash")
        database.add(invitation)
        database.flush()
        # DB-level checks are independent of API validation; existing historical
        # surveys are used only to prove FK semantics, not to issue links.
        rejected(lambda: database.add(SurveyInvitation(case_id=case.id, survey_id="retention")))
        rejected(lambda: database.add(SurveyInvitation(case_id=case.id, survey_id="department_processes", token_hash="synthetic-hash")))
        rejected(lambda: database.add(SurveyResponse(survey_id="department_processes", invitation_id=invitation.id, answers={}, language="ru")))
        database.add(SurveyResponse(survey_id="retention", invitation_id=invitation.id, answers={}, language="ru"))
        database.flush()
        rejected(lambda: database.add(SurveyResponse(survey_id="retention", invitation_id=invitation.id, answers={}, language="ru")))
        database.rollback()


def verify_postgres_concurrency(engine):
    with Session(engine) as database:
        for i in (1, 2):
            database.add(HRUser(id=f"admin-{i}", email=f"admin-{i}@example.test", password_hash=hash_password("disposable-foundation-password"), is_admin=True))
        database.flush()
        for i in (1, 2):
            database.add(HRSession(id=f"session-{i}", user_id=f"admin-{i}", token_hash=f"synthetic-session-{i}", expires_at=datetime.now(UTC) + timedelta(hours=1)))
        database.add(Survey(id="concurrent", title="Concurrent draft", scenario="pulse", created_by_id="old-hr", questions=[{"id": "text", "type": "text", "text_ru": "Вопрос", "text_kk": "Сұрақ"}]))
        database.commit()

    def run_together(operation):
        barrier = Barrier(2)

        def change(i):
            with Session(engine) as database:
                context = AuthenticatedContext(user=database.get(HRUser, f"admin-{i}"), session=database.get(HRSession, f"session-{i}"))
                barrier.wait(timeout=10)
                try:
                    result = operation(i, context, database)
                except HTTPException as error:
                    return error.status_code, None
                return 200, result

        with ThreadPoolExecutor(max_workers=2) as executor:
            return list(executor.map(change, (1, 2)))

    # Call the same API handlers against independent real PostgreSQL sessions.
    # HTTP/CSRF/role boundaries are tested separately through ASGI and the proxy.
    changes = run_together(lambda i, context, database: update_survey("concurrent", SurveyUpdate(expected_revision=1, title=f"Saved by HR {i}"), context, database))
    assert sorted(code for code, _ in changes) == [200, 409]
    with Session(engine) as database:
        saved = database.get(Survey, "concurrent")
        assert saved.revision == 2
        assert saved.title == next(result.title for code, result in changes if code == 200)
    # Each administrator concurrently tries to demote themselves.
    demotions = run_together(lambda i, context, database: update_hr_user(f"admin-{i}", HRUpdate(is_admin=False), context, database))
    assert sorted(code for code, _ in demotions) == [200, 409]
    with Session(engine) as database:
        assert database.scalar(select(func.count()).select_from(HRUser).where(HRUser.is_admin.is_(True), HRUser.is_active.is_(True))) == 1


def run_disposable_postgres_checks():
    target = os.environ["HR_FOUNDATION_DATABASE"]
    if os.environ.get("HR_FOUNDATION_DISPOSABLE") != "1" or not target.startswith("foundation_") or len(target) != 43 or not all(c in "0123456789abcdef" for c in target[11:]):
        raise RuntimeError("Use only a newly created uniquely named foundation test database")
    from hr_platform.settings import get_active_database_url

    url = make_url(get_active_database_url()).set(database=target)
    engine = create_database_engine(url.render_as_string(hide_password=False))
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT current_database()")) == target
        assert connection.scalar(text("SELECT count(*) FROM information_schema.tables WHERE table_schema='public'")) == 0
    try:
        verify_populated_migration(engine, Config("alembic.ini"))
        verify_postgres_constraints(engine)
        verify_postgres_concurrency(engine)
    finally:
        engine.dispose()
    print("PostgreSQL populated migration, constraints and concurrent HR/admin changes passed.")
