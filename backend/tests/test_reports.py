from collections.abc import AsyncIterator

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from hr_platform.auth.models import HRUser
from hr_platform.auth.security import hash_password
from hr_platform.database import InstanceSettings
from hr_platform.surveys.models import Survey, SurveyResponse


pytestmark = pytest.mark.anyio
ORIGIN = "http://localhost:5173"
QUESTIONS = [
    {"id": "scale", "type": "scale", "text_ru": "Оценка", "text_kk": "Баға", "scale_min": 0, "scale_max": 2},
    {"id": "partial", "type": "scale", "text_ru": "Второй вопрос", "text_kk": "Екінші сұрақ", "scale_min": 1, "scale_max": 5, "required": False},
    {"id": "text", "type": "text", "text_ru": "Комментарий", "text_kk": "Пікір", "required": False},
]


@pytest.fixture
async def context(app_with_database: tuple[FastAPI, Engine], monkeypatch: pytest.MonkeyPatch) -> AsyncIterator:
    app, engine = app_with_database
    monkeypatch.setenv("SURVEY_COLLECTION_MODE", "synthetic")
    with Session(engine) as database:
        database.add(HRUser(email="hr@example.test", password_hash=hash_password("synthetic-report-password")))
        database.commit()
    async with AsyncClient(transport=ASGITransport(app=app), base_url=ORIGIN) as client:
        login = await client.post("/api/auth/login", headers={"Origin": ORIGIN}, json={"email": "hr@example.test", "password": "synthetic-report-password"})
        client.headers.update({"Origin": ORIGIN, "X-CSRF-Token": login.json()["csrf_token"]})
        created = await client.post("/api/surveys", json={"title": "Synthetic report", "scenario": "pulse", "questions": QUESTIONS})
        assert created.status_code == 201
        yield client, created.json(), engine, app


def enable_demo(engine: Engine, monkeypatch: pytest.MonkeyPatch, client: AsyncClient) -> None:
    monkeypatch.setenv("APP_DATA_MODE", "demo")
    with Session(engine) as database:
        database.get(InstanceSettings, 1).data_mode = "demo"
        database.commit()
    client.cookies.set("hr_demo_session", client.cookies.get("hr_session"), domain="localhost.local", path="/")


async def close(client: AsyncClient, survey: dict) -> None:
    assert (await client.post(f"/api/surveys/{survey['id']}/publish", json={"expected_revision": 1})).status_code == 200
    assert (await client.post(f"/api/surveys/{survey['id']}/close")).status_code == 200


async def test_empty_and_small_reports_never_invent_averages(context) -> None:
    client, survey, engine, _ = context
    await close(client, survey)
    path = f"/api/surveys/{survey['id']}/report"
    empty = await client.get(path)
    assert empty.status_code == 200
    assert empty.json()["status"] == "empty"
    assert empty.json()["total_responses"] == 0
    assert all(item["mean"] is None and item["distribution"] is None for item in empty.json()["questions"])
    with Session(engine) as database:
        database.add(SurveyResponse(survey_id=survey["id"], answers={"scale": 0}, language="ru"))
        database.commit()
    report = (await client.get(path)).json()
    assert report["status"] == "insufficient_data"
    assert report["questions"][0]["valid_count"] == 1
    assert report["questions"][0]["mean"] is None
    assert report["questions"][1]["missing_count"] == 1
    with Session(engine) as database:
        for _ in range(4):
            database.add(SurveyResponse(survey_id=survey["id"], answers={}, language="ru"))
        database.commit()
    partial = (await client.get(path)).json()
    assert partial["total_responses"] == 5
    assert partial["status"] == "insufficient_data"


async def test_valid_denominators_distribution_and_invalid_legacy_values(context) -> None:
    client, survey, engine, _ = context
    await close(client, survey)
    with Session(engine) as database:
        for score, partial, text in zip([0, 0, 1, 1, 2, None, 99], [5, 1, None, None, None, None, True], ["Alpha", "Beta", "Gamma", None, 12, " ", "Delta"]):
            database.add(SurveyResponse(survey_id=survey["id"], answers={"scale": score, "partial": partial, "text": text}, language="ru"))
        # The report must use the published snapshot, not mutable draft data.
        database.get(Survey, survey["id"]).questions = []
        database.commit()
    report = (await client.get(f"/api/surveys/{survey['id']}/report")).json()
    assert report["total_responses"] == 7
    first, partial, text = report["questions"]
    assert first["valid_count"] == 5 and first["missing_count"] == 1 and first["invalid_count"] == 1
    assert first["mean"] == 0.8
    assert first["distribution"] == [{"value": 0, "count": 2, "percent": 40.0}, {"value": 1, "count": 2, "percent": 40.0}, {"value": 2, "count": 1, "percent": 20.0}]
    assert partial["valid_count"] == 2 and partial["invalid_count"] == 1 and partial["mean"] is None
    assert text["valid_count"] == 4 and text["missing_count"] == 2 and text["invalid_count"] == 1
    assert report["comments"] == [] and report["themes"] == []


