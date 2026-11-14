"""Reusable migration check; PostgreSQL runner also exercises real row locks/FKs.

This module is sent over stdin to a disposable API container by verify_delivery.
It does not open the user's running database or write HR text into evidence.
"""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
import time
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
            connection.execute(surveys.insert().values(id=scenario, created_by_id="old-hr", title=f"Historical {scenario}", scenario=scenario, status="closed", questions=questions, published_questions=questions, public_token=f"old-{scenario}", published_at=now, closed_at=now, created_at=now, updated_at=now, action_plan=[{"id": "local-action", "description": "Сохранить вымышленную историю", "owner": None, "due_date": None, "completed": scenario == "department_processes"}], actions_revision=3, actions_updated_at=now))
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
        assert connection.scalar(text("SELECT count(*) FROM surveys WHERE collection_kind='common' AND participation_notice IS NOT NULL AND public_token LIKE 'old-%'")) == 2
        moved = Table("hr_actions", MetaData(), autoload_with=connection)
        moved_rows = list(connection.execute(select(moved)).mappings())
        assert len(moved_rows) == 2 and len({row["id"] for row in moved_rows}) == 2
        assert {row["legacy_id"] for row in moved_rows} == {"local-action"}
        assert all(row["legacy_snapshot"] == next(old["action_plan"][0] for old in before["surveys"] if old["id"] == row["survey_id"]) and row["created_by_id"] is None and row["effect_state"] == "not_assessed" and row["completed_at"] is None for row in moved_rows)
        assert {row["status"] for row in moved_rows} == {"planned", "completed"}
        assert connection.scalar(text("SELECT count(*) FROM hr_action_events WHERE kind='legacy_migrated'")) == 2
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


def verify_personal_concurrency(engine):
    from hr_platform.auth.security import token_digest
    from hr_platform.surveys.invitations_router import IssueLink, issue_link
    from hr_platform.surveys.public_router import accept_personal
    from hr_platform.surveys.schemas import PublicResponseCreate

    os.environ["SURVEY_COLLECTION_MODE"] = "synthetic"
    payload = PublicResponseCreate(answers={"text": "Вымышленный конкурентный ответ"}, synthetic_acknowledged=True, language="ru")

    def prepare(name):
        with Session(engine) as database:
            questions = [{"id": "text", "type": "text", "text_ru": "Вопрос", "text_kk": "Сұрақ"}]
            database.add(Survey(id=name, title="Personal concurrency", scenario="onboarding", collection_kind="personal", status="published", created_by_id="old-hr", questions=questions, published_questions=questions))
            database.add(SurveyCase(id=name, case_type="onboarding", person_name="Вымышленный человек", event_date=date(2026, 11, 13), created_by_id="old-hr"))
            database.flush()
            database.add(SurveyInvitation(id=name, case_id=name, survey_id=name, token_hash=token_digest(name), link_revision=1, person_name_snapshot="Вымышленный человек", expires_at=datetime.now(UTC) + timedelta(days=1)))
            database.commit()

    def submit(name, barrier=None, started=None):
        with Session(engine) as database:
            if started:
                database.execute(text("SELECT set_config('application_name', :name, false)"), {"name": name})
                started.set()
            if barrier:
                barrier.wait(timeout=10)
            try:
                accept_personal(name, payload, database)
                return 201
            except HTTPException as error:
                return error.status_code

    prepare("duplicate-send")
    barrier = Barrier(2)
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(lambda _: submit("duplicate-send", barrier), range(2))) == [201, 409]
    with Session(engine) as database:
        assert database.scalar(select(func.count()).select_from(SurveyResponse).where(SurveyResponse.invitation_id == "duplicate-send")) == 1
        assert database.get(SurveyInvitation, "duplicate-send").completed_at is not None

    # Prove the submit really waited on the same row lock, rather than relying on timing.
    for name, expected in (("close-before-send", 410), ("revoke-before-send", 410), ("rotate-before-send", 404)):
        prepare(name)
        with Session(engine) as holder, ThreadPoolExecutor(max_workers=1) as pool:
            survey = holder.scalar(select(Survey).where(Survey.id == name).with_for_update())
            invitation = holder.scalar(select(SurveyInvitation).where(SurveyInvitation.id == name).with_for_update())
            started = Event()
            future = pool.submit(submit, name, None, started)
            assert started.wait(timeout=10)
            deadline = time.monotonic() + 10
            waiting = False
            while time.monotonic() < deadline:
                with engine.connect() as probe:
                    waiting = bool(probe.scalar(text("SELECT count(*) FROM pg_stat_activity WHERE application_name=:name AND wait_event_type='Lock'"), {"name": name}))
                if waiting:
                    break
                time.sleep(0.02)
            if name.startswith("close"):
                survey.status = "closed"
            elif name.startswith("revoke"):
                invitation.revoked_at = datetime.now(UTC)
            else:
                invitation.token_hash = token_digest("replacement-" + name)
            holder.commit()
            assert waiting, "The queued submit did not reach the shared PostgreSQL lock"
            assert future.result(timeout=10) == expected
        with Session(engine) as database:
            assert database.scalar(select(func.count()).select_from(SurveyResponse).where(SurveyResponse.survey_id == name)) == 0

    prepare("concurrent-issue")
    barrier = Barrier(2)

    def issue(_):
        with Session(engine) as database:
            context = AuthenticatedContext(user=database.get(HRUser, "admin-1"), session=database.get(HRSession, "session-1"))
            barrier.wait(timeout=10)
            try:
                return 200, issue_link("concurrent-issue", "concurrent-issue", IssueLink(expected_revision=1), context, database)
            except HTTPException as error:
                return error.status_code, None

    with ThreadPoolExecutor(max_workers=2) as pool:
        issued = list(pool.map(issue, range(2)))
        assert sorted(code for code, _ in issued) == [200, 409]
    with Session(engine) as database:
        saved = database.get(SurveyInvitation, "concurrent-issue")
        assert saved.link_revision == 2
        assert saved.token_hash == token_digest(next(result["path"].split("/")[-1] for code, result in issued if code == 200))


