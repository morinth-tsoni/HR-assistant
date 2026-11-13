from contextlib import asynccontextmanager
from datetime import UTC, datetime

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from hr_platform.auth import cli
from hr_platform.auth.models import HRSession, HRUser
from hr_platform.auth.security import hash_password
from hr_platform.surveys.models import Survey, SurveyResponse


pytestmark = pytest.mark.anyio
ORIGIN = "http://localhost:5173"
PASSWORD = "fictional-account-password"
OPTIONS = [{"id": "tools", "text_ru": "Инструменты", "text_kk": "Құралдар"}, {"id": "support", "text_ru": "Поддержка", "text_kk": "Қолдау"}]


@asynccontextmanager
async def account(app: FastAPI, email: str | None):
    async with AsyncClient(transport=ASGITransport(app=app), base_url=ORIGIN, headers={"Origin": ORIGIN}) as client:
        if email:
            response = await client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
            assert response.status_code == 200
            client.headers["X-CSRF-Token"] = response.json()["csrf_token"]
        yield client


@pytest.fixture
def workspace(app_with_database, monkeypatch):
    app, engine = app_with_database
    monkeypatch.setenv("SURVEY_COLLECTION_MODE", "synthetic")
    with Session(engine) as database:
        for email, admin in (("admin@example.test", True), ("hr@example.test", False), ("peer@example.test", False)):
            database.add(HRUser(email=email, password_hash=hash_password(PASSWORD), is_admin=admin))
        database.commit()
    return app, engine


async def test_administration_requires_explicit_role_and_csrf_and_does_not_expose_secrets(workspace):
    app, _ = workspace
    async with account(app, None) as guest, account(app, "hr@example.test") as hr, account(app, "admin@example.test") as admin:
        assert (await guest.get("/api/admin/hr-users")).status_code == 401
        for request in (hr.get("/api/admin/hr-users"), hr.post("/api/admin/hr-users", json={"email": "new@example.test", "password": PASSWORD}), hr.patch("/api/admin/hr-users/missing", json={"is_admin": True})):
            assert (await request).status_code == 403
        assert (await admin.post("/api/admin/hr-users", json={"email": "new@example.test", "password": PASSWORD}, headers={"X-CSRF-Token": ""})).status_code == 403
        invalid = await admin.post("/api/admin/hr-users", json={"email": "new@example.test", "password": "pw9!x"})
        assert invalid.status_code == 422 and "pw9!x" not in invalid.text
        created = await admin.post("/api/admin/hr-users", json={"email": " New@Example.Test ", "password": PASSWORD})
        assert created.status_code == 201
        assert created.json()["email"] == "new@example.test" and created.json()["is_admin"] is False
        assert PASSWORD not in created.text and "password" not in created.text
        assert (await admin.post("/api/admin/hr-users", json={"email": "new@example.test", "password": PASSWORD})).status_code == 409
        listing = await admin.get("/api/admin/hr-users")
        assert len(listing.json()) == 4 and "password" not in listing.text
        assert (await hr.get("/api/auth/me")).json()["user"]["is_admin"] is False
    async with account(app, "new@example.test") as new:
        assert (await new.get("/api/surveys")).status_code == 200


async def test_role_change_applies_to_existing_sessions_without_granting_admin_to_other_hr(workspace):
    app, _ = workspace
    async with account(app, "admin@example.test") as admin, account(app, "peer@example.test") as peer:
        me = (await admin.get("/api/auth/me")).json()["user"]
        peer_user = (await peer.get("/api/auth/me")).json()["user"]
        assert (await admin.patch(f"/api/admin/hr-users/{peer_user['id']}", json={"is_admin": True})).status_code == 200
        assert (await peer.get("/api/admin/hr-users")).status_code == 200
        assert (await admin.patch(f"/api/admin/hr-users/{me['id']}", json={"is_admin": False})).status_code == 200
        assert (await admin.get("/api/auth/me")).json()["user"]["is_admin"] is False
        assert (await admin.get("/api/admin/hr-users")).status_code == 403
        assert (await admin.get("/api/surveys")).status_code == 200
        assert (await peer.patch(f"/api/admin/hr-users/{peer_user['id']}", json={"is_admin": False})).status_code == 409


