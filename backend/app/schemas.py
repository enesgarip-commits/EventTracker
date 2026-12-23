"""Pydantic schemas: the shape of JSON going in and out of the API.

FastAPI validates every request against these classes and answers
422 Unprocessable Entity when a field is missing or has the wrong type.
"""

from datetime import UTC, date, datetime
from typing import Annotated

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    model_validator,
)

from app.models import ChangeScope, Event, EventChange, EventStatus, Membership, Role

# Ids above this do not fit in an SQLite integer.
RowId = Annotated[int, Field(le=2**63 - 1)]
PersonName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]


class SignupIn(BaseModel):
    name: PersonName
    email: EmailStr
    password: str


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class ProfileIn(BaseModel):
    name: PersonName | None = None
    phone: str | None = Field(default=None, max_length=30)
    sms_opt_in: bool | None = None


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: EmailStr
    phone: str | None = None
    sms_opt_in: bool
    created_at: datetime
    # UserOut is only returned by /auth/me to the account owner; other users
    # only ever see MemberOut, which omits email and phone (NFR-4).


class GroupIn(BaseModel):
    name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
    ]


# --------------------------------------------------------------------------
# Events
# --------------------------------------------------------------------------


def _to_naive_utc(value: datetime) -> datetime:
    """Times with a zone are converted to UTC; times without one are UTC."""
    _check_year(value)
    if value.tzinfo is not None:
        value = value.astimezone(UTC).replace(tzinfo=None)
    return value


def _check_year(value: date) -> date:
    """Keeps typing mistakes out, and dates too large to calculate with."""
    if not 2000 <= value.year <= 2100:
        raise ValueError("The year must be between 2000 and 2100")
    return value


def _as_utc(value: datetime) -> datetime:
    """Send stored (naive UTC) times with a zone, so browsers read them right."""
    return value.replace(tzinfo=UTC)


UtcDatetime = Annotated[datetime, AfterValidator(_to_naive_utc)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Location = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]
Description = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]


class EventIn(BaseModel):
    """FR-11, FR-12: a new event; it always starts On Time.

    FR-17: with `repeat_weekly_until` (a local date) the event repeats every
    week up to and including that date, at most 16 times.
    """

    title: Title
    location: Location
    start_at: UtcDatetime
    end_at: UtcDatetime
    description: Description | None = None
    repeat_weekly_until: Annotated[date, AfterValidator(_check_year)] | None = None

    @model_validator(mode="after")
    def end_after_start(self) -> "EventIn":
        if self.end_at <= self.start_at:
            raise ValueError("The end time must be after the start time")
        return self


class EventPatchIn(BaseModel):
    """FR-13, FR-14: only the fields that are sent change.

    `status` overrides the suggested one (Delayed for a new time, Moved for
    a new place). `reason` is shown to members with the change. For an event
    in a weekly series, `scope` THIS_AND_FUTURE also changes the later
    occurrences (FR-17).
    """

    title: Title | None = None
    location: Location | None = None
    start_at: UtcDatetime | None = None
    end_at: UtcDatetime | None = None
    description: Description | None = None
    status: EventStatus | None = None
    reason: Reason | None = None
    scope: ChangeScope = ChangeScope.THIS_EVENT

    @model_validator(mode="after")
    def required_fields_not_cleared(self) -> "EventPatchIn":
        for name in ("title", "location", "start_at", "end_at"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} cannot be empty")
        return self

    def changes(self) -> dict:
        fields = {"title", "location", "start_at", "end_at", "description"}
        return {name: getattr(self, name) for name in self.model_fields_set & fields}


class CancelIn(BaseModel):
    reason: Reason | None = None
    scope: ChangeScope = ChangeScope.THIS_EVENT


class ChangeOut(BaseModel):
    """FR-16, FR-20: what changed, for the "what changed" display."""

    old_values: dict
    new_values: dict
    reason: str | None
    changed_at: datetime
    changed_by: str | None

    @classmethod
    def from_change(
        cls, change: EventChange, old_values: dict, new_values: dict
    ) -> "ChangeOut":
        return cls(
            old_values=old_values,
            new_values=new_values,
            reason=change.reason,
            changed_at=_as_utc(change.changed_at),
            changed_by=change.changed_by.name if change.changed_by else None,
        )


