import os

from fastapi import HTTPException, status
from hr_platform.settings import is_demo_mode


def get_collection_mode() -> str:
    mode = os.getenv("SURVEY_COLLECTION_MODE", "disabled")
    if mode not in {"disabled", "synthetic", "live"}:
        raise RuntimeError("SURVEY_COLLECTION_MODE must be disabled, synthetic, or live")
    if mode == "live" and is_demo_mode():
        raise RuntimeError("Live collection is not allowed in demo mode")
    return mode


def is_live_collection() -> bool:
    return get_collection_mode() == "live"


def validate_collection_settings() -> None:
    get_collection_mode()


def require_synthetic_collection() -> None:
    if get_collection_mode() == "disabled":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Survey collection is disabled",
        )