import os

from fastapi import HTTPException, status


def validate_collection_settings() -> None:
    if os.getenv("SURVEY_COLLECTION_MODE", "disabled") not in {"disabled", "synthetic"}:
        raise RuntimeError("SURVEY_COLLECTION_MODE must be disabled or synthetic; real responses are not supported")


def require_synthetic_collection() -> None:
    validate_collection_settings()
    if os.getenv("SURVEY_COLLECTION_MODE", "disabled") != "synthetic":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Demonstration collection is disabled",
        )