async def test_last_admin_is_retained_and_deactivation_revokes_every_session_preserving_authorship(workspace):
    app, engine = workspace
    async with account(app, "admin@example.test") as admin, account(app, "hr@example.test") as hr, account(app, "hr@example.test") as another_session:
        me = (await admin.get("/api/auth/me")).json()["user"]
        for changes in ({"is_admin": False}, {"is_active": False}):
            assert (await admin.patch(f"/api/admin/hr-users/{me['id']}", json=changes)).status_code == 409
        survey = (await hr.post("/api/surveys", json={"title": "Synthetic shared content", "scenario": "pulse"})).json()
        users = (await admin.get("/api/admin/hr-users")).json()
        target = next(user for user in users if user["email"] == "hr@example.test")
        assert (await admin.patch(f"/api/admin/hr-users/{target['id']}", json={"is_admin": True})).status_code == 200
        assert (await hr.get("/api/auth/me")).json()["user"]["is_admin"] is True
        assert (await admin.patch(f"/api/admin/hr-users/{target['id']}", json={"is_active": False})).status_code == 200
        assert (await hr.get("/api/auth/me")).status_code == 401
        assert (await another_session.get("/api/surveys")).status_code == 401
        assert (await admin.get(f"/api/surveys/{survey['id']}")).json()["created_by_id"] == target["id"]
        with Session(engine) as database:
            assert all(row.revoked_at for row in database.scalars(select(HRSession).where(HRSession.user_id == target["id"])))
            assert database.get(Survey, survey["id"]) is not None
        assert (await admin.patch(f"/api/admin/hr-users/{target['id']}", json={"is_active": True})).status_code == 200
        assert (await hr.get("/api/auth/me")).status_code == 401  # Reactivation never restores revoked cookies.
    async with account(app, "hr@example.test") as fresh:
        assert (await fresh.get("/api/surveys")).status_code == 200


async def test_two_hr_share_drafts_and_conflict_does_not_overwrite_saved_changes(workspace):
    app, _ = workspace
    async with account(app, "hr@example.test") as first, account(app, "peer@example.test") as second:
        created = (await first.post("/api/surveys", json={"title": "Original draft", "scenario": "pulse"})).json()
        path = f"/api/surveys/{created['id']}"
        assert (await second.get(path)).json() == created
        assert any(row["id"] == created["id"] for row in (await second.get("/api/surveys")).json())
        assert (await second.patch(path, json={"title": "Missing revision"})).status_code == 422
        assert (await second.patch(path, json={"expected_revision": True, "title": "Boolean revision"})).status_code == 422
        changed = await second.patch(path, json={"expected_revision": 1, "title": "Peer saved draft"})
        assert changed.status_code == 200 and changed.json()["revision"] == 2
        assert (await first.patch(path, json={"expected_revision": 1, "title": "Stale overwrite"})).status_code == 409
        assert (await first.get(path)).json()["title"] == "Peer saved draft"
        assert (await first.patch(path, json={"expected_revision": 2})).status_code == 422
        assert (await first.patch(path, json={"expected_revision": 2, "questions": None})).status_code == 422
        assert (await first.get(path)).json()["revision"] == 2


async def test_four_question_types_preserve_bilingual_option_ids_and_gate_incomplete_collection(workspace):
    app, _ = workspace
    questions = [
        {"id": "scale", "type": "scale", "text_ru": "Оценка", "text_kk": "Баға", "scale_min": 0, "scale_max": 10},
        {"id": "text", "type": "text", "text_ru": "Комментарий", "text_kk": "Пікір"},
        *[{"id": kind, "type": kind, "text_ru": "Что помогло?", "text_kk": "Не көмектесті?", "options": OPTIONS} for kind in ("single_choice", "multiple_choice")],
    ]
    async with account(app, "hr@example.test") as client:
        response = await client.post("/api/surveys", json={"title": "Four types", "scenario": "onboarding", "questions": questions})
        assert response.status_code == 201
        survey = response.json()
        assert survey["questions"][2]["options"] == OPTIONS
        survey["questions"][2]["options"].reverse()
        updated = await client.patch(f"/api/surveys/{survey['id']}", json={"expected_revision": 1, "questions": survey["questions"]})
        assert updated.status_code == 200
        assert updated.json()["questions"][2]["options"][0]["id"] == "support"
        assert (await client.post(f"/api/surveys/{survey['id']}/publish", json={"expected_revision": 1})).status_code == 409
        exit_draft = await client.post("/api/surveys", json={"title": "Exit draft", "scenario": "exit"})
        assert exit_draft.status_code == 201
        assert (await client.post(f"/api/surveys/{exit_draft.json()['id']}/publish", json={"expected_revision": 1})).status_code == 409


@pytest.mark.parametrize("changes", [
    {"options": OPTIONS[:1]}, {"options": [OPTIONS[0], OPTIONS[0]]},
    {"options": [{**OPTIONS[0], "text_kk": "  "}, OPTIONS[1]]},
    {"options": [{**OPTIONS[0], "id": "unstable id"}, OPTIONS[1]]},
    {"scale_min": 1}, {"type": "text"},
])
async def test_invalid_choice_definitions_are_rejected(workspace, changes):
    app, _ = workspace
    question = {"id": "choice", "type": "single_choice", "text_ru": "Вопрос", "text_kk": "Сұрақ", "options": OPTIONS, **changes}
    async with account(app, "hr@example.test") as client:
        assert (await client.post("/api/surveys", json={"title": "Invalid choices", "scenario": "pulse", "questions": [question]})).status_code == 422


