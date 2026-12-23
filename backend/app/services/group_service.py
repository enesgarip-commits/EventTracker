"""GroupService: create, join, read, manage and leave groups (SDD CD-2; FR-5 to FR-10)."""

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Group, Membership, Role, User, new_invite_token, new_passcode
from app.security import RateLimiter


class GroupNotFound(Exception):
    pass


class JoinCodeNotFound(Exception):
    pass


class JoinLocked(Exception):
    pass


class NotOrganizer(Exception):
    pass


class LastOrganizer(Exception):
    pass


class MemberNotFound(Exception):
    pass


class AccountDeletionBlocked(Exception):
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

        A successful join does not clear earlier failures: otherwise a passcode
        the user knows would allow endless guesses at others. Joining a group
        the user is already in returns the existing membership.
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

        membership = self._find_membership(user.id, group.id)
        if membership is None:
            membership = self._add_member(user, group)
            if membership is None:
                raise JoinCodeNotFound(missing)
        return membership

    def _add_member(self, user: User, group: Group) -> Membership | None:
        """None if the group was deleted in the meantime."""
        user_id, group_id = user.id, group.id
        membership = Membership(user=user, group=group, role=Role.MEMBER)
        self._db.add(membership)
        try:
            self._db.commit()
        except IntegrityError:  # another request joined, or deleted the group, first
            self._db.rollback()
            return self._find_membership(user_id, group_id)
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
        membership = self._find_membership(user.id, group_id)
        if membership is None:
            raise GroupNotFound("Group not found")
        return membership

    def regenerate_passcode(self, user: User, group_id: int) -> Membership:
        """FR-8: overwriting both codes makes the old ones stop working at once."""
        membership = self._require_organizer(user, group_id)
        membership.group.passcode = self._unused_passcode()
        membership.group.invite_token = new_invite_token()
        self._db.commit()
        return membership

    def list_members(self, user: User, group_id: int) -> list[Membership]:
        self._require_organizer(user, group_id)
        return list(
            self._db.scalars(
                select(Membership)
                .where(Membership.group_id == group_id)
                .order_by(Membership.joined_at, Membership.id)
            )
        )

    def set_role(
        self, user: User, group_id: int, target_user_id: int, role: Role
    ) -> Membership:
        self._require_organizer(user, group_id)
        target = self._find_membership(target_user_id, group_id)
        if target is None:
            raise MemberNotFound("Member not found")
        if role == Role.MEMBER:
            self._lock(group_id)
            self.ensure_other_organizer(target)
        target.role = role
        self._db.commit()
        return target

    def set_muted(self, user: User, group_id: int, muted: bool) -> Membership:
        """FR-10: a muted member still sees the group's events but gets no alerts."""
        return self.update_membership(user, group_id, muted=muted)

    def update_membership(
        self,
        user: User,
        group_id: int,
        *,
        muted: bool | None = None,
        calendar_sync: bool | None = None,
    ) -> Membership:
        """Update per-group member preferences (mute and/or calendar sync)."""
        membership = self.get_for(user, group_id)
        if muted is not None:
            if muted:
                membership.mute()
            else:
                membership.unmute()
        if calendar_sync is not None:
            if calendar_sync:
                membership.enable_calendar_sync()
            else:
                membership.disable_calendar_sync()
        self._db.commit()
        return membership

    def leave(self, user: User, group_id: int) -> None:
        """FR-10: leaving removes the group's events from My Events and stops alerts.

        The last organizer must hand over the role first (FR-9). A user who is
        the group's only member takes the group with them.
        """
        membership = self.get_for(user, group_id)
        self._lock(group_id)
        if self._is_only_member(membership):
            self._db.delete(membership.group)
        else:
            self.ensure_other_organizer(membership)
            self._db.delete(membership)
        self._db.commit()

    def ensure_other_organizer(self, membership: Membership) -> None:
        """FR-9: a group always keeps at least one organizer."""
        if membership.role != Role.ORGANIZER:
            return
        other = self._db.scalar(
            select(Membership.id).where(
                Membership.group_id == membership.group_id,
                Membership.role == Role.ORGANIZER,
                Membership.id != membership.id,
            )
        )
        if other is None:
            raise LastOrganizer("A group must keep at least one organizer")

    def release_account(self, user: User) -> None:
        """FR-4, FR-9: prepare the user's groups for the account's deletion.

        Refuses while the user is the only organizer of a group with other
        members, and then changes nothing. Otherwise deletes every group the
        user is the only member of. Does not commit: the caller deletes the
        account in the same transaction.
        """
        solo_groups, blocked = [], []
        for membership in self.list_for(user):
            self._lock(membership.group_id)
            if self._is_only_member(membership):
                solo_groups.append(membership.group)
                continue
            try:
                self.ensure_other_organizer(membership)
            except LastOrganizer:
                blocked.append(membership.group.name)
        if blocked:
            raise AccountDeletionBlocked(
                f"You are the only organizer of: {', '.join(blocked)}. "
                "Make another member an organizer first."
            )
        for group in solo_groups:
            self._db.delete(group)

    def _lock(self, group_id: int) -> None:
        """Hold the database's write lock until this transaction ends, so two
        organizers who leave at the same moment cannot both see the other one.
        SQLite takes the lock at the first write, even one that changes nothing."""
        self._db.execute(update(Group).where(Group.id == group_id).values(id=group_id))

    def _is_only_member(self, membership: Membership) -> bool:
        other = self._db.scalar(
            select(Membership.id).where(
                Membership.group_id == membership.group_id,
                Membership.id != membership.id,
            )
        )
        return other is None

    def _require_organizer(self, user: User, group_id: int) -> Membership:
        membership = self.get_for(user, group_id)
        if membership.role != Role.ORGANIZER:
            raise NotOrganizer("Only organizers can do this")
        return membership

    def _find_membership(self, user_id: int, group_id: int) -> Membership | None:
        return self._db.scalar(
            select(Membership).where(
                Membership.user_id == user_id, Membership.group_id == group_id
            )
        )

    def _unused_passcode(self) -> str:
        """FR-6: every group has its own passcode."""
        while True:
            passcode = new_passcode()
            taken = self._db.scalar(select(Group.id).where(Group.passcode == passcode))
            if taken is None:
                return passcode
