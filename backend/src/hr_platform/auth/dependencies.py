from dataclasses import dataclass
from datetime import UTC, datetime
import hmac

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from hr_platform.auth.models import HRSession, HRUser
from hr_platform.auth.security import get_session_cookie_name, csrf_token_for_session, require_same_origin, token_digest
from hr_platform.database import get_database_session


@dataclass(frozen=True)
class AuthenticatedContext:
    user: HRUser
    session: HRSession


def get_authenticated_context(
    request: Request,
    database: Session = Depends(get_database_session),
) -> AuthenticatedContext:
    raw_token = request.cookies.get(get_session_cookie_name())
    if not raw_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")

    auth_session = database.scalar(select(HRSession).where(HRSession.token_hash == token_digest(raw_token)))
    if auth_session is None or auth_session.revoked_at is not None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")

    expires_at = auth_session.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at <= datetime.now(UTC):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")

    user = database.get(HRUser, auth_session.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")

    return AuthenticatedContext(user=user, session=auth_session)


def require_csrf(
    request: Request,
    context: AuthenticatedContext = Depends(get_authenticated_context),
) -> AuthenticatedContext:
    require_same_origin(request)
    supplied_token = request.headers.get("x-csrf-token", "")
    session_token = request.cookies.get(get_session_cookie_name(), "")
    expected_token = csrf_token_for_session(session_token)
    if not supplied_token or not hmac.compare_digest(supplied_token, expected_token):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid CSRF token")
    return context


def require_admin(context: AuthenticatedContext = Depends(get_authenticated_context)) -> AuthenticatedContext:
    if not context.user.is_admin:
        raise HTTPException(status_code=403, detail="Administrator access required")
    return context


def require_admin_csrf(context: AuthenticatedContext = Depends(require_csrf)) -> AuthenticatedContext:
    if not context.user.is_admin:
        raise HTTPException(status_code=403, detail="Administrator access required")
    return context
