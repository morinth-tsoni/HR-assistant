import os
from pathlib import Path

from sqlalchemy.engine import make_url


def get_data_mode() -> str:
    mode = os.getenv("APP_DATA_MODE", "standard")
    if mode not in {"standard", "demo"}:
        raise RuntimeError("APP_DATA_MODE must be standard or demo")
    return mode


def is_demo_mode() -> bool:
    return get_data_mode() == "demo"


def database_identity(raw_url: str) -> tuple:
    url = make_url(raw_url)
    if url.get_backend_name() == "sqlite":
        path = url.database or ":memory:"
        return ("sqlite", str(Path(path).resolve()) if path != ":memory:" else path)
    host = (url.host or "localhost").lower()
    if host in {"localhost", "127.0.0.1", "::1"}:
        host = "loopback"
    return (url.get_backend_name(), host, url.port or 5432, url.database)


def get_active_database_url() -> str:
    standard = os.getenv("DATABASE_URL")
    if not standard:
        raise RuntimeError("DATABASE_URL must be configured")
    if not is_demo_mode():
        return standard
    demo = os.getenv("DEMO_DATABASE_URL")
    if not demo:
        raise RuntimeError("DEMO_DATABASE_URL must be configured in demo mode")
    if database_identity(demo) == database_identity(standard):
        raise RuntimeError("Demo storage must be a separate database")
    return demo