def verify_analysis_concurrency(engine):
    from uuid import uuid4
    from hr_platform.surveys.analysis import calculate_analysis
    from hr_platform.surveys.analysis_router import ManualAnalysis, save_analysis
    from hr_platform.surveys.models import AnalysisVersion

    with Session(engine) as database:
        survey = database.get(Survey, "duplicate-send")
        survey.status = "closed"
        database.commit()
        snapshot = calculate_analysis(survey, database, visible_sources=True)
    barrier = Barrier(2)

    def save(i):
        with Session(engine) as database:
            context = AuthenticatedContext(user=database.get(HRUser, f"admin-{i}"), session=database.get(HRSession, f"session-{i}"))
            payload = ManualAnalysis(request_id=uuid4(), expected_revision=0, fingerprint=snapshot["fingerprint"], summary=f"Manual analysis by HR {i}")
            barrier.wait(timeout=10)
            try:
                return 201, save_analysis(survey.id, payload, context, database), payload
            except HTTPException as error:
                return error.status_code, None, payload

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(save, (1, 2)))
    assert sorted(code for code, _, _ in results) == [201, 409]
    _, winner, original_payload = next(result for result in results if result[0] == 201)
    with Session(engine) as database:
        context = AuthenticatedContext(user=database.get(HRUser, winner["created_by_id"]), session=database.get(HRSession, "session-1"))
        repeated = save_analysis(survey.id, original_payload, context, database)
        assert repeated["id"] == winner["id"]
        assert database.scalar(select(func.count()).select_from(AnalysisVersion)) == 1
        assert database.scalar(select(AnalysisVersion)).snapshot["fingerprint"] == snapshot["fingerprint"]


