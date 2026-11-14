from datetime import UTC, datetime
import hashlib
import json

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from hr_platform.actions.models import HRAction, ActionEvent
from hr_platform.actions.schemas import ActionFields
from hr_platform.auth.models import HRUser
from hr_platform.cases.models import SurveyInvitation
from hr_platform.surveys.analysis import utc
from hr_platform.surveys.models import Survey, SurveyResponse, AnalysisVersion
from hr_platform.surveys.router import get_company_survey


def command_hash(payload):
    data = payload.model_dump(mode="json")
    if data.get("ai_job_id") is None:
        data.pop("ai_job_id", None)
        data.pop("ai_action_index", None)
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def overdue(action, today=None):
    return action.status in {"planned", "in_progress"} and action.due_date is not None and action.due_date < (today or datetime.now(UTC).date())


def action_snapshot(action):
    names = ("id", "survey_id", "source_kind", "response_id", "case_id", "analysis_version_id", "theme_id", "source_snapshot", "legacy_id", "description", "owner", "due_date", "status", "expected_result", "effect_state", "observed_result", "cancellation_note", "completed_at", "removed_at", "revision", "created_by_id", "updated_by_id", "created_at", "updated_at")
    return {name: utc(value).isoformat() if isinstance(value := getattr(action, name), datetime) else value.isoformat() if hasattr(value, "isoformat") else value for name in names}


def serialize_action(action, database, today=None):
    today = today or datetime.now(UTC).date()
    survey = database.get(Survey, action.survey_id)
    version = database.get(AnalysisVersion, action.analysis_version_id) if action.analysis_version_id else None
    path = f"/surveys/{action.survey_id}/responses/{action.response_id}" if action.source_kind == "response" else f"/surveys/{action.survey_id}/results?version={version.revision}#theme-{action.theme_id}" if version else f"/surveys/{action.survey_id}/results"
    author = database.get(HRUser, action.updated_by_id) if action.updated_by_id else None
    ai = action.source_snapshot.get("ai_proposal")
    if ai:
        path = f"/surveys/{action.survey_id}/results?ai_job={ai['job_id']}"
    return {**action_snapshot(action), "ai_job_id": ai["job_id"] if ai else None, "ai_action_index": ai["action_index"] if ai else None, "scenario": survey.scenario, "survey_title": survey.title, "source_url": path, "overdue": overdue(action, today), "as_of_date": today.isoformat(), "updated_by": author.email if author else None, "read_only": action.removed_at is not None}


def add_event(action, database, context, kind, payload=None):
    database.flush()
    database.add(ActionEvent(action_id=action.id, revision=action.revision, command_id=str(payload.request_id) if payload else None, command_hash=command_hash(payload) if payload else None, actor_id=context.user.id if context else None, kind=kind, snapshot=action_snapshot(action)))


def update_fields(action, values, context):
    before = action.status
    for name in ActionFields.model_fields:
        setattr(action, name, getattr(values, name))
    if action.status == "completed" and before != "completed":
        action.completed_at = datetime.now(UTC)
    elif action.status != "completed":
        action.completed_at = None
    action.updated_at = datetime.now(UTC)
    action.updated_by_id = context.user.id


