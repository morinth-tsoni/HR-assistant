from copy import deepcopy
from datetime import date
import hashlib
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from typing import Literal

from hr_platform.ai.models import ACTIVE_STATES, AIJob
from hr_platform.ai.prompts import build_request, canonical, fingerprint, prompt_signature, prompt_version
from hr_platform.ai.settings import AIUnavailable, get_ai_settings
from hr_platform.database import require_demo_database
from hr_platform.surveys.analysis import calculate_analysis, utc
from hr_platform.surveys.router import get_company_survey
from hr_platform.surveys.schemas import CURRENT_SCENARIOS, Scenario


class JobCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID
    kind: Literal["questions", "analysis"]
    language: Literal["ru", "kk"]
    expected_revision: int = Field(ge=1, strict=True)
    source_fingerprint: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    department: str | None = Field(default=None,min_length=1,max_length=120)
    date_from: date | None = None
    date_to: date | None = None

    @model_validator(mode="after")
    def shape(self):
        if self.kind == "questions" and any(value is not None for value in (self.source_fingerprint, self.date_from, self.date_to, self.department)):
            raise ValueError("Question proposals do not take an analysis period")
        if self.kind == "analysis" and not self.source_fingerprint:
            raise ValueError("Analysis requires its source fingerprint")
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("Invalid analysis period")
        return self


def input_basis(survey, kind, database, *, date_from=None, date_to=None, department=None):
    if kind == "questions":
        if survey.status != "draft":
            raise HTTPException(409, "AI question proposals require a draft")
        if not (survey.objective or "").strip():
            raise HTTPException(422, "Add the survey objective before requesting proposals")
        basis = {"synthetic": True, "scenario": survey.scenario, "objective": survey.objective, "company_context": survey.company_context or "", "questions": deepcopy(survey.questions)}
        return basis, {"title": survey.title, "objective": survey.objective, "company_context": survey.company_context or "", "questions": deepcopy(survey.questions)}, {}, None
    if survey.status != "closed":
        raise HTTPException(409, "Close collection before requesting final AI analysis")
    snapshot = calculate_analysis(survey, database, date_from=date_from, date_to=date_to, visible_sources=True, department=department)
    if department:
        if snapshot["total_responses"] < snapshot["minimum_group_size"]:
            raise HTTPException(409, "Small department cohort")
        snapshot["department"] = department
        snapshot["evidence"] = []
    originals = list(dict.fromkeys(row["response_id"] for row in snapshot["evidence"]))
    aliases = {original: f"response_{index + 1:04d}" for index, original in enumerate(originals)}
    evidence = [{"response_id": aliases[row["response_id"]], "question_id": row["question_id"], "state": row["state"], "value": row["value"], "language": row["language"]} for row in snapshot["evidence"]]
    basis = {"synthetic": True, "scenario": survey.scenario, "method_version": snapshot["method_version"], "period": snapshot["period"], "collection_kind": snapshot["collection_kind"], "total_responses": snapshot["total_responses"], "case_count": snapshot["case_count"], "minimum_group_size": snapshot["minimum_group_size"], "metrics": snapshot["questions"], "evidence": evidence}
    return basis, snapshot, {alias: original for original, alias in aliases.items()}, snapshot["fingerprint"]


def source_current(job, survey, database):
    if job.prompt_signature != prompt_signature(job.kind) or job.survey_revision != survey.revision:
        return False
    try:
        basis, _, _, source = input_basis(survey, job.kind, database, department=job.snapshot.get("department"), date_from=date.fromisoformat(job.snapshot["period"]["date_from"]) if job.kind == "analysis" and job.snapshot["period"]["date_from"] else None, date_to=date.fromisoformat(job.snapshot["period"]["date_to"]) if job.kind == "analysis" and job.snapshot["period"]["date_to"] else None)
        return source == job.source_fingerprint and fingerprint(job.kind, job.language, basis) == job.input_fingerprint
    except HTTPException:
        return False


