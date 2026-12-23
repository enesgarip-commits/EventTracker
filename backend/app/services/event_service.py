"""EventService: create, edit, cancel and list events (SDD CD-2; FR-11 to FR-20).

Times are naive UTC everywhere in this module, the same as in the models.
"""

import enum
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session, selectinload

from app.models import (
    ChangeScope,
    Channel,
    Event,
    EventChange,
    EventSeries,
    EventStatus,
    Group,
    Membership,
    NotificationJob,
    Role,
    User,
    utcnow,
)
from app.services.group_service import GroupNotFound, NotOrganizer
from app.services.notification_service import NotificationService

# Turkey stays on UTC+3 all year; "today" ends at local midnight.
LOCAL_OFFSET = timedelta(hours=3)
TIME_FIELDS = ("start_at", "end_at")
EDITABLE_FIELDS = ("title", "description", "location", "start_at", "end_at")
MAX_OCCURRENCES = 16  # FR-17: a weekly series covers at most 16 weeks


class EventNotFound(Exception):
    pass


class EventClosed(Exception):
    """The event has ended or was canceled, so it can no longer change."""


class InvalidEvent(Exception):
    pass


class Period(str, enum.Enum):
    """FR-19: how far ahead My Events looks. ALL also reaches the later weeks
    of a long series, which would otherwise be impossible to find."""

    TODAY = "today"
    TOMORROW = "tomorrow"
    WEEK = "week"
    TWO_WEEKS = "2weeks"
    MONTH = "month"
    ALL = "all"


PERIOD_DAYS = {Period.WEEK: 7, Period.TWO_WEEKS: 14, Period.MONTH: 30}


@dataclass
class EventDraft:
    title: str
    location: str
    start_at: datetime
    end_at: datetime
    description: str | None = None
    # FR-17: repeat every week up to and including this (local) date.
    repeat_weekly_until: date | None = None


