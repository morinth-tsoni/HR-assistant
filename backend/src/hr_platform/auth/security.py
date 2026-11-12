import hashlib
import hmac
import os
import secrets
from urllib.parse import urlsplit

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import HTTPException, Request, status
from hr_platform.settings import is_demo_mode


SESSION_COOKIE_NAME = "hr_session"
SESSION_TTL_SECONDS = 12 * 60 * 60
DEFAULT_WEB_ORIGIN = "http://localhost:5173"
DEVELOPMENT_SESSION_SECRET = "development-only-session-secret-change-for-production"
PASSWORD_HASHER = PasswordHasher()
DUMMY_PASSWORD_HASH = PASSWORD_HASHER.hash("invalid-account-placeholder")


def get_session_cookie_name() -> str:
    return "hr_demo_session" if is_demo_mode() else SESSION_COOKIE_NAME


def hash_password(password: str) -> str:
    return PASSWORD_HASHER.hash(password)


def verify_password(encoded_hash: str, password: str) -> bool:
    try:
        return PASSWORD_HASHER.verify(encoded_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(32)


def is_production() -> bool:
    return os.getenv("APP_ENV", "development").lower() == "production"


def get_web_origin() -> str:
    origin = os.getenv("WEB_ORIGIN", DEFAULT_WEB_ORIGIN).rstrip("/")
    parsed = urlsplit(origin)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.netloc
        or parsed.username
        or parsed.password
        or parsed.path
        or parsed.query
        or parsed.fragment
    ):
        raise RuntimeError("WEB_ORIGIN must be an HTTP(S) origin without a path")
    if is_production() and parsed.scheme != "https":
        raise RuntimeError("WEB_ORIGIN must use HTTPS in production")
    return origin


def get_session_secret() -> bytes:
    secret = os.getenv("SESSION_SECRET", DEVELOPMENT_SESSION_SECRET)
    if len(secret) < 32 or (is_production() and secret == DEVELOPMENT_SESSION_SECRET):
        raise RuntimeError("SESSION_SECRET must be a unique secret of at least 32 characters in production")
    return secret.encode("utf-8")


def validate_security_settings() -> None:
    if os.getenv("APP_ENV", "development").lower() not in {"development", "test", "production"}:
        raise RuntimeError("APP_ENV must be development, test, or production")
    get_web_origin()
    get_session_secret()


def csrf_token_for_session(session_token: str) -> str:
    return hmac.new(get_session_secret(), session_token.encode("utf-8"), hashlib.sha256).hexdigest()


def require_same_origin(request: Request) -> None:
    expected_origin = get_web_origin()
    supplied_origin = request.headers.get("origin", "").rstrip("/")
    if not supplied_origin or not hmac.compare_digest(supplied_origin, expected_origin):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid request origin")
