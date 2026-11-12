import pytest
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from hr_platform.auth import cli
from hr_platform.auth.models import HRUser
from hr_platform.auth.security import verify_password


def test_local_command_creates_a_hashed_hr_account_and_rejects_duplicates(
    app_with_database: tuple[FastAPI, Engine], monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, engine = app_with_database
    monkeypatch.setattr(cli, "get_database_engine", lambda: engine)
    monkeypatch.setattr(cli, "getpass", lambda _: "correct-horse-battery")

    cli.create_hr_account("HR@example.com")
    with Session(engine) as session:
        user = session.scalar(select(HRUser).where(HRUser.email == "hr@example.com"))
        assert user is not None
        assert user.password_hash != "correct-horse-battery"
        assert verify_password(user.password_hash, "correct-horse-battery")

    with pytest.raises(SystemExit, match="already exists"):
        cli.create_hr_account("hr@example.com")