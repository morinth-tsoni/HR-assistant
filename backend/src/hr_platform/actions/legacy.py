"""Compatibility projection of legacy items; the action rows remain authoritative."""
from datetime import UTC, datetime
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import object_session

from hr_platform.actions.models import HRAction
from hr_platform.actions.service import add_event
from hr_platform.surveys.report_schemas import ActionsRead


def legacy_actions(survey):
    database = object_session(survey)
    if database is None:
        raise ValueError("Legacy action projection requires an attached survey; archived JSON is not a live plan")
    rows = database.scalars(select(HRAction).where(HRAction.survey_id == survey.id, HRAction.legacy_id.is_not(None), HRAction.removed_at.is_(None)).order_by(HRAction.created_at, HRAction.id))
    updated_at = survey.actions_updated_at
    if updated_at and updated_at.tzinfo is None:
        updated_at = updated_at.replace(tzinfo=UTC)
    return ActionsRead(items=[{"id": row.legacy_id, "description": row.description, "owner": row.owner, "due_date": row.due_date, "completed": row.status == "completed"} for row in rows], revision=survey.actions_revision, updated_at=updated_at)


def replace_legacy_plan(survey, payload, context, database):
    if survey.actions_revision != payload.expected_revision:
        raise HTTPException(status_code=409, detail="The action plan changed. Reload before saving")
    existing = {row.legacy_id: row for row in database.scalars(select(HRAction).where(HRAction.survey_id == survey.id, HRAction.legacy_id.is_not(None)).with_for_update())}
    wanted = {item.id for item in payload.items}
    now = datetime.now(UTC)
    for item in payload.items:
        action = existing.get(item.id)
        if action and action.removed_at:
            raise HTTPException(status_code=409, detail="A removed legacy action cannot reuse its historical local ID")
        fresh = action is None
        if fresh:
            action = HRAction(id=str(uuid4()), survey_id=survey.id, source_kind="survey", source_snapshot={"kind": "survey", "survey_title": survey.title}, legacy_id=item.id, legacy_snapshot=item.model_dump(mode="json"), description=item.description, created_by_id=context.user.id)
            database.add(action)
            database.flush()
        elif action.description == item.description and action.owner == item.owner and action.due_date == item.due_date and (action.status == "completed") == item.completed:
            continue
        else:
            action.revision += 1
        before = action.status
        action.description, action.owner, action.due_date = item.description, item.owner, item.due_date
        action.status = "completed" if item.completed else "planned" if before == "completed" else before
        if item.completed and before != "completed":
            action.completed_at = now
        elif not item.completed:
            action.completed_at = None
        action.updated_at, action.updated_by_id = now, context.user.id
        add_event(action, database, context, "legacy_created" if fresh else "legacy_updated")
    for identifier, action in existing.items():
        if identifier not in wanted and action.removed_at is None:
            action.removed_at, action.status, action.completed_at = now, "cancelled", None
            action.cancellation_note = "Снято в прежнем плане"
            action.updated_at, action.updated_by_id = now, context.user.id
            action.revision += 1
            add_event(action, database, context, "legacy_removed")
    survey.actions_revision += 1
    survey.actions_updated_at = now
    database.flush()
    result = legacy_actions(survey)
    database.commit()
    return result
