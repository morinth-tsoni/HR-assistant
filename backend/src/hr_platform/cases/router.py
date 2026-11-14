from datetime import UTC, date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from hr_platform.auth.dependencies import AuthenticatedContext, get_authenticated_context, require_csrf
from hr_platform.auth.models import HRUser
from hr_platform.cases.models import SurveyCase, SurveyInvitation
from hr_platform.database import get_database_session
from hr_platform.surveys.collection import require_synthetic_collection
from hr_platform.surveys.router import get_company_survey
from hr_platform.surveys.models import Survey, SurveyResponse


router = APIRouter(prefix="/api/cases", tags=["cases"])


class SyntheticInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    synthetic_acknowledged: StrictBool

    @field_validator("synthetic_acknowledged")
    @classmethod
    def require_synthetic(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Use only fictional demonstration cases")
        return value


class CaseCreate(SyntheticInput):
    case_type: Literal["onboarding", "exit"]
    person_name: str = Field(min_length=1, max_length=120)
    event_date: date
    department: str | None = Field(default=None, max_length=120)
    context: str | None = Field(default=None, max_length=2000)
    responsible_hr_id: str | None = Field(default=None, max_length=36)


class CaseUpdate(SyntheticInput):
    expected_revision: int = Field(ge=1, strict=True)
    person_name: str | None = Field(default=None, min_length=1, max_length=120)
    event_date: date | None = None
    department: str | None = Field(default=None, max_length=120)
    context: str | None = Field(default=None, max_length=2000)
    responsible_hr_id: str | None = Field(default=None, max_length=36)


class InvitationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    case_id: str
    survey_id: str
    created_at: datetime
    expires_at: datetime | None
    revoked_at: datetime | None
    completed_at: datetime | None
    link_revision: int
    issued: bool = False
    person_name_snapshot: str | None = None
    response_id: str | None = None
    survey_title: str = ""
    survey_status: str = ""
    status: str = "pending"


def serialize_invitation(invitation: SurveyInvitation, database: Session) -> InvitationRead:
    result = InvitationRead.model_validate(invitation)
    survey = database.get(Survey, invitation.survey_id)
    result.survey_title = survey.title
    result.survey_status = survey.status
    result.issued = invitation.token_hash is not None
    result.response_id = database.scalar(select(SurveyResponse.id).where(SurveyResponse.invitation_id == invitation.id))
    expiry = invitation.expires_at
    if expiry is not None and expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=UTC)
    result.status = "completed" if invitation.completed_at else "closed" if survey.status == "closed" else "revoked" if invitation.revoked_at else "expired" if expiry and expiry <= datetime.now(UTC) else "issued" if result.issued else "pending"
    return result


class CaseRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    case_type: str
    person_name: str
    event_date: date
    department: str | None
    context: str | None
    responsible_hr_id: str | None
    created_by_id: str
    revision: int
    created_at: datetime
    updated_at: datetime
    invitations: list[InvitationRead] = Field(default_factory=list)


def get_case(case_id: str, database: Session, *, lock: bool = False) -> SurveyCase:
    query = select(SurveyCase).where(SurveyCase.id == case_id)
    case = database.scalar(query.with_for_update() if lock else query)
    if case is None:
        raise HTTPException(status_code=404, detail="Case not found")
    return case


def read_case_model(case: SurveyCase, database: Session) -> CaseRead:
    result = CaseRead.model_validate(case)
    result.invitations = [serialize_invitation(row, database) for row in database.scalars(
        select(SurveyInvitation).where(SurveyInvitation.case_id == case.id).order_by(SurveyInvitation.created_at, SurveyInvitation.id)
    )]
    return result


def validate_responsible(user_id: str | None, database: Session) -> None:
    if user_id is not None:
        user = database.get(HRUser, user_id)
        if user is None or not user.is_active:
            raise HTTPException(status_code=422, detail="Responsible HR must be an active account")


@router.get("", response_model=list[CaseRead])
def list_cases(
    _: AuthenticatedContext = Depends(get_authenticated_context),
    database: Session = Depends(get_database_session),
) -> list[CaseRead]:
    return [read_case_model(case, database) for case in database.scalars(select(SurveyCase).order_by(SurveyCase.updated_at.desc(), SurveyCase.id))]


@router.post("", response_model=CaseRead, status_code=201)
def create_case(
    payload: CaseCreate,
    context: AuthenticatedContext = Depends(require_csrf),
    database: Session = Depends(get_database_session),
) -> CaseRead:
    require_synthetic_collection()
    validate_responsible(payload.responsible_hr_id, database)
    case = SurveyCase(created_by_id=context.user.id, **payload.model_dump(exclude={"synthetic_acknowledged"}))
    database.add(case)
    database.commit()
    database.refresh(case)
    return read_case_model(case, database)


@router.get("/hr-directory")
def hr_directory(
    _: AuthenticatedContext = Depends(get_authenticated_context),
    database: Session = Depends(get_database_session),
) -> list[dict[str, str]]:
    return [{"id": user.id, "email": user.email} for user in database.scalars(select(HRUser).where(HRUser.is_active.is_(True)).order_by(HRUser.email))]


@router.get("/{case_id}", response_model=CaseRead)
def read_case(
    case_id: str,
    _: AuthenticatedContext = Depends(get_authenticated_context),
    database: Session = Depends(get_database_session),
) -> CaseRead:
    return read_case_model(get_case(case_id, database), database)


@router.patch("/{case_id}", response_model=CaseRead)
def update_case(
    case_id: str,
    payload: CaseUpdate,
    _: AuthenticatedContext = Depends(require_csrf),
    database: Session = Depends(get_database_session),
) -> CaseRead:
    require_synthetic_collection()
    changes = payload.model_dump(exclude_unset=True, exclude={"expected_revision", "synthetic_acknowledged"})
    if not changes or any(key in changes and changes[key] is None for key in ("person_name", "event_date")):
        raise HTTPException(status_code=422, detail="Provide valid case fields")
    case = get_case(case_id, database, lock=True)
    if case.revision != payload.expected_revision:
        raise HTTPException(status_code=409, detail="Case has changed; reload before applying changes")
    if "responsible_hr_id" in changes:
        validate_responsible(changes["responsible_hr_id"], database)
    for key, value in changes.items():
        setattr(case, key, value)
    case.revision += 1
    case.updated_at = datetime.now(UTC)
    database.commit()
    database.refresh(case)
    return read_case_model(case, database)


@router.put("/{case_id}/surveys/{survey_id}", response_model=InvitationRead)
def attach_case(
    case_id: str,
    survey_id: str,
    _: AuthenticatedContext = Depends(require_csrf),
    database: Session = Depends(get_database_session),
) -> SurveyInvitation:
    require_synthetic_collection()
    survey = get_company_survey(survey_id, database, lock=True)
    case = get_case(case_id, database, lock=True)
    if survey.status not in {"draft", "published"} or survey.collection_kind != "personal" or survey.scenario != case.case_type:
        raise HTTPException(status_code=409, detail="Attach cases only to an open personal survey of the same direction")
    invitation = database.scalar(select(SurveyInvitation).where(SurveyInvitation.case_id == case_id, SurveyInvitation.survey_id == survey_id))
    if invitation is None:
        invitation = SurveyInvitation(case_id=case_id, survey_id=survey_id)
        database.add(invitation)
        database.commit()
        database.refresh(invitation)
    return serialize_invitation(invitation, database)
