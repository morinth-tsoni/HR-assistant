from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session
from sqlalchemy.engine import Engine

from hr_platform.auth.models import HRSession, HRUser
from hr_platform.database import Base, InstanceSettings, create_database_engine, get_database_session, validate_database_mode
from hr_platform.main import app
from hr_platform.surveys.models import Survey


@pytest.fixture
def app_with_database(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[FastAPI, Engine]]:
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("APP_DATA_MODE", "standard")
    monkeypatch.setenv("WEB_ORIGIN", "http://localhost:5173")
    monkeypatch.setenv("SESSION_SECRET", "development-only-session-secret-change-for-production")
    engine = create_database_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(InstanceSettings(id=1, data_mode="standard"))
        session.commit()

    def override_database_session() -> Iterator[Session]:
        with Session(engine) as session:
            validate_database_mode(session)
            yield session

    app.dependency_overrides[get_database_session] = override_database_session
    yield app, engine
    app.dependency_overrides.pop(get_database_session, None)
    Base.metadata.drop_all(engine)
    engine.dispose()
