from collections.abc import AsyncIterator

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from hr_platform.auth.models import HRUser
from hr_platform.auth.security import hash_password
from hr_platform.surveys.collection import validate_collection_settings
from hr_platform.surveys.models import Survey, SurveyResponse


pytestmark = pytest.mark.anyio
ORIGIN = "http://localhost:5173"
QUESTIONS = [
    {"id": "scale", "type": "scale", "text_ru": "Оцените поддержку", "text_kk": "Қолдауды бағалаңыз", "scale_min": 1, "scale_max": 5},
    {"id": "text", "type": "text", "text_ru": "Что улучшить?", "text_kk": "Нені жақсарту керек?"},
    {"id": "optional", "type": "text", "text_ru": "Комментарий", "text_kk": "Пікір", "required": False},
]
VALID = {"language": "kk", "answers": {"scale": 4, "text": "  Ойдан шығарылған жауап  "}, "synthetic_acknowledged": True}


@pytest.fixture
async def draft(app_with_database: tuple[FastAPI, Engine], monkeypatch: pytest.MonkeyPatch) -> AsyncIterator:
    app, engine = app_with_database
    monkeypatch.setenv("SURVEY_COLLECTION_MODE", "synthetic")
    with Session(engine) as database:
        database.add(HRUser(email="hr@example.com", password_hash=hash_password("synthetic-test-password")))
        database.commit()
    async with AsyncClient(transport=ASGITransport(app=app), base_url=ORIGIN) as hr:
        login = await hr.post("/api/auth/login", json={"email": "hr@example.com", "password": "synthetic-test-password"}, headers={"Origin": ORIGIN})
        hr.headers.update({"Origin": ORIGIN, "X-CSRF-Token": login.json()["csrf_token"]})
        created = await hr.post("/api/surveys", json={
            "title": "Synthetic survey", "scenario": "pulse", "objective": "Demo purpose",
            "company_context": "Private HR context", "questions": QUESTIONS,
        })
        assert created.status_code == 201
        async with AsyncClient(transport=ASGITransport(app=app), base_url=ORIGIN, headers={"Origin": ORIGIN}) as public:
            yield hr, public, created.json(), engine


async def publish(hr: AsyncClient, survey: dict) -> dict:
    response = await hr.post(f"/api/surveys/{survey['id']}/publish", json={"expected_revision": 1})
    assert response.status_code == 200
    return response.json()


async def test_publish_freezes_questions_and_public_contract_excludes_internal_fields(draft) -> None:
    hr, public, survey, engine = draft
    published = await publish(hr, survey)
    assert published["status"] == "published"
    assert published["published_at"]
    assert len(published["public_token"]) >= 32
    assert survey["public_token"] is None
    with Session(engine) as database:
        stored = database.get(Survey, survey["id"])
        assert stored.published_questions == stored.questions
        stored.questions = [{**stored.questions[0], "text_ru": "Changed internally"}]
        database.commit()
    form = await public.get(f"/api/public/surveys/{published['public_token']}")
    assert form.status_code == 200
    assert set(form.json()) == {"title", "objective", "questions", "collection_mode", "participation", "person_name"}
    assert len(form.json()["questions"]) == 3
    assert form.json()["questions"][0]["text_ru"] == QUESTIONS[0]["text_ru"]
    assert form.headers["cache-control"] == "no-store"
    assert form.headers["referrer-policy"] == "no-referrer"


async def test_responses_are_validated_saved_without_identity_and_closed_link_is_revoked(draft) -> None:
    hr, public, survey, engine = draft
    published = await publish(hr, survey)
    path = f"/api/public/surveys/{published['public_token']}"
    accepted = await public.post(path + "/responses", json=VALID)
    assert accepted.status_code == 201
    assert accepted.json() == {"status": "accepted"}
    with Session(engine) as database:
        stored = database.scalar(select(SurveyResponse))
        assert stored.answers == {"scale": 4, "text": "Ойдан шығарылған жауап"}
        assert stored.language == "kk"
    assert set(SurveyResponse.__table__.columns.keys()) == {"id", "survey_id", "answers", "language", "submitted_at", "is_generated_demo", "comment_categories", "invitation_id"}
    closed = await hr.post(f"/api/surveys/{survey['id']}/close")
    assert closed.json()["status"] == "closed"
    assert closed.json()["closed_at"]
    assert (await public.get(path)).status_code == 410
    assert (await public.post(path + "/responses", json=VALID)).status_code == 410
    with Session(engine) as database:
        assert database.scalar(select(func.count()).select_from(SurveyResponse)) == 1


