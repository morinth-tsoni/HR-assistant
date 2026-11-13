import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.engine import Engine

from hr_platform.auth.models import HRUser
from hr_platform.auth.security import hash_password
from sqlalchemy.orm import Session


WEB_ORIGIN = "http://localhost:5173"


def create_client(app: FastAPI) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url=WEB_ORIGIN)


def add_hr_user(engine: Engine) -> None:
    with Session(engine) as session:
        session.add(HRUser(email="hr@example.com", password_hash=hash_password("correct-horse-battery")))
        session.commit()


async def login(client: AsyncClient) -> None:
    response = await client.post(
        "/api/auth/login",
        json={"email": "hr@example.com", "password": "correct-horse-battery"},
        headers={"Origin": WEB_ORIGIN},
    )
    assert response.status_code == 200
    client.headers["X-CSRF-Token"] = response.json()["csrf_token"]


@pytest.mark.anyio
async def test_all_scenario_templates_include_russian_and_kazakh_questions(
    app_with_database: tuple[FastAPI, Engine],
) -> None:
    app, engine = app_with_database
    add_hr_user(engine)

    async with create_client(app) as client:
        await login(client)
        response = await client.get("/api/surveys/templates")

    assert response.status_code == 200
    templates = response.json()
    assert {template["scenario"] for template in templates} == {
        "onboarding",
        "pulse",
        "exit",
    }
    assert all(template["questions"] for template in templates)
    assert all(
        question["text_ru"].strip() and question["text_kk"].strip()
        for template in templates
        for question in template["questions"]
    )


@pytest.mark.anyio
async def test_hr_can_create_edit_list_and_delete_a_draft_survey(
    app_with_database: tuple[FastAPI, Engine],
) -> None:
    app, engine = app_with_database
    add_hr_user(engine)

    async with create_client(app) as client:
        await login(client)
        create = await client.post(
            "/api/surveys",
            json={"title": "Пульс команды", "scenario": "pulse", "company_context": "Команда продукта"},
            headers={"Origin": WEB_ORIGIN},
        )
        survey = create.json()
        question = survey["questions"][0]
        question["text_ru"] = "Я понимаю цели команды на этот месяц."
        update = await client.patch(
            f"/api/surveys/{survey['id']}",
            json={"expected_revision": survey["revision"], "title": "Ежемесячный пульс", "questions": survey["questions"]},
            headers={"Origin": WEB_ORIGIN},
        )
        listing = await client.get("/api/surveys")
        delete = await client.delete(f"/api/surveys/{survey['id']}?expected_revision=2", headers={"Origin": WEB_ORIGIN})
        missing = await client.get(f"/api/surveys/{survey['id']}")

    assert create.status_code == 201
    assert survey["status"] == "draft"
    assert len(survey["questions"]) >= 3
    assert update.status_code == 200
    assert update.json()["title"] == "Ежемесячный пульс"
    assert update.json()["questions"][0]["text_ru"] == "Я понимаю цели команды на этот месяц."
    assert listing.status_code == 200
    assert [item["id"] for item in listing.json()] == [survey["id"]]
    assert delete.status_code == 204
    assert missing.status_code == 404


@pytest.mark.anyio
async def test_invalid_question_is_rejected_and_another_hr_can_read_a_survey(
    app_with_database: tuple[FastAPI, Engine],
) -> None:
    app, engine = app_with_database
    add_hr_user(engine)
    with Session(engine) as session:
        session.add(HRUser(email="other@example.com", password_hash=hash_password("another-correct-password")))
        session.commit()

    async with create_client(app) as client:
        await login(client)
        created = await client.post(
            "/api/surveys",
            json={"title": "Адаптация", "scenario": "onboarding"},
            headers={"Origin": WEB_ORIGIN},
        )
        survey = created.json()
        invalid_question = {
            "id": "invalid-scale",
            "type": "scale",
            "text_ru": "Оцените поддержку.",
            "text_kk": "Қолдауды бағалаңыз.",
            "required": True,
            "scale_min": 5,
            "scale_max": 1,
        }
        invalid = await client.patch(
            f"/api/surveys/{survey['id']}",
            json={"expected_revision": survey["revision"], "questions": [invalid_question]},
            headers={"Origin": WEB_ORIGIN},
        )
        await client.post(
            "/api/auth/logout",
            headers={"Origin": WEB_ORIGIN, "X-CSRF-Token": client.headers["X-CSRF-Token"]},
        )
        second_login = await client.post(
            "/api/auth/login",
            json={"email": "other@example.com", "password": "another-correct-password"},
            headers={"Origin": WEB_ORIGIN},
        )
        client.headers["X-CSRF-Token"] = second_login.json()["csrf_token"]
        shared = await client.get(f"/api/surveys/{survey['id']}")

    assert created.status_code == 201
    assert invalid.status_code == 422
    assert second_login.status_code == 200
    assert shared.status_code == 200
    assert shared.json()["id"] == survey["id"]