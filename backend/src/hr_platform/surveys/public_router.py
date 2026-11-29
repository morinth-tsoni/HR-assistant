from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from hr_platform.auth.security import require_same_origin, token_digest
from hr_platform.cases.models import SurveyInvitation
from hr_platform.database import get_database_session
from hr_platform.surveys.collection import get_collection_mode, is_live_collection, require_synthetic_collection
from hr_platform.surveys.models import Survey, SurveyResponse
from hr_platform.surveys.participation import participation_notice
from hr_platform.surveys.schemas import PublicResponseCreate, PublicSurveyRead, QuestionType, SurveyQuestion

router = APIRouter(prefix="/api/public", tags=["employee collection"])


def get_open_survey(token: str, database: Session, *, lock: bool = False) -> Survey:
    require_synthetic_collection()
    query = select(Survey).where(Survey.public_token == token, Survey.collection_kind == "common")
    survey = database.scalar(query.with_for_update() if lock else query)
    if survey is None or survey.status == "draft":
        raise HTTPException(status_code=404, detail="survey_not_found")
    if survey.status != "published":
        raise HTTPException(status_code=410, detail="collection_closed")
    return survey


def get_open_invitation(token: str, database: Session, *, lock: bool = False) -> tuple[Survey, SurveyInvitation]:
    require_synthetic_collection()
    digest = token_digest(token)
    # Read identifiers only; never cache a stale invitation entity before locks.
    target = database.execute(select(SurveyInvitation.survey_id, SurveyInvitation.id).where(SurveyInvitation.token_hash == digest)).first()
    if target is None:
        raise HTTPException(status_code=404, detail="invitation_not_found")
    query = select(Survey).where(Survey.id == target.survey_id)
    survey = database.scalar(query.with_for_update() if lock else query)
    if survey is None or survey.status == "draft":
        raise HTTPException(status_code=404, detail="invitation_not_found")
    query = select(SurveyInvitation).where(SurveyInvitation.id == target.id, SurveyInvitation.token_hash == digest).execution_options(populate_existing=True)
    invitation = database.scalar(query.with_for_update() if lock else query)
    if invitation is None:
        raise HTTPException(status_code=404, detail="invitation_not_found")
    if survey.status != "published":
        raise HTTPException(status_code=410, detail="collection_closed")
    if invitation.completed_at is not None:
        raise HTTPException(status_code=409, detail="invitation_used")
    if invitation.revoked_at is not None:
        raise HTTPException(status_code=410, detail="invitation_revoked")
    expiry = invitation.expires_at
    if expiry is not None and expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=UTC)
    if expiry is None or expiry <= datetime.now(UTC):
        raise HTTPException(status_code=410, detail="invitation_expired")
    return survey, invitation


def public_form(survey: Survey, person_name: str | None = None) -> PublicSurveyRead:
    return PublicSurveyRead(
        title=survey.title,
        objective=survey.objective,
        questions=survey.published_questions,
        collection_mode=get_collection_mode(),
        participation=participation_notice("personal") if person_name else survey.participation_notice or participation_notice(survey.collection_kind),
        person_name=person_name,
    )


def validate_answers(survey: Survey, payload: PublicResponseCreate) -> dict:
    if not is_live_collection() and not payload.synthetic_acknowledged:
        raise HTTPException(status_code=422, detail="Only synthetic demonstration responses are allowed")
    questions = [SurveyQuestion.model_validate(item) for item in survey.published_questions]
    if payload.answers.keys() - {question.id for question in questions}:
        raise HTTPException(status_code=422, detail="Unknown question ID")
    answers = {}
    for question in questions:
        value = payload.answers.get(question.id)
        if value is None or isinstance(value, str) and not value.strip() or isinstance(value, list) and not value:
            if question.required:
                raise HTTPException(status_code=422, detail="A required answer is missing")
            continue
        if question.type == QuestionType.SCALE:
            valid = type(value) is int and question.scale_min <= value <= question.scale_max
        elif question.type == QuestionType.TEXT:
            valid = isinstance(value, str)
        elif question.type == QuestionType.SINGLE_CHOICE:
            valid = isinstance(value, str) and value in {option.id for option in question.options}
        else:
            valid = isinstance(value, list) and len(value) == len(set(value)) and set(value) <= {option.id for option in question.options}
        if not valid:
            raise HTTPException(status_code=422, detail="Invalid answer for the published question")
        answers[question.id] = value.strip() if question.type == QuestionType.TEXT else value
    return answers


@router.get("/surveys/{token}", response_model=PublicSurveyRead)
def read_public_survey(token: str, database: Session = Depends(get_database_session)) -> PublicSurveyRead:
    return public_form(get_open_survey(token, database))


@router.post("/surveys/{token}/responses", status_code=201)
def submit_response(token: str, payload: PublicResponseCreate, request: Request, database: Session = Depends(get_database_session)) -> dict[str, str]:
    require_same_origin(request)
    survey = get_open_survey(token, database, lock=True)
    database.add(SurveyResponse(survey_id=survey.id, answers=validate_answers(survey, payload), language=payload.language))
    database.commit()
    return {"status": "accepted"}


@router.get("/invitations/{token}", response_model=PublicSurveyRead)
def read_personal_form(token: str, database: Session = Depends(get_database_session)) -> PublicSurveyRead:
    survey, invitation = get_open_invitation(token, database)
    form = public_form(survey, invitation.person_name_snapshot)
    form.participation = participation_notice("personal")
    return form


def accept_personal(token: str, payload: PublicResponseCreate, database: Session) -> None:
    survey, invitation = get_open_invitation(token, database, lock=True)
    answers = validate_answers(survey, payload)
    used = database.execute(update(SurveyInvitation).where(
        SurveyInvitation.id == invitation.id, SurveyInvitation.completed_at.is_(None)
    ).values(completed_at=datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)))
    if used.rowcount != 1:
        raise HTTPException(409, "invitation_used")
    database.add(SurveyResponse(survey_id=survey.id, department=invitation.department,
                                answers=answers, language=payload.language))
    database.commit()



@router.post("/invitations/{token}/responses", status_code=201)
def submit_personal_response(token: str, payload: PublicResponseCreate, request: Request, database: Session = Depends(get_database_session)) -> dict[str, str]:
    require_same_origin(request)
    accept_personal(token, payload, database)
    return {"status": "accepted"}