def check_source(payload, survey, database):
    source = {"survey_title": survey.title, "kind": payload.source_kind}
    case_id = None
    if payload.source_kind == "survey":
        if survey.status != "closed":
            raise HTTPException(status_code=409, detail="A survey-level action requires closed collection")
        if getattr(payload, "ai_job_id", None):
            from hr_platform.ai.models import AIJob
            from hr_platform.ai.service import public_result, source_current
            from hr_platform.database import require_demo_database
            require_demo_database(database)
            job = database.get(AIJob, payload.ai_job_id)
            if not job or job.survey_id != survey.id or job.kind != "analysis" or job.state != "succeeded" or not source_current(job, survey, database):
                raise HTTPException(409, "AI proposal is missing or stale")
            proposals = public_result(job)["suggested_actions"]
            if payload.ai_action_index >= len(proposals):
                raise HTTPException(422, "Unknown AI action proposal")
            proposal = proposals[payload.ai_action_index]
            source["ai_proposal"] = {"job_id": job.id, "action_index": payload.ai_action_index, "model": job.actual_model, "prompt_version": job.prompt_version, "input_fingerprint": job.input_fingerprint, "description": proposal["description"], "expected_result": proposal["expected_result"], "sources": proposal["sources"], "snapshot": job.snapshot}
    elif payload.source_kind == "response":
        if survey.collection_kind != "personal" or survey.status not in {"published", "closed"}:
            raise HTTPException(status_code=409, detail="Early actions require a completed named response")
        row = database.execute(select(SurveyResponse, SurveyInvitation).join(SurveyInvitation, SurveyResponse.invitation_id == SurveyInvitation.id).where(SurveyResponse.id == payload.response_id, SurveyResponse.survey_id == survey.id, SurveyInvitation.survey_id == survey.id, SurveyInvitation.completed_at.is_not(None), SurveyResponse.is_generated_demo.is_(False))).first()
        if row is None:
            raise HTTPException(status_code=404, detail="Named response not found")
        response, invitation = row
        case_id = invitation.case_id
        source.update(person_name=invitation.person_name_snapshot, submitted_at=utc(response.submitted_at).isoformat())
    else:
        if survey.status != "closed":
            raise HTTPException(status_code=409, detail="A report theme requires closed collection")
        # Apply the same raw-evidence boundary as the versioned report.
        from hr_platform.surveys.analysis_router import source_access
        if not source_access(survey, database):
            raise HTTPException(status_code=403, detail="Common theme actions require isolated demo storage")
        version = database.scalar(select(AnalysisVersion).where(AnalysisVersion.id == payload.analysis_version_id, AnalysisVersion.survey_id == survey.id))
        theme = next((item for item in version.themes if item["id"] == payload.theme_id), None) if version else None
        if theme is None:
            raise HTTPException(status_code=404, detail="Saved analysis theme not found")
        source.update(analysis_revision=version.revision, theme_title=theme["title"])
    return source, case_id


def _create_action(payload, context, database):
    survey = get_company_survey(payload.survey_id, database, lock=True)
    previous = database.get(HRAction, str(payload.request_id))
    if previous is not None:
        if previous.created_by_id != context.user.id or previous.create_hash != command_hash(payload) or previous.survey_id != survey.id:
            raise HTTPException(status_code=409, detail="Action request ID already used for different content")
        return serialize_action(previous, database)
    source, case_id = check_source(payload, survey, database)
    action = HRAction(id=str(payload.request_id), survey_id=survey.id, source_kind=payload.source_kind, response_id=payload.response_id, analysis_version_id=payload.analysis_version_id, theme_id=payload.theme_id, case_id=case_id, source_snapshot=source, created_by_id=context.user.id, create_hash=command_hash(payload))
    update_fields(action, payload, context)
    database.add(action)
    add_event(action, database, context, "created")
    survey.actions_revision += 1
    survey.actions_updated_at = datetime.now(UTC)
    result = serialize_action(action, database)
    database.commit()
    return result


def locked_action(action_id, database):
    survey_id = database.scalar(select(HRAction.survey_id).where(HRAction.id == action_id))
    if survey_id is None:
        raise HTTPException(status_code=404, detail="Action not found")
    survey = get_company_survey(survey_id, database, lock=True)
    action = database.scalar(select(HRAction).where(HRAction.id == action_id).execution_options(populate_existing=True).with_for_update())
    return survey, action


def _change_action(action_id, payload, context, database):
    survey, action = locked_action(action_id, database)
    previous = database.scalar(select(ActionEvent).where(ActionEvent.command_id == str(payload.request_id)))
    if previous is not None:
        if previous.action_id != action_id or previous.actor_id != context.user.id or previous.command_hash != command_hash(payload):
            raise HTTPException(status_code=409, detail="Action update request ID already used for different content")
        return serialize_action(action, database)
    if action.removed_at is not None or action.revision != payload.expected_revision:
        raise HTTPException(status_code=409, detail="Action changed; compare the saved revision before saving")
    update_fields(action, payload, context)
    action.revision += 1
    add_event(action, database, context, "updated", payload)
    survey.actions_revision += 1
    survey.actions_updated_at = datetime.now(UTC)
    result = serialize_action(action, database)
    database.commit()
    return result


def create_action(payload, context, database):
    try:
        return _create_action(payload, context, database)
    except IntegrityError:
        database.rollback()
        if database.get(HRAction, str(payload.request_id)):
            raise HTTPException(status_code=409, detail="Action request ID was concurrently used") from None
        raise


def change_action(action_id, payload, context, database):
    try:
        return _change_action(action_id, payload, context, database)
    except IntegrityError:
        database.rollback()
        if database.scalar(select(ActionEvent.id).where(ActionEvent.command_id == str(payload.request_id))):
            raise HTTPException(status_code=409, detail="Action update request ID was concurrently used") from None
        raise