def public_result(job):
    result = deepcopy(job.result)
    if not result or job.kind != "analysis":
        return result
    groups = [result["summary_sources"], *(item["sources"] for item in result["themes"]), *(item["sources"] for item in result["suggested_actions"])]
    for group in groups:
        for ref in group:
            if ref["kind"] == "answer":
                ref["response_id"] = job.response_map[ref["response_id"]]
    return result


def serialize_job(job, database, *, detailed=True):
    from hr_platform.auth.models import HRUser
    from hr_platform.surveys.models import Survey
    author = database.get(HRUser, job.created_by_id)
    survey = database.get(Survey, job.survey_id)
    result = {"id": job.id, "survey_id": job.survey_id, "kind": job.kind, "language": job.language, "state": job.state, "attempts": job.attempts, "created_at": utc(job.created_at).isoformat(), "started_at": utc(job.started_at).isoformat() if job.started_at else None, "finished_at": utc(job.finished_at).isoformat() if job.finished_at else None, "available_at": utc(job.available_at).isoformat(), "author": author.email, "survey_revision": job.survey_revision, "source_fingerprint": job.source_fingerprint, "input_fingerprint": job.input_fingerprint, "prompt_version": job.prompt_version, "requested_model": job.requested_model, "actual_model": job.actual_model, "error_code": job.error_code, "source_current": bool(survey and source_current(job, survey, database))}
    if detailed:
        result.update(result=public_result(job), snapshot=job.snapshot, usage=job.usage)
    return result


def create_job(survey_id, payload, context, database):
    require_demo_database(database)
    survey = get_company_survey(survey_id, database, lock=True)
    command = hashlib.sha256(canonical({"survey_id": survey_id, **payload.model_dump(mode="json")}).encode()).hexdigest()
    previous = database.get(AIJob, str(payload.request_id))
    if previous:
        if previous.created_by_id != context.user.id or previous.command_hash != command:
            raise HTTPException(409, "AI command ID was already used")
        return serialize_job(previous, database)
    try:
        settings = get_ai_settings()
    except AIUnavailable as error:
        raise HTTPException(409, "AI unavailable: " + str(error)) from None
    from hr_platform.ai.models import AIQueueGate
    gate = database.get(AIQueueGate, 1)
    if gate and gate.paused_reason:
        raise HTTPException(409, "AI queue paused: " + gate.paused_reason)
    if Scenario(survey.scenario) not in CURRENT_SCENARIOS:
        raise HTTPException(409, "Historical surveys are read-only")
    if survey.revision != payload.expected_revision:
        raise HTTPException(409, "The survey changed; refresh before requesting AI")
    active = database.scalar(select(AIJob).where(AIJob.survey_id == survey_id, AIJob.kind == payload.kind, AIJob.state.in_(ACTIVE_STATES)))
    if active:
        raise HTTPException(409, "An AI job for this survey is already active")
    basis, snapshot, mapping, source = input_basis(survey, payload.kind, database, date_from=payload.date_from, date_to=payload.date_to, department=payload.department)
    if source != payload.source_fingerprint:
        raise HTTPException(409, "The analysis basis changed; refresh before requesting AI")
    try:
        build_request(payload.kind, payload.language, basis)
    except ValueError:
        raise HTTPException(422, "AI input is too large; choose a smaller analysis period") from None
    job = AIJob(id=str(payload.request_id), survey_id=survey_id, kind=payload.kind, language=payload.language, created_by_id=context.user.id, command_hash=command, survey_revision=survey.revision, source_fingerprint=source, input_fingerprint=fingerprint(payload.kind, payload.language, basis), basis=basis, snapshot=snapshot, response_map=mapping, prompt_version=prompt_version(payload.kind), prompt_signature=prompt_signature(payload.kind), requested_model=settings.model, expected_model=settings.actual_model)
    database.add(job)
    try:
        database.commit()
    except IntegrityError:
        database.rollback()
        raise HTTPException(409, "AI command ID or active job already exists") from None
    return serialize_job(job, database)
