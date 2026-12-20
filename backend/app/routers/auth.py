"""AuthRouter: /auth endpoints (SDD CD-2). Holds no business rules itself;
it translates HTTP <-> AuthService calls and service errors -> status codes."""

from fastapi import APIRouter, Depends, HTTPException, Response, status

from app.dependencies import current_user, get_auth_service, get_group_service
from app.models import User
from app.schemas import LoginIn, ProfileIn, SignupIn, TokenOut, UserOut
from app.services.auth_service import (
    AuthError,
    AuthService,
    EmailAlreadyExists,
    InvalidCredentials,
    LoginLocked,
    WeakPassword,
)
from app.services.group_service import AccountDeletionBlocked, GroupService

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/signup", response_model=TokenOut, status_code=status.HTTP_201_CREATED)
def signup(body: SignupIn, auth: AuthService = Depends(get_auth_service)) -> TokenOut:
    try:
        auth.register(body.name, body.email, body.password)
    except EmailAlreadyExists as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except WeakPassword as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    # Log the new user straight in.
    return TokenOut(access_token=auth.authenticate(body.email, body.password))


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, auth: AuthService = Depends(get_auth_service)) -> TokenOut:
    try:
        token = auth.authenticate(body.email, body.password)
    except LoginLocked as exc:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, str(exc)) from exc
    except InvalidCredentials as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc
    return TokenOut(access_token=token)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)) -> User:
    return user


@router.patch("/me", response_model=UserOut)
def update_profile(
    body: ProfileIn,
    user: User = Depends(current_user),
    auth: AuthService = Depends(get_auth_service),
) -> User:
    try:
        return auth.update_profile(user, body.name, body.phone, body.sms_opt_in)
    except AuthError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(
    user: User = Depends(current_user),
    auth: AuthService = Depends(get_auth_service),
    groups: GroupService = Depends(get_group_service),
) -> Response:
    try:
        groups.release_account(user)
    except AccountDeletionBlocked as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    auth.delete_account(user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
