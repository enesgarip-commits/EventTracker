"""GroupRouter: /groups endpoints (SDD CD-2). Holds no business rules itself;
it translates HTTP <-> GroupService calls and service errors -> status codes."""

from fastapi import APIRouter, Depends, HTTPException, status

from app.dependencies import current_user, get_group_service
from app.models import User
from app.schemas import GroupIn, GroupOut
from app.services.group_service import GroupNotFound, GroupService

router = APIRouter(prefix="/groups", tags=["groups"])


@router.post("", response_model=GroupOut, status_code=status.HTTP_201_CREATED)
def create_group(
    body: GroupIn,
    user: User = Depends(current_user),
    groups: GroupService = Depends(get_group_service),
) -> GroupOut:
    return GroupOut.from_membership(groups.create(user, body.name))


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
