"""Shared FastAPI dependencies (SDD CD-2 "Dependencies" module).

Routers ask for these with `Depends(...)`; FastAPI builds them per request.
Tests can replace any of them through `app.dependency_overrides`.
"""

from datetime import timedelta

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.database import get_db
from app.models import User
from app.security import InvalidToken, PasswordHasher, RateLimiter, TokenService
from app.services.auth_service import AuthService
from app.services.event_service import EventService
from app.services.group_service import GroupService
from app.services.ics_builder import IcsBuilder

bearer_scheme = HTTPBearer(auto_error=False)


def get_token_service(settings: Settings = Depends(get_settings)) -> TokenService:
    return TokenService(settings.jwt_secret, timedelta(days=settings.jwt_ttl_days))


def get_rate_limiter(
    db: Session = Depends(get_db), settings: Settings = Depends(get_settings)
) -> RateLimiter:
    return RateLimiter(
        db,
        max_attempts=settings.rate_limit_max_attempts,
        window=timedelta(minutes=settings.rate_limit_window_minutes),
    )


def get_auth_service(
    db: Session = Depends(get_db),
    tokens: TokenService = Depends(get_token_service),
    limiter: RateLimiter = Depends(get_rate_limiter),
) -> AuthService:
    return AuthService(db, PasswordHasher(), tokens, limiter)


def get_group_service(
    db: Session = Depends(get_db),
    limiter: RateLimiter = Depends(get_rate_limiter),
) -> GroupService:
    return GroupService(db, limiter)


def get_event_service(db: Session = Depends(get_db)) -> EventService:
    return EventService(db)


def get_ics_builder(settings: Settings = Depends(get_settings)) -> IcsBuilder:
    return IcsBuilder(settings.mail_from)


def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    tokens: TokenService = Depends(get_token_service),
    db: Session = Depends(get_db),
) -> User:
    """NFR-3: every protected endpoint requires a valid JWT."""
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthorized
    try:
        claims = tokens.decode(credentials.credentials)
    except InvalidToken:
        raise unauthorized from None
    user = db.get(User, claims.user_id)
    if user is None:  # account was deleted after the token was issued
        raise unauthorized
    if user.created_at != claims.account_created_at:  # id reused by a newer account
        raise unauthorized
    return user
