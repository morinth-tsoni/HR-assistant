from collections.abc import Iterator
from functools import lru_cache
import os

from sqlalchemy import create_engine
from sqlalchemy import CheckConstraint, Integer, String
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, Session
from sqlalchemy.pool import StaticPool

from hr_platform.settings import get_active_database_url, get_data_mode, is_demo_mode


class Base(DeclarativeBase):
    pass


class InstanceSettings(Base):
    __tablename__ = "instance_settings"
    __table_args__ = (CheckConstraint("data_mode IN ('standard', 'demo')", name="ck_instance_data_mode"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    data_mode: Mapped[str] = mapped_column(String(16), nullable=False)


def validate_database_mode(session: Session) -> None:
    marker = session.get(InstanceSettings, 1)
    if marker is None or marker.data_mode != get_data_mode():
        raise RuntimeError("Database mode does not match the instance; refusing access")


def require_demo_database(session: Session) -> None:
    from fastapi import HTTPException

    if not is_demo_mode():
        raise HTTPException(status_code=403, detail="This operation requires an isolated demo instance")
    validate_database_mode(session)


def create_database_engine(database_url: str | None = None) -> Engine:
    url = database_url or os.getenv("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL must be configured before opening the database")

    engine_options: dict[str, object] = {"pool_pre_ping": True, "hide_parameters": True}
    if url.startswith("sqlite"):
        engine_options["connect_args"] = {"check_same_thread": False}
        if ":memory:" in url:
            engine_options["poolclass"] = StaticPool

    return create_engine(url, **engine_options)


@lru_cache(maxsize=4)
def _cached_engine(database_url: str) -> Engine:
    return create_database_engine(database_url)


def get_database_engine() -> Engine:
    return _cached_engine(get_active_database_url())


def get_database_session() -> Iterator[Session]:
    with Session(get_database_engine()) as session:
        validate_database_mode(session)
        yield session
