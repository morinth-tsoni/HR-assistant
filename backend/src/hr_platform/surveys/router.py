from copy import deepcopy
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from hr_platform.auth.dependencies import AuthenticatedContext, get_authenticated_context, require_csrf
from hr_platform.database import get_database_session
from hr_platform.auth.security import new_token
from hr_platform.surveys.collection import require_synthetic_collection
from hr_platform.surveys.models import Survey
from hr_platform.cases.models import SurveyInvitation
from hr_platform.surveys.participation import participation_notice
from hr_platform.surveys.schemas import (
    CURRENT_SCENARIOS,
    ExpectedRevision,
    Scenario,
    SurveyCreate,
    SurveyRead,
    SurveyStatus,
    SurveyTemplateRead,
    SurveyUpdate,
)
from hr_platform.surveys.templates import SURVEY_TEMPLATES
from hr_platform.surveys.catalog import TEMPLATE_CATALOG


router = APIRouter(prefix="/api/surveys", tags=["surveys"])


def serialize_survey(survey: Survey) -> SurveyRead:
    return SurveyRead.model_validate(survey)


def get_company_survey(survey_id: str, database: Session, *, lock: bool = False) -> Survey:
    query = select(Survey).where(Survey.id == survey_id)
    if lock:
        query = query.with_for_update()
    survey = database.scalar(query)
    if survey is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Survey not found")
    return survey


@router.get("/templates", response_model=list[SurveyTemplateRead])
def list_survey_templates(
    _: AuthenticatedContext = Depends(get_authenticated_context),
) -> list[SurveyTemplateRead]:
    return list(TEMPLATE_CATALOG.values())


@router.post("", response_model=SurveyRead, status_code=status.HTTP_201_CREATED)
def create_survey(
    payload: SurveyCreate,
    context: AuthenticatedContext = Depends(require_csrf),
    database: Session = Depends(get_database_session),
) -> SurveyRead:
    template = TEMPLATE_CATALOG.get(payload.template_id) if payload.template_id else SURVEY_TEMPLATES[payload.scenario]
    if template is None or template.scenario != payload.scenario:
        raise HTTPException(status_code=422, detail="Choose a template belonging to the selected direction")
    questions = payload.questions if payload.questions is not None else template.questions
    survey = Survey(
        created_by_id=context.user.id,
        title=payload.title,
        scenario=payload.scenario.value,
        collection_kind="common" if payload.scenario == Scenario.PULSE else "personal",
        template_id=template.id if payload.template_id else None,
        template_version=template.version if payload.template_id else None,
        objective=payload.objective,
        company_context=payload.company_context,
        status=SurveyStatus.DRAFT.value,
        questions=[question.model_dump(mode="json") for question in questions],
    )
    database.add(survey)
    database.commit()
    database.refresh(survey)
    return serialize_survey(survey)


@router.get("", response_model=list[SurveyRead])
def list_surveys(
    context: AuthenticatedContext = Depends(get_authenticated_context),
    database: Session = Depends(get_database_session),
) -> list[SurveyRead]:
    surveys = database.scalars(
        select(Survey)
        .order_by(Survey.updated_at.desc(), Survey.id)
    ).all()
    return [serialize_survey(survey) for survey in surveys]


@router.get("/{survey_id}", response_model=SurveyRead)
def read_survey(
    survey_id: str,
    context: AuthenticatedContext = Depends(get_authenticated_context),
    database: Session = Depends(get_database_session),
) -> SurveyRead:
    return serialize_survey(get_company_survey(survey_id, database))


