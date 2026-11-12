from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from hr_platform.auth.security import require_same_origin
from hr_platform.database import get_database_session
from hr_platform.surveys.collection import require_synthetic_collection
from hr_platform.surveys.models import Survey, SurveyResponse
from hr_platform.surveys.schemas import PublicResponseCreate, PublicSurveyRead, QuestionType, SurveyQuestion


router = APIRouter(prefix="/api/public/surveys", tags=["public surveys"])


def get_open_survey(token: str, database: Session, *, lock: bool = False) -> Survey:
    require_synthetic_collection()
    query = select(Survey).where(Survey.public_token == token)
    if lock:
        query = query.with_for_update()
    survey = database.scalar(query)
    if survey is None or survey.status == "draft":
        raise HTTPException(status_code=404, detail="Survey not found")
    if survey.status != "published":
        raise HTTPException(status_code=410, detail="Survey collection is closed")
    return survey


@router.get("/{token}", response_model=PublicSurveyRead)
def read_public_survey(token: str, database: Session = Depends(get_database_session)) -> PublicSurveyRead:
    survey = get_open_survey(token, database)
    return PublicSurveyRead(title=survey.title, objective=survey.objective, questions=survey.published_questions)


@router.post("/{token}/responses", status_code=201)
def submit_response(
    token: str,
    payload: PublicResponseCreate,
    request: Request,
    database: Session = Depends(get_database_session),
) -> dict[str, str]:
    require_same_origin(request)
    # Share the row lock with close/publish/edit, so a submission cannot commit
    # after a concurrent close has committed (PostgreSQL).
    survey = get_open_survey(token, database, lock=True)
    questions = [SurveyQuestion.model_validate(item) for item in survey.published_questions]
    if payload.answers.keys() - {question.id for question in questions}:
        raise HTTPException(status_code=422, detail="Unknown question ID")
    answers: dict[str, str | int] = {}
    for question in questions:
        value = payload.answers.get(question.id)
        if value is None or (isinstance(value, str) and not value.strip()):
            if question.required:
                raise HTTPException(status_code=422, detail="A required answer is missing")
            continue
        if question.type == QuestionType.SCALE:
            if type(value) is not int or not question.scale_min <= value <= question.scale_max:
                raise HTTPException(status_code=422, detail="Invalid scale answer")
        elif not isinstance(value, str):
            raise HTTPException(status_code=422, detail="Invalid text answer")
        answers[question.id] = value.strip() if isinstance(value, str) else value
    database.add(SurveyResponse(survey_id=survey.id, answers=answers, language=payload.language))
    database.commit()
    return {"status": "accepted"}
