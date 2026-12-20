"""GroupRouter: /groups endpoints (SDD CD-2). Holds no business rules itself;
it translates HTTP <-> GroupService calls and service errors -> status codes."""

from fastapi import APIRouter, Depends, HTTPException, status

from app.dependencies import current_user, get_group_service
from app.models import User
from app.schemas import GroupIn, GroupOut, JoinIn
from app.services.group_service import (
    GroupNotFound,
    GroupService,
    JoinCodeNotFound,
    JoinLocked,
)

router = APIRouter(prefix="/groups", tags=["groups"])


@router.post("", response_model=GroupOut, status_code=status.HTTP_201_CREATED)
def create_group(
    body: GroupIn,
    user: User = Depends(current_user),
    groups: GroupService = Depends(get_group_service),
) -> GroupOut:
    return GroupOut.from_membership(groups.create(user, body.name))


@router.post("/join", response_model=GroupOut)
def join_group(
    body: JoinIn,
    user: User = Depends(current_user),
    groups: GroupService = Depends(get_group_service),
) -> GroupOut:
    try:
        membership = groups.join(
            user, passcode=body.passcode, invite_token=body.invite_token
        )
    except JoinCodeNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except JoinLocked as exc:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, str(exc)) from exc
    return GroupOut.from_membership(membership)


@router.get("", response_model=list[GroupOut])
def list_groups(
    user: User = Depends(current_user),
    groups: GroupService = Depends(get_group_service),
) -> list[GroupOut]:
    return [GroupOut.from_membership(m) for m in groups.list_for(user)]


@router.get("/{group_id}", response_model=GroupOut)
def get_group(
    group_id: int,
    user: User = Depends(current_user),
    groups: GroupService = Depends(get_group_service),
) -> GroupOut:
    try:
        return GroupOut.from_membership(groups.get_for(user, group_id))
    except GroupNotFound as exc:
        # Non-members get the same answer as for a missing group.
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