async def test_actions_roundtrip_revision_conflict_and_clear(context) -> None:
    client, survey, _, _ = context
    await close(client, survey)
    base = f"/api/surveys/{survey['id']}"
    payload = {"expected_revision": 0, "items": [{"id": "step-1", "description": "  Проверить вымышленный процесс  ", "owner": "Demo HR", "due_date": "2026-12-01", "completed": False}]}
    assert (await client.put(base + "/actions", json=payload, headers={"X-CSRF-Token": ""})).status_code == 403
    saved = await client.put(base + "/actions", json=payload)
    assert saved.status_code == 200
    assert saved.json()["revision"] == 1 and saved.json()["updated_at"]
    assert saved.json()["items"][0]["description"] == "Проверить вымышленный процесс"
    assert (await client.get(base + "/report")).json()["actions"] == saved.json()
    assert (await client.put(base + "/actions", json=payload)).status_code == 409
    clear = await client.put(base + "/actions", json={"expected_revision": 1, "items": []})
    assert clear.json()["items"] == [] and clear.json()["revision"] == 2


@pytest.mark.parametrize("items", [
    [{"id": "item", "description": "   "}],
    [{"id": "item", "description": "Valid", "completed": "false"}],
    [{"id": "item", "description": "Valid", "due_date": "2026-02-31"}],
    [{"id": "same", "description": "Valid"}, {"id": "same", "description": "Another"}],
    [{"id": str(i), "description": "Valid"} for i in range(31)],
])
async def test_invalid_action_plans_do_not_replace_saved_plan(context, items) -> None:
    client, survey, _, _ = context
    await close(client, survey)
    base = f"/api/surveys/{survey['id']}"
    assert (await client.put(base + "/actions", json={"expected_revision": 0, "items": items})).status_code == 422
    assert (await client.get(base + "/report")).json()["actions"]["revision"] == 0


async def test_lifecycle_and_shared_hr_access_are_enforced_for_reports_and_actions(context) -> None:
    client, survey, engine, app = context
    base = f"/api/surveys/{survey['id']}"
    assert (await client.get(base + "/report")).status_code == 409
    assert (await client.put(base + "/actions", json={"expected_revision": 0, "items": []})).status_code == 409
    assert (await client.post(base + "/publish", json={"expected_revision": 1})).status_code == 200
    assert (await client.get(base + "/report")).status_code == 409
    assert (await client.post(base + "/close")).status_code == 200
    with Session(engine) as database:
        database.add(HRUser(email="other@example.test", password_hash=hash_password("synthetic-report-password")))
        database.commit()
    async with AsyncClient(transport=ASGITransport(app=app), base_url=ORIGIN, headers={"Origin": ORIGIN}) as other:
        assert (await other.get(base + "/report")).status_code == 401
        login = await other.post("/api/auth/login", json={"email": "other@example.test", "password": "synthetic-report-password"})
        other.headers["X-CSRF-Token"] = login.json()["csrf_token"]
        assert (await other.get(base + "/report")).status_code == 200
        assert (await other.put(base + "/actions", json={"expected_revision": 0, "items": []}, headers={"X-CSRF-Token": ""})).status_code == 403
        assert (await other.put(base + "/actions", json={"expected_revision": 0, "items": []})).status_code == 200
        assert (await client.get(base + "/report")).json()["actions"]["revision"] == 1


