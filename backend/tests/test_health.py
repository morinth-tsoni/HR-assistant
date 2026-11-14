import pytest
from httpx import ASGITransport, AsyncClient

from hr_platform.main import app
from hr_platform import main
from sqlalchemy.engine import Engine
from sqlalchemy import text
from alembic.config import Config
from alembic.script import ScriptDirectory
from pathlib import Path
from fastapi import FastAPI


@pytest.mark.anyio
async def test_health_endpoint_returns_ok() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.anyio
async def test_readiness_checks_database_and_returns_503_on_failure(app_with_database: tuple[FastAPI, Engine], monkeypatch: pytest.MonkeyPatch) -> None:
    _, engine = app_with_database
    monkeypatch.setattr(main, "get_database_engine", lambda: engine)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        missing = await client.get("/api/ready")
        assert missing.status_code == 503
        head = ScriptDirectory.from_config(Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))).get_current_head()
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(40) NOT NULL)"))
            connection.execute(text("INSERT INTO alembic_version VALUES ('obsolete-schema')"))
        assert (await client.get("/api/ready")).status_code == 503
        with engine.begin() as connection:
            connection.execute(text("UPDATE alembic_version SET version_num=:head"), {"head":head})
        ready = await client.get("/api/ready")
        assert ready.status_code == 200 and ready.json() == {"status": "ready"}

        def unavailable():
            raise RuntimeError("sensitive-database-url")

        monkeypatch.setattr(main, "get_database_engine", unavailable)
        failed = await client.get("/api/ready")
        assert failed.status_code == 503 and failed.json() == {"status": "unavailable"}
