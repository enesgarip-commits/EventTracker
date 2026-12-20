"""GroupService: create groups and read the caller's groups (SDD CD-2; FR-5, FR-6)."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Group, Membership, Role, User, new_passcode


class GroupNotFound(Exception):
    pass


class GroupService:
    def __init__(self, db: Session):
        self._db = db

    def create(self, user: User, name: str) -> Membership:
        """FR-5: the creator becomes the group's organizer."""
        group = Group(name=name, passcode=self._unused_passcode())
        membership = Membership(user=user, group=group, role=Role.ORGANIZER)
        self._db.add(membership)
        self._db.commit()
        return membership

    def list_for(self, user: User) -> list[Membership]:
        return list(
            self._db.scalars(
                select(Membership)
                .where(Membership.user_id == user.id)
                .order_by(Membership.group_id)
            )
        )

    def get_for(self, user: User, group_id: int) -> Membership:
        membership = self._db.scalar(
            select(Membership).where(
                Membership.user_id == user.id, Membership.group_id == group_id
            )
        )
        if membership is None:
            raise GroupNotFound("Group not found")
        return membership

    def _unused_passcode(self) -> str:
        """FR-6: every group has its own passcode."""
        while True:
            passcode = new_passcode()
            taken = self._db.scalar(select(Group.id).where(Group.passcode == passcode))
            if taken is None:
                return passcode
