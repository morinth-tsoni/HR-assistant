from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from hr_platform.auth.dependencies import get_authenticated_context, require_csrf
from hr_platform.database import get_database_session
from hr_platform.employees.importing import EMAIL
from hr_platform.surveys.models import Survey

from .models import RULES, Dispatch, Rule
from .service import SCENARIOS, dispatch

router = APIRouter(prefix="/api/automation", dependencies=[Depends(get_authenticated_context)])


class Settings(BaseModel):
    enabled: bool
    survey_id: str | None = None
    departments: list[str] = Field(default_factory=list, max_length=200)


class TestMessage(BaseModel):
    email: str = Field(max_length=254)
    survey_id: str


@router.get("")
def overview(db: Session = Depends(get_database_session)):
    rules = {r.id: r for r in db.scalars(select(Rule))}
    return {
        "rules": [
            {
                "id": k,
                "enabled": bool(k in rules and rules[k].enabled),
                "departments": rules[k].departments if k in rules else [],
                "survey_id": rules[k].survey_id if k in rules else None,
            }
            for k in RULES
        ],
        "logs": [
            {"rule": r.rule_id, "email": r.recipient, "state": r.state, "at": r.created_at}
            for r in db.scalars(select(Dispatch).order_by(Dispatch.created_at.desc()).limit(100))
        ],
    }


@router.put("/{rule_id}", dependencies=[Depends(require_csrf)])
def configure(rule_id: str, payload: Settings, db: Session = Depends(get_database_session)):
    if rule_id not in RULES:
        raise HTTPException(404, "Unknown rule")
    survey = db.get(Survey, payload.survey_id) if payload.survey_id else None
    if payload.enabled and (
        not survey or survey.status != "published" or survey.scenario != SCENARIOS[rule_id]
    ):
        raise HTTPException(422, "noSurvey")
    rule = db.get(Rule, rule_id) or Rule(id=rule_id)
    rule.enabled, rule.survey_id, rule.departments = payload.enabled, payload.survey_id, payload.departments
    db.add(rule)
    db.commit()
    return {"saved": True}


@router.post("/test", dependencies=[Depends(require_csrf)])
def test_message(payload: TestMessage, db: Session = Depends(get_database_session)):
    address = payload.email.strip().lower()
    if not EMAIL.fullmatch(address):
        raise HTTPException(422, "invalidEmail")
    state, path = dispatch(db, "test", address, str(uuid4()), payload.survey_id)
    if state not in {"sent", "console"}:
        raise HTTPException(429 if state == "limited" else 409, state)
    return {"state": state, "path": path}
