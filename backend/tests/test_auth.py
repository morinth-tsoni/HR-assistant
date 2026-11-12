from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from hr_platform.auth.models import HRSession, HRUser
from hr_platform.auth.security import hash_password


WEB_ORIGIN = "http://localhost:5173"


def create_client(app: FastAPI) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url=WEB_ORIGIN)


def add_hr_user(engine: Engine) -> None:
    with Session(engine) as session:
        session.add(HRUser(email="hr@example.com", password_hash=hash_password("correct-horse-battery")))
        session.commit()


@pytest.mark.anyio
async def test_login_rejects_bad_origin_and_credentials(app_with_database: tuple[FastAPI, Engine]) -> None:
    app, engine = app_with_database
    add_hr_user(engine)

    async with create_client(app) as client:
        bad_origin = await client.post(
            "/api/auth/login",
            json={"email": "hr@example.com", "password": "correct-horse-battery"},
            headers={"Origin": "https://attacker.example"},
        )
        bad_password = await client.post(
            "/api/auth/login",
            json={"email": "hr@example.com", "password": "wrong-password"},
            headers={"Origin": WEB_ORIGIN},
        )

    assert bad_origin.status_code == 403
    assert bad_password.status_code == 401
    assert bad_password.json() == {"detail": "Invalid email or password"}


@pytest.mark.anyio
async def test_login_issues_revocable_http_only_session_and_csrf_protected_logout(
    app_with_database: tuple[FastAPI, Engine],
) -> None:
    app, engine = app_with_database
    add_hr_user(engine)

    async with create_client(app) as client:
        login = await client.post(
            "/api/auth/login",
            json={"email": "HR@example.com", "password": "correct-horse-battery"},
            headers={"Origin": WEB_ORIGIN},
        )
        csrf_token = login.json()["csrf_token"]
        session_token = client.cookies.get("hr_session")
        me = await client.get("/api/auth/me")
        missing_csrf = await client.post("/api/auth/logout", headers={"Origin": WEB_ORIGIN})
        logout = await client.post(
            "/api/auth/logout",
            headers={"Origin": WEB_ORIGIN, "X-CSRF-Token": csrf_token},
        )
        after_logout = await client.get("/api/auth/me")
        replay = await client.get("/api/auth/me", headers={"Cookie": f"hr_session={session_token}"})

    assert login.status_code == 200
    assert session_token
    assert "httponly" in login.headers["set-cookie"].lower()
    assert "samesite=strict" in login.headers["set-cookie"].lower()
    assert me.status_code == 200
    assert me.json()["user"]["email"] == "hr@example.com"
    assert me.json()["csrf_token"] == csrf_token
    assert missing_csrf.status_code == 403
    assert logout.status_code == 200
    assert after_logout.status_code == 401
    assert replay.status_code == 401

    with Session(engine) as session:
        stored_session = session.scalar(select(HRSession))
        assert stored_session is not None
        assert stored_session.token_hash != session_token
        assert stored_session.revoked_at is not None


@pytest.mark.anyio
async def test_protected_routes_require_login_and_csrf(app_with_database: tuple[FastAPI, Engine]) -> None:
    app, engine = app_with_database
    add_hr_user(engine)

    async with create_client(app) as client:
        anonymous_list = await client.get("/api/surveys")
        login = await client.post(
            "/api/auth/login",
            json={"email": "hr@example.com", "password": "correct-horse-battery"},
            headers={"Origin": WEB_ORIGIN},
        )
        missing_csrf = await client.post(
            "/api/surveys",
            json={"title": "Test survey", "scenario": "pulse"},
            headers={"Origin": WEB_ORIGIN},
        )
        cross_origin = await client.post(
            "/api/surveys",
            json={"title": "Test survey", "scenario": "pulse"},
            headers={"Origin": "https://attacker.example", "X-CSRF-Token": login.json()["csrf_token"]},
        )

    assert anonymous_list.status_code == 401
    assert missing_csrf.status_code == 403
    assert cross_origin.status_code == 403


@pytest.mark.anyio
async def test_expired_session_is_rejected(app_with_database: tuple[FastAPI, Engine]) -> None:
    app, engine = app_with_database
    add_hr_user(engine)

    async with create_client(app) as client:
        await client.post(
            "/api/auth/login",
            json={"email": "hr@example.com", "password": "correct-horse-battery"},
            headers={"Origin": WEB_ORIGIN},
        )
        with Session(engine) as session:
            stored_session = session.scalar(select(HRSession))
            assert stored_session is not None
            stored_session.expires_at = datetime.now(UTC) - timedelta(seconds=1)
            session.commit()
        response = await client.get("/api/auth/me")

    assert response.status_code == 401