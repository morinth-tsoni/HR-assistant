"""Fail-closed, server-only synthetic AI configuration."""
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re

from hr_platform.ai.contracts import VERSION
from hr_platform.ai.prompts import prompt_signature
from hr_platform.settings import is_demo_mode


class AIUnavailable(ValueError):
    pass


@dataclass(frozen=True)
class AISettings:
    model: str
    actual_model: str
    key: str = field(repr=False)


def get_ai_settings() -> AISettings:
    if os.getenv("AI_ENABLED", "false") != "true":
        raise AIUnavailable("disabled")
    if not is_demo_mode() or os.getenv("SURVEY_COLLECTION_MODE") != "synthetic":
        raise AIUnavailable("synthetic_demo_required")
    if os.getenv("AI_FREE_PROJECT_CONFIRMED") != "true":
        raise AIUnavailable("free_project_not_confirmed")
    model, key = os.getenv("AI_MODEL", ""), os.getenv("GEMINI_API_KEY", "")
    if not re.fullmatch(r"gemini-[a-z0-9.-]{1,80}", model) or not re.fullmatch(r"[A-Za-z0-9_.-]+", key):
        raise AIUnavailable("configuration_missing")
    try:
        receipt = json.loads(Path(os.getenv("AI_QUALIFICATION_FILE", "")).read_text(encoding="utf-8"))
        if receipt["version"] != VERSION or receipt["verdict"] != "qualified_for_synthetic_demo" or receipt["requested_model"] != model or receipt["completed_count"] != receipt["expected_count"] or receipt["expected_count"] != 18 or receipt["missing"] or receipt["rejected"] or receipt["unreviewed"]:
            raise AIUnavailable("qualification_required")
        if receipt["prompt_signatures"] != {kind: prompt_signature(kind) for kind in ("questions", "analysis")}:
            raise AIUnavailable("qualification_outdated")
        actual = receipt["actual_model"]
        if not isinstance(actual, str) or not re.fullmatch(r"[a-zA-Z0-9._-]{1,120}", actual):
            raise AIUnavailable("qualification_required")
    except AIUnavailable:
        raise
    except (OSError, ValueError, KeyError, TypeError):
        raise AIUnavailable("qualification_required") from None
    return AISettings(model, actual, key)