async def test_demo_generator_and_manual_categories_are_isolated(context, monkeypatch: pytest.MonkeyPatch) -> None:
    client, survey, engine, _ = context
    base = f"/api/surveys/{survey['id']}"
    assert (await client.post(base + "/publish", json={"expected_revision": 1})).status_code == 200
    assert (await client.post(base + "/demo-responses", json={})).status_code == 403
    enable_demo(engine, monkeypatch, client)
    assert (await client.post(base + "/demo-responses", json={"count": 101})).status_code == 422
    assert (await client.post(base + "/demo-responses", json={"count": 6}, headers={"X-CSRF-Token": ""})).status_code == 403
    generated = await client.post(base + "/demo-responses", json={"count": 6})
    assert generated.status_code == 201 and generated.json() == {"created": 6}
    assert (await client.post(base + "/demo-responses", json={})).status_code == 409
    with Session(engine) as database:
        responses = database.scalars(select(SurveyResponse)).all()
        assert len(responses) == 6 and all(item.is_generated_demo for item in responses)
        assert {item.language for item in responses} == {"ru", "kk"}
    assert (await client.post(base + "/close")).status_code == 200
    report = (await client.get(base + "/report")).json()
    assert report["demo_mode"] and report["total_responses"] == 6
    comment = report["comments"][0]
    category_url = base + f"/comments/{comment['response_id']}/{comment['question_id']}/category"
    assert (await client.put(category_url, json={"category": "Processes"}, headers={"X-CSRF-Token": ""})).status_code == 403
    assert (await client.put(base + "/comments/unknown/text/category", json={"category": "Invalid"})).status_code == 404
    assert (await client.put(category_url, json={"category": "x" * 81})).status_code == 422
    assert (await client.put(category_url, json={"category": "  Процессы  "})).json() == {"category": "Процессы"}
    assert (await client.get(base + "/report")).json()["themes"] == [{"category": "Процессы", "comment_count": 1}]
    assert (await client.put(category_url, json={"category": None})).status_code == 200
    assert (await client.get(base + "/report")).json()["themes"] == []
    assert (await client.put(base + f"/comments/{comment['response_id']}/scale/category", json={"category": "Invalid"})).status_code == 404
    assert (await client.post(base + "/demo-responses", json={})).status_code == 409
    # Even with the same test engine, ordinary mode never returns comments/categories.
    monkeypatch.setenv("APP_DATA_MODE", "standard")
    with Session(engine) as database:
        database.get(InstanceSettings, 1).data_mode = "standard"
        database.commit()
    assert (await client.get(base + "/report")).json()["comments"] == []
    assert (await client.put(category_url, json={"category": "Blocked"})).status_code == 403


@pytest.mark.parametrize("scenario", ["onboarding", "pulse"])
async def test_generator_preserves_legacy_common_scenarios_and_complete_reports(context, monkeypatch, scenario) -> None:
    client, _, engine, _ = context
    enable_demo(engine, monkeypatch, client)
    survey = (await client.post("/api/surveys", json={"title": "Scenario demonstration", "scenario": scenario})).json()
    # Existing pre-0007 onboarding collections retain their common-link semantics.
    with Session(engine) as database:
        database.get(Survey, survey["id"]).collection_kind = "common"
        database.commit()
    base = f"/api/surveys/{survey['id']}"
    assert (await client.post(base + "/demo-responses", json={})).status_code == 409
    assert (await client.post(base + "/publish", json={"expected_revision": 1})).status_code == 200
    assert (await client.post(base + "/demo-responses", json={"count": 12})).status_code == 201
    assert (await client.post(base + "/close")).status_code == 200
    report = (await client.get(base + "/report")).json()
    assert report["status"] == "ready" and report["total_responses"] == 12
    assert all(item["invalid_count"] == 0 for item in report["questions"])
    assert all(item["mean"] is not None for item in report["questions"] if item["question"]["type"] == "scale")


async def test_demo_mode_cannot_override_a_standard_database_marker(context, monkeypatch) -> None:
    client, survey, engine, _ = context
    assert (await client.post(f"/api/surveys/{survey['id']}/publish", json={"expected_revision": 1})).status_code == 200
    monkeypatch.setenv("APP_DATA_MODE", "demo")
    response = await client.post(f"/api/surveys/{survey['id']}/demo-responses", json={})
    assert response.status_code == 500
    with Session(engine) as database:
        assert database.scalar(select(func.count()).select_from(SurveyResponse)) == 0


async def test_demo_login_uses_a_separate_cookie_and_preserves_standard_cookie(context, monkeypatch) -> None:
    client, _, engine, _ = context
    standard_cookie = client.cookies.get("hr_session")
    enable_demo(engine, monkeypatch, client)
    login = await client.post("/api/auth/login", json={"email": "hr@example.test", "password": "synthetic-report-password"})
    assert login.status_code == 200 and login.json()["demo_mode"]
    assert login.headers["set-cookie"].startswith("hr_demo_session=")
    assert client.cookies.get("hr_session") == standard_cookie
    client.headers["X-CSRF-Token"] = login.json()["csrf_token"]
    assert (await client.get("/api/auth/me")).status_code == 200
    assert (await client.post("/api/auth/logout")).status_code == 200
    assert client.cookies.get("hr_session") == standard_cookie