async def test_any_hr_with_csrf_can_change_lifecycle_and_published_form_is_immutable(draft) -> None:
    hr, public, survey, engine = draft
    base = f"/api/surveys/{survey['id']}"
    assert (await public.post(base + "/publish", json={"expected_revision": 1})).status_code == 401
    assert (await hr.post(base + "/publish", json={"expected_revision": 1}, headers={"X-CSRF-Token": ""})).status_code == 403
    assert (await hr.post(base + "/close")).status_code == 409
    await publish(hr, survey)
    assert (await hr.post(base + "/publish", json={"expected_revision": 1})).status_code == 409
    assert (await hr.patch(base, json={"expected_revision": 1, "title": "Changed title"})).status_code == 409
    assert (await hr.delete(base + "?expected_revision=1")).status_code == 409
    with Session(engine) as database:
        database.add(HRUser(email="other@example.com", password_hash=hash_password("synthetic-test-password")))
        database.commit()
    login = await public.post("/api/auth/login", json={"email": "other@example.com", "password": "synthetic-test-password"})
    public.headers["X-CSRF-Token"] = login.json()["csrf_token"]
    assert (await public.post(base + "/publish", json={"expected_revision": 1})).status_code == 409
    assert (await public.post(base + "/close", headers={"X-CSRF-Token": ""})).status_code == 403
    assert (await public.post(base + "/close")).status_code == 200
    assert (await hr.post(base + "/close")).status_code == 409
    assert (await hr.patch(base, json={"expected_revision": 1, "title": "Changed closed title"})).status_code == 409
    assert (await hr.delete(base + "?expected_revision=1")).status_code == 409


@pytest.mark.parametrize("changes", [
    {"answers": {}},
    {"answers": {"scale": 0, "text": "Demo"}},
    {"answers": {"scale": 6, "text": "Demo"}},
    {"answers": {"scale": True, "text": "Demo"}},
    {"answers": {"scale": 2.5, "text": "Demo"}},
    {"answers": {"scale": "4", "text": "Demo"}},
    {"answers": {"scale": 4, "text": 123}},
    {"answers": {"scale": 4, "text": "   "}},
    {"answers": {"scale": 4, "text": None}},
    {"answers": {"scale": 4, "text": "x" * 4001}},
    {"answers": {"scale": 4, "text": "Demo", "employee_id": "forbidden"}},
    {"language": "en"},
    {"synthetic_acknowledged": False},
    {"synthetic_acknowledged": 1},
    {"employee_id": "forbidden"},
])
async def test_invalid_responses_never_reach_storage(draft, changes: dict) -> None:
    hr, public, survey, engine = draft
    published = await publish(hr, survey)
    response = await public.post(f"/api/public/surveys/{published['public_token']}/responses", json={**VALID, **changes})
    assert response.status_code == 422
    with Session(engine) as database:
        assert database.scalar(select(func.count()).select_from(SurveyResponse)) == 0


async def test_invalid_or_rotated_token_and_cross_origin_are_rejected(draft) -> None:
    hr, public, survey, engine = draft
    for path in ("/api/public/surveys/unknown",):
        assert (await public.get(path)).status_code == 404
        assert (await public.post(path + "/responses", json=VALID)).status_code == 404
    published = await publish(hr, survey)
    path = f"/api/public/surveys/{published['public_token']}"
    for origin in ("", "https://attacker.example"):
        assert (await public.post(path + "/responses", json=VALID, headers={"Origin": origin})).status_code == 403
    with Session(engine) as database:
        database.get(Survey, survey["id"]).public_token = "replacement-test-token"
        database.commit()
    assert (await public.get(path)).status_code == 404
    assert (await public.post(path + "/responses", json=VALID)).status_code == 404


async def test_collection_is_explicitly_synthetic_and_disabled_by_default(draft, monkeypatch: pytest.MonkeyPatch) -> None:
    hr, public, survey, _ = draft
    monkeypatch.delenv("SURVEY_COLLECTION_MODE")
    assert (await hr.post(f"/api/surveys/{survey['id']}/publish", json={"expected_revision": 1})).status_code == 503
    monkeypatch.setenv("SURVEY_COLLECTION_MODE", "synthetic")
    published = await publish(hr, survey)
    monkeypatch.setenv("SURVEY_COLLECTION_MODE", "disabled")
    path = f"/api/public/surveys/{published['public_token']}"
    assert (await public.get(path)).status_code == 503
    assert (await public.post(path + "/responses", json=VALID)).status_code == 503
    # Emergency closure must remain available with collection disabled.
    assert (await hr.post(f"/api/surveys/{survey['id']}/close")).status_code == 200
    monkeypatch.setenv("SURVEY_COLLECTION_MODE", "real")
    with pytest.raises(RuntimeError, match="disabled, synthetic, or live"):
        validate_collection_settings()