@router.patch("/{survey_id}", response_model=SurveyRead)
def update_survey(
    survey_id: str,
    payload: SurveyUpdate,
    context: AuthenticatedContext = Depends(require_csrf),
    database: Session = Depends(get_database_session),
) -> SurveyRead:
    survey = get_company_survey(survey_id, database, lock=True)
    if survey.status != SurveyStatus.DRAFT.value:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only draft surveys can be edited")

    if survey.scenario not in CURRENT_SCENARIOS:
        raise HTTPException(status_code=409, detail="Historical scenarios are read-only")
    if survey.revision != payload.expected_revision:
        raise HTTPException(status_code=409, detail="Survey has changed; reload before applying changes")
    updates = payload.model_dump(exclude_unset=True, exclude={"expected_revision"}, mode="json")
    if not updates:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="No survey fields to update")
    if "questions" in updates and updates["questions"] is None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Questions cannot be null")
    for field, value in updates.items():
        setattr(survey, field, value)

    survey.updated_at = datetime.now(UTC)
    survey.revision += 1
    database.commit()
    database.refresh(survey)
    return serialize_survey(survey)


@router.delete("/{survey_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_survey(
    survey_id: str,
    expected_revision: int = Query(ge=1),
    context: AuthenticatedContext = Depends(require_csrf),
    database: Session = Depends(get_database_session),
) -> Response:
    survey = get_company_survey(survey_id, database, lock=True)
    if survey.status != SurveyStatus.DRAFT.value:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only draft surveys can be deleted")
    if survey.revision != expected_revision:
        raise HTTPException(status_code=409, detail="Survey has changed; reload before deleting")
    from hr_platform.actions.models import HRAction
    if database.scalar(select(HRAction.id).where(HRAction.survey_id == survey.id).limit(1)):
        raise HTTPException(status_code=409, detail="A draft with preserved action history cannot be deleted")
    if database.scalar(select(Survey.id).where(Survey.repeated_from_id == survey.id).limit(1)):
        raise HTTPException(status_code=409, detail="A source of survey history cannot be deleted")
    database.delete(survey)
    database.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{survey_id}/publish", response_model=SurveyRead)
def publish_survey(
    survey_id: str,
    payload: ExpectedRevision,
    context: AuthenticatedContext = Depends(require_csrf),
    database: Session = Depends(get_database_session),
) -> SurveyRead:
    require_synthetic_collection()
    survey = get_company_survey(survey_id, database, lock=True)
    if survey.status != SurveyStatus.DRAFT.value:
        raise HTTPException(status_code=409, detail="Only draft surveys can be published")
    if survey.revision != payload.expected_revision:
        raise HTTPException(status_code=409, detail="Survey has changed; review the saved version before publishing")
    if survey.scenario not in CURRENT_SCENARIOS:
        raise HTTPException(status_code=409, detail="Historical scenarios are read-only")
    if survey.collection_kind == "personal" and database.scalar(select(SurveyInvitation.id).where(SurveyInvitation.survey_id == survey.id).limit(1)) is None:
        raise HTTPException(status_code=409, detail="Attach at least one matching case before publishing a personal survey")
    # Validate the stored questionnaire before freezing it.
    SurveyCreate(title=survey.title, scenario=survey.scenario, questions=survey.questions)
    survey.published_questions = deepcopy(survey.questions)
    survey.participation_notice = participation_notice(survey.collection_kind)
    survey.public_token = new_token() if survey.collection_kind == "common" else None
    survey.published_at = datetime.now(UTC)
    survey.updated_at = survey.published_at
    survey.status = SurveyStatus.PUBLISHED.value
    survey.revision += 1
    database.commit()
    database.refresh(survey)
    return serialize_survey(survey)


@router.post("/{survey_id}/close", response_model=SurveyRead)
def close_survey(
    survey_id: str,
    context: AuthenticatedContext = Depends(require_csrf),
    database: Session = Depends(get_database_session),
) -> SurveyRead:
    survey = get_company_survey(survey_id, database, lock=True)
    if survey.status != SurveyStatus.PUBLISHED.value:
        raise HTTPException(status_code=409, detail="Only published surveys can be closed")
    survey.status = SurveyStatus.CLOSED.value
    survey.revision += 1
    survey.closed_at = datetime.now(UTC)
    survey.updated_at = survey.closed_at
    database.commit()
    database.refresh(survey)
    return serialize_survey(survey)