def verify_action_concurrency(engine):
    from uuid import uuid4
    from hr_platform.actions.models import HRAction, ActionEvent
    from hr_platform.actions.schemas import ActionCreate, ActionUpdate
    from hr_platform.actions.service import create_action, change_action
    from hr_platform.actions.legacy import legacy_actions, replace_legacy_plan
    from hr_platform.surveys.report_schemas import ActionsUpdate
    from hr_platform.surveys.router import get_company_survey

    with Session(engine) as database:
        context = AuthenticatedContext(user=database.get(HRUser, "admin-1"), session=database.get(HRSession, "session-1"))
        response = database.scalar(select(SurveyResponse).where(SurveyResponse.survey_id == "duplicate-send"))
        action = create_action(ActionCreate(request_id=uuid4(), survey_id="duplicate-send", source_kind="response", response_id=response.id, description="Synthetic early action"), context, database)

    def together(operation):
        barrier = Barrier(2)
        def worker(i):
            with Session(engine) as database:
                context = AuthenticatedContext(user=database.get(HRUser, f"admin-{i}"), session=database.get(HRSession, f"session-{i}"))
                barrier.wait(timeout=10)
                try:
                    return 200, operation(i, context, database)
                except HTTPException as error:
                    return error.status_code, None
        with ThreadPoolExecutor(max_workers=2) as pool:
            return list(pool.map(worker, (1, 2)))

    requests = {i: ActionUpdate(request_id=uuid4(), expected_revision=1, description=f"Synthetic update by HR {i}") for i in (1, 2)}
    results = together(lambda i, context, database: change_action(action["id"], requests[i], context, database))
    assert sorted(code for code, _ in results) == [200, 409]
    winner = next(result for code, result in results if code == 200)
    i = 1 if winner["updated_by_id"] == "admin-1" else 2
    with Session(engine) as database:
        context = AuthenticatedContext(user=database.get(HRUser, f"admin-{i}"), session=database.get(HRSession, f"session-{i}"))
        assert change_action(action["id"], requests[i], context, database)["revision"] == 2
        assert database.scalar(select(func.count()).select_from(ActionEvent).where(ActionEvent.action_id == action["id"])) == 2
        version_id = database.scalar(text("SELECT id FROM survey_analysis_versions LIMIT 1"))
        for values in ({"source_kind": "response", "response_id": action["response_id"], "case_id": action["case_id"]}, {"source_kind": "theme", "analysis_version_id": version_id, "theme_id": "wrong-pair"}):
            try:
                with database.begin_nested():
                    database.add(HRAction(survey_id="retention", description="Invalid source pair", source_snapshot={}, **values))
                    database.flush()
            except IntegrityError:
                pass
            else:
                raise AssertionError("Cross-survey action source FK was not enforced")

    with Session(engine) as database:
        old = database.scalar(select(HRAction).where(HRAction.survey_id == "retention"))
        old_id, old_revision = old.id, old.revision
        survey_revision = database.get(Survey, "retention").actions_revision
    def change_legacy(i, context, database):
        if i == 1:
            return change_action(old_id, ActionUpdate(request_id=uuid4(), expected_revision=old_revision, description="Saved through global list"), context, database)
        survey = get_company_survey("retention", database, lock=True)
        return replace_legacy_plan(survey, ActionsUpdate(expected_revision=survey_revision, items=[{"id": "local-action", "description": "Saved through legacy client"}]), context, database)
    results = together(change_legacy)
    assert sorted(code for code, _ in results) == [200, 409]
    with Session(engine) as database:
        saved = database.get(HRAction, old_id)
        survey = database.get(Survey, "retention")
        assert saved.revision == old_revision + 1 and survey.actions_revision == survey_revision + 1
        assert legacy_actions(survey).items[0].description == saved.description
        assert survey.action_plan[0]["description"] == "Сохранить вымышленную историю"


def verify_ai_concurrency(engine):
    """Real SKIP LOCKED, persisted pacing, fencing and partial uniqueness."""
    from uuid import uuid4
    from hr_platform.ai import service as ai_service
    from hr_platform.ai.gemini import Generation
    from hr_platform.ai.models import AIJob, AIQueueGate, ACTIVE_STATES
    from hr_platform.ai.service import JobCreate
    from hr_platform.ai.settings import AISettings
    from hr_platform.ai.worker import claim_next, finish
    from hr_platform.surveys.catalog import TEMPLATE_CATALOG
    settings = AISettings("gemini-test", "gemini-test-001", "TEST-ONLY")
    original_settings = ai_service.get_ai_settings
    ai_service.get_ai_settings = lambda: settings
    now = datetime.now(UTC) + timedelta(seconds=2)
    try:
        with Session(engine) as database:
            database.add(HRSession(id="ai-session", user_id="old-hr", token_hash="ai-test-token", expires_at=now + timedelta(hours=1)))
            for key in ("ai-a", "ai-b"):
                database.add(Survey(id=key, created_by_id="old-hr", title="Synthetic AI lock check", scenario="pulse", objective="Synthetic objective", questions=[q.model_dump(mode="json") for q in TEMPLATE_CATALOG["pulse_workload"].questions]))
            database.commit()
            context = AuthenticatedContext(user=database.get(HRUser, "old-hr"), session=database.get(HRSession, "ai-session"))
            jobs = [ai_service.create_job(key, JobCreate(request_id=uuid4(), kind="questions", language="ru", expected_revision=1), context, database) for key in ("ai-a", "ai-b")]
        # Lock one queue row independently; the handler must skip it rather
        # than wait, even though this is the earlier job.
        with Session(engine) as locked:
            locked.scalar(select(AIJob).where(AIJob.id == jobs[0]["id"]).with_for_update())
            with ThreadPoolExecutor(max_workers=1) as pool:
                second = pool.submit(claim_next, engine, settings, now=now).result(timeout=10)
            assert second.id == jobs[1]["id"]
        assert claim_next(engine, settings, now=now + timedelta(seconds=1)) is None
        barrier = Barrier(2)
        def claim_competing():
            barrier.wait(timeout=10)
            return claim_next(engine, settings, now=now + timedelta(seconds=16))
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(claim_competing) for _ in range(2)]
            claims = [future.result(timeout=15) for future in futures]
        first = next(row for row in claims if row is not None)
        assert sum(row is not None for row in claims) == 1 and first.id == jobs[0]["id"]
        recovered = claim_next(engine, settings, now=now + timedelta(seconds=200))
        generated = Generation({"suggestions": [], "limitations": ["Artificial concurrency test only"]}, settings.actual_model, {})
        old = first if recovered.id == first.id else second
        assert not finish(engine, old, generated=generated, now=now + timedelta(seconds=201))
        assert finish(engine, recovered, generated=generated, now=now + timedelta(seconds=202))
        with Session(engine) as database:
            active = database.scalar(select(AIJob).where(AIJob.state.in_(ACTIVE_STATES)))
            values = {column.name: getattr(active, column.name) for column in AIJob.__table__.columns}
            for changes in ({"id": str(uuid4())}, {"id": str(uuid4()), "state": "failed", "attempts": 4}, {"id": str(uuid4()), "state": "failed", "survey_id": "missing"}):
                try:
                    with database.begin_nested():
                        database.add(AIJob(**{**values, **changes}))
                        database.flush()
                except IntegrityError:
                    pass
                else:
                    raise AssertionError("AI queue constraint accepted invalid data")
            assert database.get(AIQueueGate, 1).next_request_at is not None
    finally:
        ai_service.get_ai_settings = original_settings


