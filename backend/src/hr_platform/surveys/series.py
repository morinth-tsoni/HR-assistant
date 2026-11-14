"""Conservative, explicit series comparison; no semantic guesses."""
from copy import deepcopy
import hashlib
import json
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from hr_platform.auth.dependencies import AuthenticatedContext, get_authenticated_context, require_csrf
from hr_platform.database import get_database_session
from hr_platform.surveys.analysis import calculate_analysis, utc
from hr_platform.surveys.models import Survey, SurveySeries
from hr_platform.surveys.router import get_company_survey, serialize_survey
from hr_platform.surveys.schemas import CURRENT_SCENARIOS, SurveyQuestion, SurveyRead

router = APIRouter(prefix="/api/surveys", tags=["series"])


def signature(question):
    # Exact bilingual content and structure; order has no semantic effect.
    question = SurveyQuestion.model_validate(question).model_dump(mode="json")
    return {key: question.get(key) for key in ("id", "type", "text_ru", "text_kk", "required", "scale_min", "scale_max")} | {"options": sorted(question.get("options") or [], key=lambda option: option["id"])}


def comparison(baseline, survey):
    original = {q["id"]: q for q in baseline["questions"]}
    current = {q["id"]: q for q in (survey.published_questions if survey.status != "draft" else survey.questions) or []}
    context_matches = all((baseline.get(key) or "") == (getattr(survey, key) or "") for key in ("objective", "company_context"))
    questions = []
    for key in dict.fromkeys([*original, *current]):
        state = "added" if key not in original else "missing" if key not in current else "unchanged" if signature(original[key]) == signature(current[key]) else "changed"
        questions.append({"question": current.get(key) or original[key], "state": state, "comparable": context_matches and state == "unchanged"})
    return {"context_matches": context_matches, "questions": questions, "core_matches": context_matches and all(row["state"] == "unchanged" for row in questions if row["state"] != "added")}


class RepeatCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    request_id: UUID
    expected_revision: int = Field(ge=1, strict=True)
    title: str = Field(min_length=3, max_length=120)

    @field_validator("title")
    @classmethod
    def meaningful_title(cls, value):
        if len(value.strip()) < 3:
            raise ValueError("A title is required")
        return value.strip()


@router.post("/{survey_id}/repeat", response_model=SurveyRead, status_code=201)
def repeat_survey(survey_id: str, payload: RepeatCreate, context: AuthenticatedContext = Depends(require_csrf), database: Session = Depends(get_database_session)):
    digest = hashlib.sha256(json.dumps({"source": survey_id, **payload.model_dump(mode="json")}, sort_keys=True).encode()).hexdigest()
    def replay(existing):
        if existing.repeat_command_hash != digest or existing.created_by_id != context.user.id:
            raise HTTPException(409, "The repeat command belongs to a different request")
        return serialize_survey(existing)
    existing = database.get(Survey, str(payload.request_id))
    if existing:
        return replay(existing)
    parent = get_company_survey(survey_id, database, lock=True)
    # Recheck after the parent lock: another request may have committed meanwhile.
    existing = database.get(Survey, str(payload.request_id))
    if existing:
        return replay(existing)
    if parent.status != "closed" or parent.scenario not in CURRENT_SCENARIOS:
        raise HTTPException(409, "Only a closed current-direction survey can be repeated")
    if not parent.published_questions:
        raise HTTPException(409, "A frozen published questionnaire is required")
    if parent.revision != payload.expected_revision:
        raise HTTPException(409, "Review the latest source survey before repeating")
    if not parent.series_id:
        series = SurveySeries(scenario=parent.scenario, title=parent.title, created_by_id=context.user.id, baseline={"questions": deepcopy(parent.published_questions), "objective": parent.objective, "company_context": parent.company_context})
        database.add(series)
        database.flush()
        parent.series_id = series.id
    survey = Survey(id=str(payload.request_id), created_by_id=context.user.id, title=payload.title, scenario=parent.scenario, collection_kind=parent.collection_kind, template_id=parent.template_id, template_version=parent.template_version, objective=parent.objective, company_context=parent.company_context, questions=deepcopy(parent.published_questions), series_id=parent.series_id, repeated_from_id=parent.id, repeat_command_hash=digest)
    database.add(survey)
    try:
        database.commit()
    except IntegrityError:
        database.rollback()
        existing = database.get(Survey, str(payload.request_id))
        if existing:
            return replay(existing)
        raise HTTPException(409, "The source changed; reload before repeating")
    database.refresh(survey)
    return serialize_survey(survey)


@router.get("/{survey_id}/series")
def read_series(survey_id: str, _: AuthenticatedContext = Depends(get_authenticated_context), database: Session = Depends(get_database_session)):
    survey = get_company_survey(survey_id, database)
    if not survey.series_id:
        return {"series_id": None, "title": survey.title, "waves": []}
    series = database.get(SurveySeries, survey.series_id)
    members = list(database.scalars(select(Survey).where(Survey.series_id == series.id)))
    members.sort(key=lambda item: (utc(item.published_at or item.created_at), item.id))
    waves, previous = [], None
    for member in members:
        match = comparison(series.baseline, member)
        analysis = calculate_analysis(member, database) if member.status != "draft" else None
        previous_metrics = {row["question"]["id"]: row for row in previous["metrics"]} if previous else {}
        previous_matches = {row["question"]["id"]: row["comparable"] for row in previous["comparison"]["questions"]} if previous else {}
        matches = {row["question"]["id"]: row["comparable"] for row in match["questions"]}
        metrics = []
        for row in analysis["questions"] if analysis else []:
            key = row["question"]["id"]
            old = previous_metrics.get(key)
            delta = None
            if member.status == "closed" and matches.get(key) and previous_matches.get(key) and old and row["mean"] is not None and old["mean"] is not None:
                delta = round(row["mean"] - old["mean"], 2)
            metrics.append({**row, "mean_delta": delta})
        wave = {"id": member.id, "title": member.title, "status": member.status, "published_at": member.published_at, "closed_at": member.closed_at, "repeated_from_id": member.repeated_from_id, "comparison": match, "total_responses": analysis["total_responses"] if analysis else 0, "case_count": analysis["case_count"] if analysis else (0 if member.collection_kind == "personal" else None), "metrics": metrics, "previous_closed_id": previous["id"] if previous else None}
        waves.append(wave)
        if member.status == "closed":
            previous = wave
    return {"series_id": series.id, "title": series.title, "method_version": "demo-v1", "waves": waves}
