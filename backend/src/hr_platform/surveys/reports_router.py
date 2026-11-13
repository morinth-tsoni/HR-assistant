from datetime import UTC, datetime
import random

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from hr_platform.auth.dependencies import AuthenticatedContext, get_authenticated_context, require_csrf
from hr_platform.database import get_database_session, require_demo_database
from hr_platform.settings import is_demo_mode
from hr_platform.surveys.collection import require_synthetic_collection
from hr_platform.surveys.models import Survey, SurveyResponse
from hr_platform.cases.models import SurveyInvitation
from hr_platform.surveys.analysis import eligible_responses
from hr_platform.surveys.report_schemas import ActionsRead, ActionsUpdate, CategoryUpdate, DemoResponseCreate, SurveyReport
from hr_platform.surveys.reporting import actions_for, build_report
from hr_platform.surveys.router import get_company_survey
from hr_platform.surveys.schemas import QuestionType, SurveyQuestion


router = APIRouter(prefix="/api/surveys", tags=["reports and demo"])


def require_closed(survey: Survey) -> None:
    if survey.status != "closed":
        raise HTTPException(status_code=409, detail="Close collection before viewing the report or planning actions")


def require_legacy_report(survey: Survey) -> None:
    if survey.collection_kind != "common" or any(item["type"] not in {"scale", "text"} for item in (survey.published_questions or survey.questions)):
        raise HTTPException(status_code=409, detail="Legacy plans, generation and categories require a common scale/text survey; use analysis for current results")


@router.get("/{survey_id}/report", response_model=SurveyReport)
def read_report(
    survey_id: str,
    context: AuthenticatedContext = Depends(get_authenticated_context),
    database: Session = Depends(get_database_session),
) -> SurveyReport:
    survey = get_company_survey(survey_id, database)
    require_closed(survey)
    # Raw comments are only exposed after BOTH configuration and persistent DB identity checks.
    demo = is_demo_mode()
    if demo:
        require_demo_database(database)
    responses = database.scalars(select(SurveyResponse).where(SurveyResponse.survey_id == survey.id).order_by(SurveyResponse.id)).all()
    invitations = {row.id: row for row in database.scalars(select(SurveyInvitation).where(SurveyInvitation.survey_id == survey.id))} if survey.collection_kind == "personal" else {}
    return build_report(survey, eligible_responses(survey, responses, invitations), demo_mode=demo)


@router.put("/{survey_id}/actions", response_model=ActionsRead)
def save_actions(
    survey_id: str,
    payload: ActionsUpdate,
    context: AuthenticatedContext = Depends(require_csrf),
    database: Session = Depends(get_database_session),
) -> ActionsRead:
    survey = get_company_survey(survey_id, database, lock=True)
    require_closed(survey)
    require_legacy_report(survey)
    if survey.actions_revision != payload.expected_revision:
        raise HTTPException(status_code=409, detail="The action plan changed. Reload the report before saving")
    survey.action_plan = [item.model_dump(mode="json") for item in payload.items]
    survey.actions_revision += 1
    survey.actions_updated_at = datetime.now(UTC)
    database.commit()
    return actions_for(survey)


@router.post("/{survey_id}/demo-responses", status_code=201)
def generate_demo_responses(
    survey_id: str,
    payload: DemoResponseCreate,
    context: AuthenticatedContext = Depends(require_csrf),
    database: Session = Depends(get_database_session),
) -> dict[str, int]:
    require_demo_database(database)
    require_synthetic_collection()
    survey = get_company_survey(survey_id, database, lock=True)
    if survey.status != "published":
        raise HTTPException(status_code=409, detail="Demo responses require an open published survey")
    require_legacy_report(survey)
    if database.scalar(select(SurveyResponse.id).where(SurveyResponse.survey_id == survey.id, SurveyResponse.is_generated_demo.is_(True)).limit(1)):
        raise HTTPException(status_code=409, detail="Generated demo responses already exist for this survey")
    rng = random.Random(payload.seed)
    questions = [SurveyQuestion.model_validate(raw) for raw in survey.published_questions]
    examples = {
        "ru": ["Вымышленный пример: полезен понятный список задач.", "Вымышленный пример: нужна короткая встреча команды.", "Вымышленный пример: помогла бы инструкция по инструментам."],
        "kk": ["Ойдан шығарылған мысал: тапсырмалар тізімі көмектесер еді.", "Ойдан шығарылған мысал: қысқа командалық кездесу қажет.", "Ойдан шығарылған мысал: құралдар бойынша нұсқаулық көмектесер еді."],
    }
    for index in range(payload.count):
        language = "ru" if index % 2 == 0 else "kk"
        answers = {}
        for question in questions:
            if not question.required and rng.random() < 0.25:
                continue
            answers[question.id] = rng.randint(question.scale_min, question.scale_max) if question.type == QuestionType.SCALE else rng.choice(examples[language])
        database.add(SurveyResponse(survey_id=survey.id, answers=answers, language=language, is_generated_demo=True))
    database.commit()
    return {"created": payload.count}


@router.put("/{survey_id}/comments/{response_id}/{question_id}/category")
def categorize_comment(
    survey_id: str,
    response_id: str,
    question_id: str,
    payload: CategoryUpdate,
    context: AuthenticatedContext = Depends(require_csrf),
    database: Session = Depends(get_database_session),
) -> dict[str, str | None]:
    require_demo_database(database)
    survey = get_company_survey(survey_id, database)
    require_closed(survey)
    require_legacy_report(survey)
    response = database.scalar(select(SurveyResponse).where(SurveyResponse.id == response_id, SurveyResponse.survey_id == survey.id).with_for_update())
    question = next((item for item in survey.published_questions if item["id"] == question_id and item["type"] == "text"), None)
    value = response.answers.get(question_id) if response and isinstance(response.answers, dict) else None
    if question is None or not isinstance(value, str) or not value.strip() or len(value) > 4000:
        raise HTTPException(status_code=404, detail="Demo comment not found")
    categories = dict(response.comment_categories or {})
    if payload.category:
        categories[question_id] = payload.category
    else:
        categories.pop(question_id, None)
    response.comment_categories = categories
    database.commit()
    return {"category": payload.category}
