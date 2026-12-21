"""EventService: create, edit, cancel and list events (SDD CD-2; FR-11 to FR-20).

Times are naive UTC everywhere in this module, the same as in the models.
"""

import enum
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import (
    ChangeScope,
    Event,
    EventChange,
    EventStatus,
    Membership,
    Role,
    User,
    utcnow,
)
from app.services.group_service import GroupNotFound, NotOrganizer

# Turkey stays on UTC+3 all year; "today" ends at local midnight.
LOCAL_OFFSET = timedelta(hours=3)
TIME_FIELDS = ("start_at", "end_at")
EDITABLE_FIELDS = ("title", "description", "location", "start_at", "end_at")


class EventNotFound(Exception):
    pass


class EventClosed(Exception):
    """The event has ended or was canceled, so it can no longer change."""


class InvalidEvent(Exception):
    pass


class Period(str, enum.Enum):
    """FR-19: how far ahead My Events looks."""

    TODAY = "today"
    WEEK = "week"
    TWO_WEEKS = "2weeks"
    MONTH = "month"


PERIOD_DAYS = {Period.WEEK: 7, Period.TWO_WEEKS: 14, Period.MONTH: 30}


@dataclass
class EventDraft:
    title: str
    location: str
    start_at: datetime
    end_at: datetime
    description: str | None = None


