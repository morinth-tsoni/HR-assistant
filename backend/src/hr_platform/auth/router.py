from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from hr_platform.auth.dependencies import AuthenticatedContext, get_authenticated_context, require_csrf
from hr_platform.auth.models import HRSession, HRUser
from hr_platform.auth.schemas import AuthResponse, HRUserRead, LoginRequest
from hr_platform.auth.security import (
    DUMMY_PASSWORD_HASH,
    PASSWORD_HASHER,
    get_session_cookie_name,
    SESSION_TTL_SECONDS,
    csrf_token_for_session,
    hash_password,
    is_production,
    new_token,
    require_same_origin,
    token_digest,
    verify_password,
)
from hr_platform.database import get_database_session


router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login", response_model=AuthResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    database: Session = Depends(get_database_session),
) -> AuthResponse:
    require_same_origin(request)
    user = database.scalar(select(HRUser).where(HRUser.email == payload.email))
    password = payload.password.get_secret_value()
    password_valid = verify_password(user.password_hash if user is not None else DUMMY_PASSWORD_HASH, password)
    if user is None or not user.is_active or not password_valid:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")

    if PASSWORD_HASHER.check_needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)

    session_token = new_token()
    csrf_token = csrf_token_for_session(session_token)
    database.add(
        HRSession(
            user_id=user.id,
            token_hash=token_digest(session_token),
            expires_at=datetime.now(UTC) + timedelta(seconds=SESSION_TTL_SECONDS),
        )
    )
    database.commit()
    response.set_cookie(
        key=get_session_cookie_name(),
        value=session_token,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        secure=is_production(),
        samesite="strict",
        path="/",
    )
    return AuthResponse(user=HRUserRead.model_validate(user), csrf_token=csrf_token)


@router.get("/me", response_model=AuthResponse)
def current_user(
    request: Request,
    context: AuthenticatedContext = Depends(get_authenticated_context),
) -> AuthResponse:
    session_token = request.cookies[get_session_cookie_name()]
    return AuthResponse(user=HRUserRead.model_validate(context.user), csrf_token=csrf_token_for_session(session_token))


@router.post("/logout")
def logout(
    response: Response,
    context: AuthenticatedContext = Depends(require_csrf),
    database: Session = Depends(get_database_session),
) -> dict[str, str]:
    context.session.revoked_at = datetime.now(UTC)
    database.add(context.session)
    database.commit()
    response.delete_cookie(
        key=get_session_cookie_name(),
        path="/",
        secure=is_production(),
        httponly=True,
        samesite="strict",
    )
    return {"status": "ok"}
