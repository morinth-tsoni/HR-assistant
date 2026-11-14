from datetime import UTC, date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from hr_platform.actions.models import HRAction, ActionEvent
from hr_platform.actions.schemas import ActionCreate, ActionSource, ActionUpdate, Status
from hr_platform.actions.service import create_action, change_action, serialize_action, check_source
from hr_platform.auth.dependencies import AuthenticatedContext, get_authenticated_context, require_csrf
from hr_platform.auth.models import HRUser
from hr_platform.database import get_database_session
from hr_platform.surveys.analysis import utc
from hr_platform.surveys.models import Survey
from hr_platform.surveys.schemas import Scenario
from hr_platform.surveys.router import get_company_survey

router = APIRouter(prefix="/api/actions", tags=["actions"])


@router.get("")
def list_actions(survey_id: str | None = None, case_id: str | None = None, response_id: str | None = None, analysis_version_id: str | None = None, theme_id: str | None = None, scenario: Scenario | None = None, status: Status | None = None, owner: str | None = Query(None, max_length=120), q: str | None = Query(None, max_length=120), deadline: Literal["overdue", "today", "upcoming", "none"] | None = None, due_from: date | None = None, due_to: date | None = None, offset: int = Query(0, ge=0), limit: int = Query(30, ge=1, le=100), _: AuthenticatedContext = Depends(get_authenticated_context), database: Session = Depends(get_database_session)):
    if due_from and due_to and due_from > due_to:
        raise HTTPException(status_code=422, detail="Invalid due-date period")
    today = datetime.now(UTC).date()
    is_overdue = HRAction.status.in_(("planned", "in_progress")) & (HRAction.due_date < today)
    conditions = [HRAction.removed_at.is_(None)]
    for column, value in ((HRAction.survey_id, survey_id), (HRAction.case_id, case_id), (HRAction.response_id, response_id), (HRAction.analysis_version_id, analysis_version_id), (HRAction.theme_id, theme_id), (HRAction.status, status)):
        if value is not None:
            conditions.append(column == value)
    if scenario:
        conditions.append(Survey.scenario == scenario.value)
    if owner:
        conditions.append(func.lower(HRAction.owner).contains(owner.lower(), autoescape=True))
    if q:
        conditions.append(func.lower(HRAction.description).contains(q.lower(), autoescape=True))
    if due_from:
        conditions.append(HRAction.due_date >= due_from)
    if due_to:
        conditions.append(HRAction.due_date <= due_to)
    if deadline:
        conditions.append({"overdue": is_overdue, "today": HRAction.due_date == today, "upcoming": HRAction.due_date > today, "none": HRAction.due_date.is_(None)}[deadline])
    statement = select(HRAction).join(Survey, Survey.id == HRAction.survey_id).where(*conditions)
    count = database.scalar(select(func.count()).select_from(statement.subquery()))
    rows = database.scalars(statement.order_by(case((is_overdue, 0), else_=1), HRAction.due_date.asc().nulls_last(), HRAction.updated_at.desc(), HRAction.id).offset(offset).limit(limit))
    return {"items": [serialize_action(row, database, today) for row in rows], "total": count, "offset": offset, "limit": limit, "as_of_date": today.isoformat()}


@router.post("", status_code=201)
def add_action(payload: ActionCreate, context: AuthenticatedContext = Depends(require_csrf), database: Session = Depends(get_database_session)):
    return create_action(payload, context, database)


@router.get("/source")
def source_preview(survey_id: str, source_kind: Literal["survey", "response", "theme"], response_id: str | None = None, analysis_version_id: str | None = None, theme_id: str | None = None, ai_job_id: str | None = None, ai_action_index: int | None = None, _: AuthenticatedContext = Depends(get_authenticated_context), database: Session = Depends(get_database_session)):
    from pydantic import ValidationError
    try:
        payload = ActionSource(survey_id=survey_id, source_kind=source_kind, response_id=response_id, analysis_version_id=analysis_version_id, theme_id=theme_id, ai_job_id=ai_job_id, ai_action_index=ai_action_index)
    except ValidationError:
        raise HTTPException(status_code=422, detail="Invalid action source") from None
    survey = get_company_survey(survey_id, database, lock=True)
    snapshot, case_id = check_source(payload, survey, database)
    path = f"/surveys/{survey.id}/responses/{response_id}" if source_kind == "response" else f"/surveys/{survey.id}/results?version={snapshot['analysis_revision']}#theme-{theme_id}" if source_kind == "theme" else f"/surveys/{survey.id}/results"
    if ai_job_id:
        path += f"?ai_job={ai_job_id}"
    return {**payload.model_dump(), "case_id": case_id, "source_snapshot": snapshot, "source_url": path}


def get_action(action_id, database):
    action = database.get(HRAction, action_id)
    if action is None:
        raise HTTPException(status_code=404, detail="Action not found")
    return action


@router.get("/{action_id}")
def read_action(action_id: str, _: AuthenticatedContext = Depends(get_authenticated_context), database: Session = Depends(get_database_session)):
    return serialize_action(get_action(action_id, database), database)


@router.patch("/{action_id}")
def patch_action(action_id: str, payload: ActionUpdate, context: AuthenticatedContext = Depends(require_csrf), database: Session = Depends(get_database_session)):
    return change_action(action_id, payload, context, database)


@router.get("/{action_id}/history")
def action_history(action_id: str, _: AuthenticatedContext = Depends(get_authenticated_context), database: Session = Depends(get_database_session)):
    get_action(action_id, database)
    rows = database.scalars(select(ActionEvent).where(ActionEvent.action_id == action_id).order_by(ActionEvent.revision.desc()))
    return [{"revision": row.revision, "kind": row.kind, "created_at": utc(row.created_at).isoformat(), "actor_id": row.actor_id, "actor": database.get(HRUser, row.actor_id).email if row.actor_id else None, "snapshot": row.snapshot} for row in rows]