def verify_series_concurrency(engine):
    from uuid import uuid4
    from hr_platform.surveys.models import SurveySeries
    from hr_platform.surveys.series import RepeatCreate, repeat_survey
    from hr_platform.surveys.catalog import TEMPLATE_CATALOG
    with Session(engine) as database:
        questions = [q.model_dump(mode="json") for q in TEMPLATE_CATALOG["pulse_workload"].questions]
        database.add(Survey(id="series-root", created_by_id="old-hr", title="Synthetic series", scenario="pulse", status="closed", questions=questions, published_questions=questions))
        database.add(HRSession(id="series-session", user_id="old-hr", token_hash="series-session-token", expires_at=datetime.now(UTC) + timedelta(hours=1)))
        database.commit()
    one = RepeatCreate(request_id=uuid4(), expected_revision=1, title="First repeat")
    two = RepeatCreate(request_id=uuid4(), expected_revision=1, title="Second repeat")
    barrier = Barrier(3)
    def create(payload):
        with Session(engine) as database:
            context = AuthenticatedContext(user=database.get(HRUser, "old-hr"), session=database.get(HRSession, "series-session"))
            barrier.wait(timeout=10)
            return repeat_survey("series-root", payload, context, database)
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(create, [one, one, two]))
    assert results[0].id == results[1].id and results[0].id != results[2].id
    assert len({r.series_id for r in results}) == 1
    with Session(engine) as database:
        assert database.scalar(select(func.count()).select_from(SurveySeries)) == 1
        assert database.scalar(select(func.count()).select_from(Survey).where(Survey.series_id == results[0].series_id)) == 3


def verify_showcase_concurrency(engine):
    from hr_platform.demo.showcase import install_showcase
    from hr_platform.demo.models import DemoDataset
    barrier=Barrier(2)
    def install(_):
        with Session(engine) as database:
            barrier.wait(timeout=10)
            return install_showcase(database,"historical@example.test",acknowledged=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(install,range(2)))
    assert sorted(r["created"] for r in results)==[False,True]
    assert results[0]["surveys"]==results[1]["surveys"]
    with Session(engine) as database:
        assert database.scalar(select(func.count()).select_from(DemoDataset))==1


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
        verify_personal_concurrency(engine)
        verify_analysis_concurrency(engine)
        verify_action_concurrency(engine)
        verify_ai_concurrency(engine)
        verify_series_concurrency(engine)
        verify_showcase_concurrency(engine)
    finally:
        engine.dispose()
    print("PostgreSQL migrations/FKs, collection/review/action races AI queue SKIP LOCKED/pacing/fencing/uniqueness concurrent idempotent series repeats and atomic showcase installation passed.")
