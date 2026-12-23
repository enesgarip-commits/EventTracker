"""GroupRouter: /groups endpoints (SDD CD-2). Holds no business rules itself;
it translates HTTP <-> GroupService calls and service errors -> status codes."""

from fastapi import APIRouter, Depends, HTTPException, Response, status

from app.dependencies import current_user, get_group_service
from app.models import User
from app.schemas import (
    GroupIn,
    GroupOut,
    JoinIn,
    MemberOut,
    MembershipIn,
    RoleIn,
    RowId,
)
from app.services.group_service import (
    GroupNotFound,
    GroupService,
    JoinCodeNotFound,
    JoinLocked,
    LastOrganizer,
    MemberNotFound,
    NotOrganizer,
)

router = APIRouter(prefix="/groups", tags=["groups"])

MANAGE_ERRORS = {
    GroupNotFound: status.HTTP_404_NOT_FOUND,
    MemberNotFound: status.HTTP_404_NOT_FOUND,
    NotOrganizer: status.HTTP_403_FORBIDDEN,
    LastOrganizer: status.HTTP_409_CONFLICT,
}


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
    group_id: RowId,
    user: User = Depends(current_user),
    groups: GroupService = Depends(get_group_service),
) -> GroupOut:
    try:
        return GroupOut.from_membership(groups.get_for(user, group_id))
    except GroupNotFound as exc:
        # Non-members get the same answer as for a missing group.
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post("/{group_id}/passcode", response_model=GroupOut)
def regenerate_passcode(
    group_id: RowId,
    user: User = Depends(current_user),
    groups: GroupService = Depends(get_group_service),
) -> GroupOut:
    try:
        return GroupOut.from_membership(groups.regenerate_passcode(user, group_id))
    except tuple(MANAGE_ERRORS) as exc:
        raise HTTPException(MANAGE_ERRORS[type(exc)], str(exc)) from exc


@router.get("/{group_id}/members", response_model=list[MemberOut])
def list_members(
    group_id: RowId,
    user: User = Depends(current_user),
    groups: GroupService = Depends(get_group_service),
) -> list[MemberOut]:
    try:
        return [MemberOut.from_membership(m) for m in groups.list_members(user, group_id)]
    except tuple(MANAGE_ERRORS) as exc:
        raise HTTPException(MANAGE_ERRORS[type(exc)], str(exc)) from exc


@router.patch("/{group_id}/members/{user_id}", response_model=MemberOut)
def set_member_role(
    group_id: RowId,
    user_id: RowId,
    body: RoleIn,
    user: User = Depends(current_user),
    groups: GroupService = Depends(get_group_service),
) -> MemberOut:
    try:
        membership = groups.set_role(user, group_id, user_id, body.role)
    except tuple(MANAGE_ERRORS) as exc:
        raise HTTPException(MANAGE_ERRORS[type(exc)], str(exc)) from exc
    return MemberOut.from_membership(membership)


@router.patch("/{group_id}/membership", response_model=GroupOut)
def update_my_membership(
    group_id: RowId,
    body: MembershipIn,
    user: User = Depends(current_user),
    groups: GroupService = Depends(get_group_service),
) -> GroupOut:
    try:
        membership = groups.update_membership(
            user, group_id, muted=body.muted, calendar_sync=body.calendar_sync
        )
        return GroupOut.from_membership(membership)
    except GroupNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.delete("/{group_id}/membership", status_code=status.HTTP_204_NO_CONTENT)
def leave_group(
    group_id: RowId,
    user: User = Depends(current_user),
    groups: GroupService = Depends(get_group_service),
) -> Response:
    try:
        groups.leave(user, group_id)
    except tuple(MANAGE_ERRORS) as exc:
        raise HTTPException(MANAGE_ERRORS[type(exc)], str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