class EventService:
    def __init__(self, db: Session, clock: Callable[[], datetime] = utcnow):
        self._db = db
        self._clock = clock
        self._notifications = NotificationService(db, clock)

    # ---- create (FR-11, FR-12) --------------------------------------------

    def create(self, user: User, group_id: int, draft: EventDraft) -> Event:
        """Organizers only. New events start On Time with sequence 0.

        A weekly event becomes an EventSeries with one Event per week (FR-17);
        the first occurrence is returned.
        """
        self._require_organizer(user, group_id)
        self._check_times(draft.start_at, draft.end_at)
        starts = self._weekly_starts(draft)
        series = None
        if draft.repeat_weekly_until is not None:
            series = EventSeries(
                group_id=group_id,
                weekday=(draft.start_at + LOCAL_OFFSET).weekday(),
                first_date=draft.start_at,
                until=datetime.combine(draft.repeat_weekly_until, datetime.min.time()),
            )
        length = draft.end_at - draft.start_at
        occurrences = [
            Event(
                group_id=group_id,
                series=series,
                title=draft.title,
                description=draft.description,
                location=draft.location,
                start_at=start,
                end_at=start + length,
                status=EventStatus.ON_TIME,
                sequence=0,
            )
            for start in starts
        ]
        self._db.add_all(occurrences)
        self._db.flush()
        group = self._db.get(Group, group_id)
        if group is not None:
            now = self._clock()
            for recipient in group.calendar_sync_recipients():
                self._db.add(
                    NotificationJob(
                        event_id=occurrences[0].id,
                        change_id=None,
                        recipient_id=recipient.id,
                        channel=Channel.EMAIL,
                        next_attempt_at=now,
                    )
                )
        self._db.commit()
        return occurrences[0]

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
        window_start, window_end = self._period_bounds(period, now)
        query = (
            select(Event)
            .where(
                Event.group_id.in_(my_groups),
                Event.end_at > window_start,
                Event.start_at < window_end,
            )
            .options(selectinload(Event.group), selectinload(Event.history))
            .order_by(Event.start_at, Event.id)
        )
        return list(self._db.scalars(query))

    def list_upcoming_for_group(self, user: User, group_id: int) -> tuple[Group, list[Event]]:
        membership = self._membership(user.id, group_id)
        if membership is None:
            raise GroupNotFound("Group not found")
        now = self._clock()
        query = (
            select(Event)
            .where(Event.group_id == group_id, Event.end_at > now)
            .order_by(Event.start_at, Event.id)
        )
        return membership.group, list(self._db.scalars(query))

    def roles_for(self, user: User) -> dict[int, Role]:
        """The user's role in each of their groups, by group id."""
        rows = self._db.execute(
            select(Membership.group_id, Membership.role).where(Membership.user_id == user.id)
        )
        return {group_id: role for group_id, role in rows}

    def can_edit(self, event: Event, role: Role | None) -> bool:
        """Organizers can change an event until it is canceled or over."""
        return role == Role.ORGANIZER and self._is_open(event)

    def members_to_notify(self, event: Event) -> int:
        """FR-14: "Saving will notify N members" (muted members are skipped)."""
        return len(event.group.alert_recipients())

    # ---- edit (FR-13, FR-14, FR-16, FR-17) ---------------------------------

    def edit(
        self,
        user: User,
        event_id: int,
        changes: dict,
        reason: str | None = None,
        status: EventStatus | None = None,
        scope: ChangeScope = ChangeScope.THIS_EVENT,
    ) -> Event:
        """Apply `changes` and record them in the event's history.

        A time change suggests Delayed and a location change suggests Moved;
        `status` overrides the suggestion. A request that changes nothing
        records nothing.

        With THIS_AND_FUTURE the later open occurrences of the series change
        too: they get the title, place and description in `changes`, even where
        this event already has them, and their times move by the same amount,
        so they stay a week apart.
        """
        event = self._require_open_event(user, event_id)
        if status == EventStatus.CANCELED:
            raise InvalidEvent("Use cancel to cancel an event")

        changed = self._diff(event, changes)
        if any(name in changed for name in TIME_FIELDS):
            self._check_times(
                changed.get("start_at", event.start_at), changed.get("end_at", event.end_at)
            )
        shifts = {name: changed[name] - getattr(event, name) for name in TIME_FIELDS if name in changed}
        same_values = {name: value for name, value in changes.items() if name not in TIME_FIELDS}

        targets = self._in_scope(event, scope)
        if shifts:
            self._check_shifted_times(targets, shifts)

        recorded = []
        for target in targets:
            target_changes = same_values | {
                name: getattr(target, name) + shift for name, shift in shifts.items()
            }
            target_changed = self._diff(target, target_changes)
            new_status = status or self._suggest_status(target, target_changed)
            if new_status != target.status:
                target_changed["status"] = new_status
            if target_changed:
                recorded.append(self._record(target, user, target_changed, reason, scope))
        self._queue_alerts(recorded)
        self._db.commit()
        return event

    # ---- cancel (FR-15, FR-17) ----------------------------------------------

    def cancel(
        self,
        user: User,
        event_id: int,
        reason: str | None = None,
        scope: ChangeScope = ChangeScope.THIS_EVENT,
    ) -> Event:
        event = self._require_open_event(user, event_id)
        recorded = [
            self._record(target, user, {"status": EventStatus.CANCELED}, reason, scope)
            for target in self._in_scope(event, scope)
        ]
        self._queue_alerts(recorded)
        self._db.commit()
        return event

    # ---- helpers -----------------------------------------------------------

    def _in_scope(self, event: Event, scope: ChangeScope) -> list[Event]:
        """The event itself first, then (for THIS_AND_FUTURE) the later open
        occurrences of its series. One save records one change per event; the
        first one is the change the organizer made (FR-17: one alert per
        member comes from it, not from every occurrence)."""
        if scope == ChangeScope.THIS_EVENT:
            return [event]
        if event.series is None:
            raise InvalidEvent("This event is not part of a weekly series")
        later = [
            other
            for other in event.series.occurrences
            if (other.start_at, other.id) > (event.start_at, event.id) and self._is_open(other)
        ]
        return [event, *later]

    @staticmethod
    def _check_shifted_times(targets: list[Event], shifts: dict[str, timedelta]) -> None:
        """A week with other times than the edited one can end up without a
        valid duration. Then nothing is saved and the organizer learns which."""
        no_shift = timedelta()
        for target in targets:
            start_at = target.start_at + shifts.get("start_at", no_shift)
            end_at = target.end_at + shifts.get("end_at", no_shift)
            if end_at <= start_at:
                day = (target.start_at + LOCAL_OFFSET).strftime("%d %b %Y")
                raise InvalidEvent(
                    f"The event on {day} has other times and would end before it starts. "
                    "Change that event first, or change only this event"
                )

    def _queue_alerts(self, recorded: list[EventChange]) -> None:
        """FR-17: one save sends each member one alert, about its first change
        that needs one. That is the edited occurrence, unless only later ones
        changed in a way members must know (for example a new status that the
        edited occurrence already had).
        """
        for change in recorded:
            if self._notifications.enqueue_change(change.event, change):
                break

    def _is_open(self, event: Event) -> bool:
        return event.status != EventStatus.CANCELED and event.end_at > self._clock()

    @staticmethod
    def _diff(event: Event, changes: dict) -> dict:
        return {
            name: value
            for name, value in changes.items()
            if name in EDITABLE_FIELDS and getattr(event, name) != value
        }

    def _weekly_starts(self, draft: EventDraft) -> list[datetime]:
        until = draft.repeat_weekly_until
        if until is None:
            return [draft.start_at]
        starts = []
        start = draft.start_at
        while (start + LOCAL_OFFSET).date() <= until:
            starts.append(start)
            start += timedelta(weeks=1)
        if not starts:
            raise InvalidEvent("The repeat end date must not be before the first date")
        if len(starts) > MAX_OCCURRENCES:
            raise InvalidEvent(f"A weekly event can repeat at most {MAX_OCCURRENCES} times")
        return starts

    def _record(
        self,
        event: Event,
        user: User,
        changed: dict,
        reason: str | None,
        scope: ChangeScope = ChangeScope.THIS_EVENT,
    ) -> EventChange:
        old_values = {name: _as_json(getattr(event, name)) for name in changed}
        for name, value in changed.items():
            setattr(event, name, value)
        event.sequence += 1  # calendar apps replace the old entry (FR-23)
        change = EventChange(
            event=event,
            changed_by=user,
            old_values=old_values,
            new_values={name: _as_json(value) for name, value in changed.items()},
            reason=reason,
            scope=scope,
            changed_at=self._clock(),
        )
        self._db.add(change)
        return change

    @staticmethod
    def _suggest_status(event: Event, changed: dict) -> EventStatus:
        if "location" in changed:
            return EventStatus.MOVED
        if any(name in changed for name in TIME_FIELDS):
            return EventStatus.DELAYED
        return event.status

    def _require_open_event(self, user: User, event_id: int) -> Event:
        # Take the database's write lock before reading the event. Without it, an
        # edit that arrives together with a cancel could bring the event back.
        # SQLite takes the lock at the first write, even one that changes nothing.
        self._db.execute(update(Event).where(Event.id == event_id).values(id=event_id))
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
    def _period_bounds(period: Period, now: datetime) -> tuple[datetime, datetime]:
        tomorrow_start = (
            (now + LOCAL_OFFSET).replace(hour=0, minute=0, second=0, microsecond=0)
            + timedelta(days=1)
            - LOCAL_OFFSET
        )
        if period == Period.TODAY:
            return now, tomorrow_start
        if period == Period.TOMORROW:
            return tomorrow_start, tomorrow_start + timedelta(days=1)
        if period == Period.ALL:
            return now, datetime.max
        return now, now + timedelta(days=PERIOD_DAYS[period])


def _as_json(value):
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, EventStatus):
        return value.value
    return value
