"""GroupService: create, join and read the caller's groups (SDD CD-2; FR-5 to FR-7)."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Group, Membership, Role, User, new_passcode
from app.security import RateLimiter


class GroupNotFound(Exception):
    pass


class JoinCodeNotFound(Exception):
    pass


class JoinLocked(Exception):
    pass


class GroupService:
    def __init__(self, db: Session, limiter: RateLimiter):
        self._db = db
        self._limiter = limiter

    def create(self, user: User, name: str) -> Membership:
        """FR-5: the creator becomes the group's organizer."""
        group = Group(name=name, passcode=self._unused_passcode())
        membership = Membership(user=user, group=group, role=Role.ORGANIZER)
        self._db.add(membership)
        self._db.commit()
        return membership

    def join(
        self, user: User, *, passcode: str | None = None, invite_token: str | None = None
    ) -> Membership:
        """FR-7: 5 wrong codes in 15 minutes lock joining for this user.

        Joining a group the user is already in returns the existing membership.
        """
        key = f"join:{user.id}"
        if self._limiter.is_blocked(key):
            raise JoinLocked("Too many wrong passcodes. Try again in 15 minutes.")

        if passcode is not None:
            group = self._db.scalar(select(Group).where(Group.passcode == passcode))
            missing = "Passcode not found"
        else:
            group = self._db.scalar(select(Group).where(Group.invite_token == invite_token))
            missing = "Invite link not found"
        if group is None:
            self._limiter.register_failure(key)
            raise JoinCodeNotFound(missing)

        membership = self._find_membership(user, group.id)
        if membership is None:
            membership = Membership(user=user, group=group, role=Role.MEMBER)
            self._db.add(membership)
            self._db.commit()
        self._limiter.reset(key)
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
        membership = self._find_membership(user, group_id)
        if membership is None:
            raise GroupNotFound("Group not found")
        return membership

    def _find_membership(self, user: User, group_id: int) -> Membership | None:
        return self._db.scalar(
            select(Membership).where(
                Membership.user_id == user.id, Membership.group_id == group_id
            )
        )

    def _unused_passcode(self) -> str:
        """FR-6: every group has its own passcode."""
        while True:
            passcode = new_passcode()
            taken = self._db.scalar(select(Group.id).where(Group.passcode == passcode))
            if taken is None:
                return passcode