def _history(event: Event) -> list[ChangeOut]:
    """The event's changes, oldest first.

    A stored change has only the values that changed. When it moved one of the
    two times, the other one is added, so the app can show the whole time range
    of that moment. It is found by walking back from the event's current times.
    """
    times = {name: getattr(event, name).isoformat() for name in ("start_at", "end_at")}
    history = []
    for change in reversed(event.history):
        old_values, new_values = change.old_values, change.new_values
        if times.keys() & new_values.keys():
            new_values = times | new_values
            times = {name: old_values.get(name, times[name]) for name in times}
            old_values = times | old_values
        history.append(ChangeOut.from_change(change, old_values, new_values))
    return history[::-1]


def _latest_change(event: Event) -> ChangeOut | None:
    """FR-20: the last change members must know about. A later edit of only the
    title or the description does not hide it."""
    changes = list(zip(event.history, _history(event), strict=True))
    for change, shown in reversed(changes):
        if change.is_notifiable():
            return shown
    return changes[-1][1] if changes else None


class EventOut(BaseModel):
    id: int
    uid: str
    group_id: int
    group_name: str
    series_id: int | None
    title: str
    description: str | None
    location: str
    start_at: datetime
    end_at: datetime
    status: EventStatus
    sequence: int
    latest_change: ChangeOut | None
    can_edit: bool
    # FR-14: only organizers see how many members a change would alert.
    members_to_notify: int | None = None

    @classmethod
    def from_event(
        cls, event: Event, can_edit: bool, members_to_notify: int | None = None
    ) -> "EventOut":
        return cls(
            id=event.id,
            uid=event.uid,
            group_id=event.group_id,
            group_name=event.group.name,
            series_id=event.series_id,
            title=event.title,
            description=event.description,
            location=event.location,
            start_at=_as_utc(event.start_at),
            end_at=_as_utc(event.end_at),
            status=event.status,
            sequence=event.sequence,
            latest_change=_latest_change(event),
            can_edit=can_edit,
            members_to_notify=members_to_notify if can_edit else None,
        )


class EventDetailOut(EventOut):
    history: list[ChangeOut]

    @classmethod
    def from_event(
        cls, event: Event, can_edit: bool, members_to_notify: int | None = None
    ) -> "EventDetailOut":
        base = EventOut.from_event(event, can_edit, members_to_notify)
        return cls(
            **base.model_dump(exclude={"latest_change"}),
            latest_change=base.latest_change,
            history=_history(event),
        )


class JoinIn(BaseModel):
    """FR-7: join with a passcode or an invite token, never both."""

    passcode: (
        Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True)] | None
    ) = None
    invite_token: str | None = None

    @model_validator(mode="after")
    def exactly_one_code(self) -> "JoinIn":
        if (self.passcode is None) == (self.invite_token is None):
            raise ValueError("Send either a passcode or an invite token")
        return self


class GroupOut(BaseModel):
    id: int
    name: str
    created_at: datetime
    role: Role
    muted: bool
    calendar_sync: bool
    passcode: str | None
    invite_token: str | None

    @classmethod
    def from_membership(cls, membership: Membership) -> "GroupOut":
        """FR-6: only organizers see the passcode and invite token."""
        group = membership.group
        organizer = membership.role == Role.ORGANIZER
        return cls(
            id=group.id,
            name=group.name,
            created_at=group.created_at,
            role=membership.role,
            muted=membership.muted,
            calendar_sync=membership.calendar_sync,
            passcode=group.passcode if organizer else None,
            invite_token=group.invite_token if organizer else None,
        )


class MemberOut(BaseModel):
    """A group member as organizers see them; no email or phone (NFR-4)."""

    user_id: int
    name: str
    role: Role
    joined_at: datetime

    @classmethod
    def from_membership(cls, membership: Membership) -> "MemberOut":
        return cls(
            user_id=membership.user_id,
            name=membership.user.name,
            role=membership.role,
            joined_at=membership.joined_at,
        )


class RoleIn(BaseModel):
    role: Role


class MembershipIn(BaseModel):
    """FR-10: mute/unmute alerts or toggle calendar sync (.ics emails for new events)."""

    muted: bool | None = None
    calendar_sync: bool | None = None

    @model_validator(mode="after")
    def at_least_one_setting(self) -> "MembershipIn":
        if self.muted is None and self.calendar_sync is None:
            raise ValueError("Send muted and/or calendar_sync")
        return self
