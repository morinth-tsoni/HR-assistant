from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from hr_platform.auth.dependencies import AuthenticatedContext, get_authenticated_context, require_csrf
from hr_platform.auth.security import new_token, token_digest
from hr_platform.cases.models import SurveyInvitation
from hr_platform.cases.router import get_case, serialize_invitation
from hr_platform.database import get_database_session
from hr_platform.surveys.collection import require_synthetic_collection
from hr_platform.surveys.models import SurveyResponse
from hr_platform.surveys.router import get_company_survey

router = APIRouter(prefix="/api/surveys", tags=["invitations and named responses"])


class LinkRevision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int = Field(ge=0, strict=True)


class IssueLink(LinkRevision):
    expires_in_days: int = Field(default=7, ge=1, le=30, strict=True)


def locked_invitation(survey_id: str, invitation_id: str, revision: int, database: Session):
    survey = get_company_survey(survey_id, database, lock=True)
    if survey.collection_kind != "personal" or survey.status != "published":
        raise HTTPException(status_code=409, detail="Personal links require an open personal collection")
    invitation = database.scalar(select(SurveyInvitation).where(SurveyInvitation.id == invitation_id, SurveyInvitation.survey_id == survey_id).with_for_update())
    if invitation is None:
        raise HTTPException(status_code=404, detail="Invitation not found")
    if invitation.link_revision != revision:
        raise HTTPException(status_code=409, detail="Invitation has changed; reload before issuing or revoking")
    if invitation.completed_at is not None:
        raise HTTPException(status_code=409, detail="A completed invitation cannot be issued again")
    return survey, invitation


def issue_link(survey_id: str, invitation_id: str, payload: IssueLink, context: AuthenticatedContext, database: Session) -> dict:
    require_synthetic_collection()
    _, invitation = locked_invitation(survey_id, invitation_id, payload.expected_revision, database)
    case = get_case(invitation.case_id, database, lock=True)
    raw = new_token()
    invitation.token_hash = token_digest(raw)
    invitation.link_revision += 1
    invitation.person_name_snapshot = case.person_name
    invitation.issued_by_id = context.user.id
    invitation.revoked_at = None
    invitation.expires_at = datetime.now(UTC) + timedelta(days=payload.expires_in_days)
    # Bind the once-returned raw URL to the generation protected by these locks.
    # A later rotation must not pair its revision with this operation's old token.
    result = serialize_invitation(invitation, database)
    database.commit()
    return {"invitation": result, "path": f"/i/{raw}"}


@router.post("/{survey_id}/invitations/{invitation_id}/issue")
def issue_invitation(survey_id: str, invitation_id: str, payload: IssueLink, context: AuthenticatedContext = Depends(require_csrf), database: Session = Depends(get_database_session)) -> dict:
    return issue_link(survey_id, invitation_id, payload, context, database)


@router.post("/{survey_id}/invitations/{invitation_id}/revoke")
def revoke_invitation(survey_id: str, invitation_id: str, payload: LinkRevision, _: AuthenticatedContext = Depends(require_csrf), database: Session = Depends(get_database_session)) -> dict:
    _, invitation = locked_invitation(survey_id, invitation_id, payload.expected_revision, database)
    if not invitation.token_hash:
        raise HTTPException(status_code=409, detail="Issue a link before revoking it")
    invitation.revoked_at = datetime.now(UTC)
    invitation.link_revision += 1
    result = serialize_invitation(invitation, database)
    database.commit()
    return result.model_dump(mode="json")


@router.get("/{survey_id}/collection")
def collection_state(survey_id: str, _: AuthenticatedContext = Depends(get_authenticated_context), database: Session = Depends(get_database_session)) -> dict:
    survey = get_company_survey(survey_id, database)
    invitations = list(database.scalars(select(SurveyInvitation).where(SurveyInvitation.survey_id == survey_id).order_by(SurveyInvitation.created_at, SurveyInvitation.id)))
    items = []
    for invitation in invitations:
        item = serialize_invitation(invitation, database).model_dump(mode="json")
        item["person_name"] = get_case(invitation.case_id, database).person_name
        items.append(item)
    return {"survey_id": survey_id, "collection_kind": survey.collection_kind, "response_count": database.scalar(select(func.count()).select_from(SurveyResponse).where(SurveyResponse.survey_id == survey_id)), "invitations": items}


def named_response(survey_id: str, response_id: str, database: Session) -> dict:
    survey = get_company_survey(survey_id, database)
    if survey.collection_kind != "personal":
        raise HTTPException(status_code=403, detail="Individual responses are available only for named collection")
    row = database.execute(select(SurveyResponse, SurveyInvitation).join(SurveyInvitation, SurveyResponse.invitation_id == SurveyInvitation.id).where(SurveyResponse.id == response_id, SurveyResponse.survey_id == survey_id)).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Response not found")
    response, invitation = row
    return {"id": response.id, "survey_id": survey_id, "survey_title": survey.title, "case_id": invitation.case_id, "person_name": invitation.person_name_snapshot, "submitted_at": response.submitted_at, "language": response.language, "questions": survey.published_questions, "answers": response.answers}


@router.get("/{survey_id}/responses/{response_id}")
def read_named_response(survey_id: str, response_id: str, _: AuthenticatedContext = Depends(get_authenticated_context), database: Session = Depends(get_database_session)) -> dict:
    return named_response(survey_id, response_id, database)


@router.get("/{survey_id}/responses")
def list_named_responses(survey_id: str, _: AuthenticatedContext = Depends(get_authenticated_context), database: Session = Depends(get_database_session)) -> list[dict]:
    survey = get_company_survey(survey_id, database)
    if survey.collection_kind != "personal":
        raise HTTPException(status_code=403, detail="Individual responses are available only for named collection")
    ids = database.scalars(select(SurveyResponse.id).where(SurveyResponse.survey_id == survey_id).order_by(SurveyResponse.submitted_at, SurveyResponse.id))
    return [named_response(survey_id, response_id, database) for response_id in ids]
