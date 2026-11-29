import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from hr_platform.auth.models import HRUser
from hr_platform.auth.security import hash_password, validate_security_settings
from hr_platform.database import get_database_session


def test_production_requires_https_origin_and_non_default_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("WEB_ORIGIN", "https://hr.example")
    monkeypatch.delenv("SESSION_SECRET", raising=False)
    with pytest.raises(RuntimeError, match="SESSION_SECRET"):
        validate_security_settings()

    monkeypatch.setenv("SESSION_SECRET", "a-unique-production-secret-with-at-least-32-characters")
    monkeypatch.setenv("WEB_ORIGIN", "http://hr.example")
    with pytest.raises(RuntimeError, match="HTTPS"):
        validate_security_settings()

    monkeypatch.setenv("WEB_ORIGIN", "https://hr.example")
    validate_security_settings()


@pytest.mark.anyio
async def test_production_rejects_http_and_sets_secure_cookie(
    app_with_database: tuple[FastAPI, Engine], monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, engine = app_with_database
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("WEB_ORIGIN", "https://hr.example")
    monkeypatch.setenv("SESSION_SECRET", "a-unique-production-secret-with-at-least-32-characters")
    with Session(engine) as session:
        session.add(HRUser(email="hr@example.com", password_hash=hash_password("correct-horse-battery")))
        session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://hr.example") as client:
        insecure = await client.get("/api/surveys")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="https://hr.example") as client:
        login = await client.post(
            "/api/auth/login",
            json={"email": "hr@example.com", "password": "correct-horse-battery"},
            headers={"Origin": "https://hr.example"},
        )

    assert insecure.status_code == 400
    assert login.status_code == 200
    assert "secure" in login.headers["set-cookie"].lower()


@pytest.mark.anyio
async def test_unexpected_errors_do_not_expose_or_log_sensitive_details(
    app_with_database: tuple[FastAPI, Engine], caplog: pytest.LogCaptureFixture,
) -> None:
    app, _ = app_with_database

    def failing_database() -> None:
        raise RuntimeError("sensitive-question-text")

    app.dependency_overrides[get_database_session] = failing_database
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost:5173") as client:
        response = await client.get("/api/surveys")

    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error"}
    assert "sensitive-question-text" not in caplog.text