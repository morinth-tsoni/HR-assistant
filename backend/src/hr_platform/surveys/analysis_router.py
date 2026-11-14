from datetime import date
from uuid import UUID
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from hr_platform.auth.dependencies import AuthenticatedContext, get_authenticated_context, require_csrf
from hr_platform.auth.models import HRUser
from hr_platform.database import get_database_session, require_demo_database
from hr_platform.settings import is_demo_mode
from hr_platform.surveys.analysis import calculate_analysis, checked_themes, utc
from hr_platform.surveys.models import AnalysisVersion
from hr_platform.surveys.router import get_company_survey

router = APIRouter(prefix="/api/surveys", tags=["analysis and manual versions"])


class SourceRef(BaseModel):
    model_config = ConfigDict(extra="forbid")
    response_id: str = Field(min_length=1, max_length=36)
    question_id: str = Field(min_length=1, max_length=64)


class ManualTheme(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    id: str = Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    sources: list[SourceRef] = Field(default_factory=list, max_length=100)
    metric_sources: list[Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")]] = Field(default_factory=list, max_length=40)

    @model_validator(mode="after")
    def unique_sources(self):
        keys = [(source.response_id, source.question_id) for source in self.sources]
        if len(keys) != len(set(keys)):
            raise ValueError("Theme source IDs must be unique")
        if len(self.metric_sources) != len(set(self.metric_sources)) or not keys and not self.metric_sources:
            raise ValueError("A theme needs distinct answer or metric sources")
        return self


class ManualAnalysis(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    expected_revision: int = Field(ge=0, strict=True)
    request_id: UUID
    fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    date_from: date | None = None
    date_to: date | None = None
    summary: str = Field(default="", max_length=10000)
    themes: list[ManualTheme] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def meaningful(self):
        if not self.summary and not self.themes:
            raise ValueError("Add a summary or at least one sourced theme")
        if len({theme.id for theme in self.themes}) != len(self.themes):
            raise ValueError("Theme IDs must be unique")
        return self


def source_access(survey, database):
    demo = is_demo_mode()
    if demo:
        require_demo_database(database)
    return demo or survey.collection_kind == "personal"


@router.get("/{survey_id}/analysis")
def read_analysis(survey_id: str, date_from: date | None = None, date_to: date | None = None, _: AuthenticatedContext = Depends(get_authenticated_context), database: Session = Depends(get_database_session)):
    # The same survey lock as collection gives one consistent response/identity basis.
    survey = get_company_survey(survey_id, database, lock=True)
    return calculate_analysis(survey, database, date_from=date_from, date_to=date_to, visible_sources=source_access(survey, database))


def version_header(version, database):
    author = database.get(HRUser, version.created_by_id)
    return {"id": version.id, "revision": version.revision, "created_at": utc(version.created_at).isoformat(), "created_by_id": version.created_by_id, "author": author.email, "period": version.snapshot["period"], "fingerprint": version.snapshot["fingerprint"]}


@router.get("/{survey_id}/analysis/versions")
def list_versions(survey_id: str, _: AuthenticatedContext = Depends(get_authenticated_context), database: Session = Depends(get_database_session)):
    survey = get_company_survey(survey_id, database)
    source_access(survey, database)
    return [version_header(row, database) for row in database.scalars(select(AnalysisVersion).where(AnalysisVersion.survey_id == survey_id).order_by(AnalysisVersion.revision.desc()))]


def serialize_version(version, survey, database):
    visible = source_access(survey, database)
    snapshot = dict(version.snapshot)
    if not visible:
        snapshot.update(evidence=[], legacy_themes=[], source_access=False)
    return {**version_header(version, database), "summary": version.summary, "themes": version.themes if visible else [], "snapshot": snapshot}


@router.get("/{survey_id}/analysis/versions/{revision}")
def read_version(survey_id: str, revision: int, _: AuthenticatedContext = Depends(get_authenticated_context), database: Session = Depends(get_database_session)):
    survey = get_company_survey(survey_id, database)
    version = database.scalar(select(AnalysisVersion).where(AnalysisVersion.survey_id == survey_id, AnalysisVersion.revision == revision))
    if version is None:
        raise HTTPException(status_code=404, detail="Analysis version not found")
    return serialize_version(version, survey, database)


@router.post("/{survey_id}/analysis/versions", status_code=201)
def save_analysis(survey_id: str, payload: ManualAnalysis, context: AuthenticatedContext = Depends(require_csrf), database: Session = Depends(get_database_session)):
    survey = get_company_survey(survey_id, database, lock=True)
    if survey.status != "closed":
        raise HTTPException(status_code=409, detail="Close collection before saving a final manual analysis")
    previous = database.get(AnalysisVersion, str(payload.request_id))
    if previous is not None:
        original_themes = [{**{key: theme[key] for key in ("id", "title", "description", "sources")}, "metric_sources": theme.get("metric_sources", [])} for theme in previous.themes]
        period = previous.snapshot["period"]
        if previous.survey_id != survey_id or previous.created_by_id != context.user.id or previous.revision != payload.expected_revision + 1 or previous.summary != payload.summary or previous.snapshot["fingerprint"] != payload.fingerprint or original_themes != [theme.model_dump(mode="json") for theme in payload.themes] or period["date_from"] != (payload.date_from.isoformat() if payload.date_from else None) or period["date_to"] != (payload.date_to.isoformat() if payload.date_to else None):
            raise HTTPException(status_code=409, detail="The save request ID was already used for different content")
        return serialize_version(previous, survey, database)
    latest = database.scalar(select(func.max(AnalysisVersion.revision)).where(AnalysisVersion.survey_id == survey_id)) or 0
    if latest != payload.expected_revision:
        raise HTTPException(status_code=409, detail="The manual analysis changed; compare the saved version before saving")
    visible = source_access(survey, database)
    if payload.themes and not visible:
        raise HTTPException(status_code=403, detail="Common response sources require isolated demo storage")
    snapshot = calculate_analysis(survey, database, date_from=payload.date_from, date_to=payload.date_to, visible_sources=visible)
    if snapshot["fingerprint"] != payload.fingerprint:
        raise HTTPException(status_code=409, detail="The evidence basis changed; reload and compare before saving")
    version = AnalysisVersion(id=str(payload.request_id), survey_id=survey_id, revision=latest + 1, created_by_id=context.user.id, summary=payload.summary, themes=checked_themes(payload.themes, snapshot), snapshot=snapshot)
    database.add(version)
    database.flush()
    result = serialize_version(version, survey, database)
    database.commit()
    return result