async def test_case_history_links_many_cases_and_surveys_but_never_anonymous_pulse(workspace):
    app, engine = workspace
    async with account(app, "hr@example.test") as hr, account(app, "peer@example.test") as peer, account(app, None) as guest:
        payload = {"case_type": "onboarding", "person_name": "Вымышленный новичок", "event_date": "2026-11-01", "synthetic_acknowledged": True}
        assert (await guest.get("/api/cases")).status_code == 401
        assert (await hr.post("/api/cases", json=payload, headers={"X-CSRF-Token": ""})).status_code == 403
        assert (await hr.post("/api/cases", json={**payload, "synthetic_acknowledged": False})).status_code == 422
        assert (await hr.post("/api/cases", json={**payload, "responsible_hr_id": "missing"})).status_code == 422
        case = (await hr.post("/api/cases", json=payload)).json()
        other = (await peer.post("/api/cases", json={**payload, "person_name": "Другой вымышленный новичок"})).json()
        surveys = [(await hr.post("/api/surveys", json={"title": f"Onboarding stage {i}", "scenario": "onboarding"})).json() for i in (1, 2)]
        for person in (case, other):
            for survey in surveys:
                path = f"/api/cases/{person['id']}/surveys/{survey['id']}"
                link = await peer.put(path)
                assert link.status_code == 200 and "token_hash" not in link.text
                assert (await hr.put(path)).json()["id"] == link.json()["id"]
        history = (await peer.get(f"/api/cases/{case['id']}")).json()
        assert {link["survey_id"] for link in history["invitations"]} == {survey["id"] for survey in surveys}
        assert len((await hr.get("/api/cases")).json()) == 2
        pulse = (await hr.post("/api/surveys", json={"title": "Anonymous pulse", "scenario": "pulse"})).json()
        assert (await hr.put(f"/api/cases/{case['id']}/surveys/{pulse['id']}")).status_code == 409
        exit_case = (await hr.post("/api/cases", json={**payload, "case_type": "exit"})).json()
        assert (await hr.put(f"/api/cases/{exit_case['id']}/surveys/{surveys[0]['id']}")).status_code == 409
        updated = await peer.patch(f"/api/cases/{case['id']}", json={"expected_revision": 1, "context": "Вымышленный контекст", "synthetic_acknowledged": True})
        assert updated.status_code == 200 and updated.json()["revision"] == 2
        assert (await hr.patch(f"/api/cases/{case['id']}", json={"expected_revision": 1, "person_name": "Stale name", "synthetic_acknowledged": True})).status_code == 409
        assert (await hr.get(f"/api/cases/{case['id']}")).json()["person_name"] == payload["person_name"]
        with Session(engine) as database:
            assert list(database.scalars(select(SurveyResponse))) == []


async def test_historical_scenarios_are_readable_shared_and_never_relabelled(workspace):
    app, engine = workspace
    with Session(engine) as database:
        owner = database.scalar(select(HRUser).where(HRUser.email == "hr@example.test"))
        for scenario in ("retention", "department_processes"):
            for status in ("draft", "closed"):
                database.add(Survey(id=f"{scenario}-{status}", created_by_id=owner.id, title=f"Historical {scenario}", scenario=scenario, status=status, questions=[{"id": "old-text", "type": "text", "text_ru": "Старый вопрос", "text_kk": "Бұрынғы сұрақ", "required": False}], published_questions=[] if status == "closed" else None, closed_at=datetime.now(UTC) if status == "closed" else None))
        database.commit()
    async with account(app, "peer@example.test") as peer:
        for scenario in ("retention", "department_processes"):
            assert (await peer.post("/api/surveys", json={"title": "Do not recreate", "scenario": scenario})).status_code == 422
            for status in ("draft", "closed"):
                path = f"/api/surveys/{scenario}-{status}"
                survey = (await peer.get(path)).json()
                assert survey["scenario"] == scenario and survey["questions"][0]["id"] == "old-text"
                assert (await peer.patch(path, json={"expected_revision": 1, "title": "Do not overwrite"})).status_code == 409
                assert (await peer.post(path + "/publish", json={"expected_revision": 1})).status_code == 409
            assert (await peer.get(f"/api/surveys/{scenario}-closed/report")).status_code == 200


async def test_first_admin_can_be_explicitly_bootstrapped_by_operator(workspace, monkeypatch):
    app, engine = workspace
    monkeypatch.setattr(cli, "get_database_engine", lambda: engine)
    monkeypatch.setattr(cli, "getpass", lambda _: PASSWORD)
    cli.create_hr_account("ordinary@example.test")
    cli.create_hr_account("bootstrap@example.test", is_admin=True)
    with Session(engine) as database:
        assert database.scalar(select(HRUser).where(HRUser.email == "ordinary@example.test")).is_admin is False
    cli.grant_admin(" ordinary@example.test ")
    async with account(app, "ordinary@example.test") as promoted, account(app, "bootstrap@example.test") as bootstrap:
        assert (await promoted.get("/api/admin/hr-users")).status_code == 200
        assert (await bootstrap.get("/api/auth/me")).json()["user"]["is_admin"] is True