class EventService:
    def __init__(self, db: Session, clock: Callable[[], datetime] = utcnow):
        self._db = db
        self._clock = clock

    # ---- create (FR-11, FR-12) --------------------------------------------

    def create(self, user: User, group_id: int, draft: EventDraft) -> Event:
        """Organizers only. New events start On Time with sequence 0."""
        self._require_organizer(user, group_id)
        self._check_times(draft.start_at, draft.end_at)
        event = Event(
            group_id=group_id,
            title=draft.title,
            description=draft.description,
            location=draft.location,
            start_at=draft.start_at,
            end_at=draft.end_at,
            status=EventStatus.ON_TIME,
            sequence=0,
        )
        self._db.add(event)
        self._db.commit()
        return event

    # ---- read --------------------------------------------------------------

    def get_for(self, user: User, event_id: int) -> tuple[Event, Membership]:
        """Members only; others get the same answer as for a missing event."""
        event = self._db.get(Event, event_id)
        membership = event and self._membership(user.id, event.group_id)
        if membership is None:
            raise EventNotFound("Event not found")
        return event, membership

    def list_for(
        self, user: User, period: Period = Period.WEEK, group_id: int | None = None
    ) -> list[Event]:
        """FR-18 to FR-20: upcoming events from my groups, soonest first.

        Events that already started but have not ended (canceled ones too)
        stay in the list until their end time.
        """
        now = self._clock()
        my_groups = select(Membership.group_id).where(Membership.user_id == user.id)
        if group_id is not None:
            if self._membership(user.id, group_id) is None:
                raise GroupNotFound("Group not found")
            my_groups = my_groups.where(Membership.group_id == group_id)
        query = (
            select(Event)
            .where(
                Event.group_id.in_(my_groups),
                Event.end_at > now,
                Event.start_at < self._period_end(period, now),
            )
            .options(selectinload(Event.group), selectinload(Event.history))
            .order_by(Event.start_at, Event.id)
        )
        return list(self._db.scalars(query))

    def roles_for(self, user: User) -> dict[int, Role]:
        """The user's role in each of their groups, by group id."""
        rows = self._db.execute(
            select(Membership.group_id, Membership.role).where(Membership.user_id == user.id)
        )
        return {group_id: role for group_id, role in rows}

    def can_edit(self, event: Event, role: Role | None) -> bool:
        """Organizers can change an event until it is canceled or over."""
        return (
            role == Role.ORGANIZER
            and event.status != EventStatus.CANCELED
            and event.end_at > self._clock()
        )

    def members_to_notify(self, event: Event) -> int:
        """FR-14: "Saving will notify N members" (muted members are skipped)."""
        return len(event.group.alert_recipients())

    # ---- edit (FR-13, FR-14, FR-16) ----------------------------------------

    def edit(
        self,
        user: User,
        event_id: int,
        changes: dict,
        reason: str | None = None,
        status: EventStatus | None = None,
    ) -> Event:
        """Apply `changes` and record them in the event's history.

        A time change suggests Delayed and a location change suggests Moved;
        `status` overrides the suggestion. A request that changes nothing
        records nothing.
        """
        event = self._require_open_event(user, event_id)
        if status == EventStatus.CANCELED:
            raise InvalidEvent("Use cancel to cancel an event")

        changed = {
            name: value
            for name, value in changes.items()
            if name in EDITABLE_FIELDS and getattr(event, name) != value
        }
        start_at = changed.get("start_at", event.start_at)
        end_at = changed.get("end_at", event.end_at)
        if "start_at" in changed or "end_at" in changed:
            self._check_times(start_at, end_at)

        new_status = status or self._suggest_status(event, changed)
        if new_status != event.status:
            changed["status"] = new_status
        if not changed:
            return event

        self._record(event, user, changed, reason)
        self._db.commit()
        return event

    # ---- cancel (FR-15) -----------------------------------------------------

    def cancel(self, user: User, event_id: int, reason: str | None = None) -> Event:
        event = self._require_open_event(user, event_id)
        self._record(event, user, {"status": EventStatus.CANCELED}, reason)
        self._db.commit()
        return event

    # ---- helpers -----------------------------------------------------------

    def _record(self, event: Event, user: User, changed: dict, reason: str | None) -> None:
        old_values = {name: _as_json(getattr(event, name)) for name in changed}
        for name, value in changed.items():
            setattr(event, name, value)
        event.sequence += 1  # calendar apps replace the old entry (FR-23)
        self._db.add(
            EventChange(
                event=event,
                changed_by=user,
                old_values=old_values,
                new_values={name: _as_json(value) for name, value in changed.items()},
                reason=reason,
                scope=ChangeScope.THIS_EVENT,
                changed_at=self._clock(),
            )
        )

    @staticmethod
    def _suggest_status(event: Event, changed: dict) -> EventStatus:
        if "location" in changed:
            return EventStatus.MOVED
        if any(name in changed for name in TIME_FIELDS):
            return EventStatus.DELAYED
        return event.status

    def _require_open_event(self, user: User, event_id: int) -> Event:
        event, membership = self.get_for(user, event_id)
        if membership.role != Role.ORGANIZER:
            raise NotOrganizer("Only organizers can do this")
        if event.status == EventStatus.CANCELED:
            raise EventClosed("This event was canceled")
        if event.end_at <= self._clock():
            raise EventClosed("This event has already ended")
        return event

    def _require_organizer(self, user: User, group_id: int) -> None:
        membership = self._membership(user.id, group_id)
        if membership is None:
            raise GroupNotFound("Group not found")
        if membership.role != Role.ORGANIZER:
            raise NotOrganizer("Only organizers can do this")

    def _check_times(self, start_at: datetime, end_at: datetime) -> None:
        if end_at <= start_at:
            raise InvalidEvent("The end time must be after the start time")
        if end_at <= self._clock():
            raise InvalidEvent("The event would already be over")

    def _membership(self, user_id: int, group_id: int) -> Membership | None:
        return self._db.scalar(
            select(Membership).where(
                Membership.user_id == user_id, Membership.group_id == group_id
            )
        )

    @staticmethod
    def _period_end(period: Period, now: datetime) -> datetime:
        if period == Period.TODAY:
            local_midnight = (now + LOCAL_OFFSET).replace(
                hour=0, minute=0, second=0, microsecond=0
            ) + timedelta(days=1)
            return local_midnight - LOCAL_OFFSET
        return now + timedelta(days=PERIOD_DAYS[period])


def _as_json(value):
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, EventStatus):
        return value.value
    return value
