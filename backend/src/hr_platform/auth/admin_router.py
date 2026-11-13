from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StrictBool, field_validator
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from hr_platform.auth.dependencies import AuthenticatedContext, require_admin, require_admin_csrf
from hr_platform.auth.models import HRSession, HRUser
from hr_platform.auth.schemas import HRUserRead
from hr_platform.auth.security import hash_password
from hr_platform.database import InstanceSettings, get_database_session


router = APIRouter(prefix="/api/admin/hr-users", tags=["administration"])


class ManagedHRRead(HRUserRead):
    is_active: bool
    created_at: datetime


class HRCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=320)
    password: SecretStr = Field(min_length=12, max_length=1024)
    is_admin: StrictBool = False

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        value = value.strip().lower()
        if "@" not in value or len(value) < 3:
            raise ValueError("Provide a valid email address")
        return value


class HRUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_active: StrictBool | None = None
    is_admin: StrictBool | None = None


def lock_administration(database: Session, context: AuthenticatedContext) -> None:
    # One lock per company serializes last-admin checks, including concurrent demotions.
    database.scalar(select(InstanceSettings).where(InstanceSettings.id == 1).with_for_update())
    database.refresh(context.user)
    database.refresh(context.session)
    if not context.user.is_active or context.session.revoked_at is not None:
        raise HTTPException(status_code=401, detail="Authentication required")
    if not context.user.is_admin:
        raise HTTPException(status_code=403, detail="Administrator access required")


@router.get("", response_model=list[ManagedHRRead])
def list_hr_users(
    _: AuthenticatedContext = Depends(require_admin),
    database: Session = Depends(get_database_session),
) -> list[HRUser]:
    return list(database.scalars(select(HRUser).order_by(HRUser.email)))


@router.post("", response_model=ManagedHRRead, status_code=201)
def create_hr_user(
    payload: HRCreate,
    context: AuthenticatedContext = Depends(require_admin_csrf),
    database: Session = Depends(get_database_session),
) -> HRUser:
    lock_administration(database, context)
    user = HRUser(email=payload.email, password_hash=hash_password(payload.password.get_secret_value()), is_admin=payload.is_admin)
    database.add(user)
    try:
        database.commit()
    except IntegrityError:
        database.rollback()
        raise HTTPException(status_code=409, detail="An HR account with this email already exists") from None
    database.refresh(user)
    return user


@router.patch("/{user_id}", response_model=ManagedHRRead)
def update_hr_user(
    user_id: str,
    payload: HRUpdate,
    context: AuthenticatedContext = Depends(require_admin_csrf),
    database: Session = Depends(get_database_session),
) -> HRUser:
    changes = payload.model_dump(exclude_unset=True)
    if not changes or any(value is None for value in changes.values()):
        raise HTTPException(status_code=422, detail="Provide non-null account settings")
    lock_administration(database, context)
    user = database.get(HRUser, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="HR account not found")
    stays_admin = changes.get("is_admin", user.is_admin) and changes.get("is_active", user.is_active)
    if user.is_active and user.is_admin and not stays_admin:
        count = database.scalar(select(func.count()).select_from(HRUser).where(HRUser.is_active.is_(True), HRUser.is_admin.is_(True)))
        if count <= 1:
            raise HTTPException(status_code=409, detail="The last active administrator must be retained")
    for field, value in changes.items():
        setattr(user, field, value)
    if not user.is_active:
        database.execute(update(HRSession).where(HRSession.user_id == user.id, HRSession.revoked_at.is_(None)).values(revoked_at=datetime.now(UTC)))
    database.commit()
    database.refresh(user)
    return user
