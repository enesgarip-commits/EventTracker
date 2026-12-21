"""Unit tests for EventService (FR-11 to FR-20)."""

from datetime import datetime, timedelta

import pytest

from app.models import EventChange, EventStatus, Membership, Role, User
from app.security import RateLimiter
from app.services.event_service import (
    EventClosed,
    EventDraft,
    EventNotFound,
    EventService,
    InvalidEvent,
    Period,
)
from app.services.group_service import GroupNotFound, GroupService, NotOrganizer

NOW = datetime(2026, 12, 16, 9, 0)  # Wednesday 12:00 in Turkey (UTC+3)


class FakeClock:
    def __init__(self):
        self.now = NOW

    def __call__(self):
        return self.now

    def advance(self, **kwargs):
        self.now += timedelta(**kwargs)


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def events(db, clock):
    return EventService(db, clock)


def make_user(db, email: str) -> User:
    user = User(name=email.split("@")[0].title(), email=email, password_hash="x")
    db.add(user)
    db.commit()
    return user


@pytest.fixture
def ayse(db):
    return make_user(db, "ayse@uni.edu")


@pytest.fixture
def mehmet(db):
    return make_user(db, "mehmet@uni.edu")


@pytest.fixture
def chess(db, ayse, mehmet):
    """Ayse organizes the group; Mehmet is a plain member."""
    groups = GroupService(db, RateLimiter(db))
    group = groups.create(ayse, "Chess Club").group
    groups.join(mehmet, passcode=group.passcode)
    return group


def draft(start_in_hours: float = 24, hours: float = 2, **overrides) -> EventDraft:
    start = NOW + timedelta(hours=start_in_hours)
    values = {
        "title": "Practice",
        "location": "Room 204",
        "start_at": start,
        "end_at": start + timedelta(hours=hours),
    }
    return EventDraft(**(values | overrides))


@pytest.fixture
def practice(events, ayse, chess):
    return events.create(ayse, chess.id, draft())


# ---------------- create (FR-11, FR-12) ----------------


def test_create_starts_on_time_with_sequence_zero(practice, chess):
    assert practice.status == EventStatus.ON_TIME
    assert practice.sequence == 0
    assert practice.uid.endswith("@eventtracker")
    assert practice.group_id == chess.id
    assert practice.history == []


def test_every_event_gets_its_own_uid(events, ayse, chess, practice):
    other = events.create(ayse, chess.id, draft(start_in_hours=48))
    assert other.uid != practice.uid


def test_member_cannot_create(events, mehmet, chess):
    with pytest.raises(NotOrganizer):
        events.create(mehmet, chess.id, draft())


def test_non_member_cannot_create(db, events, chess):
    zeynep = make_user(db, "zeynep@uni.edu")
    with pytest.raises(GroupNotFound):
        events.create(zeynep, chess.id, draft())


def test_end_must_be_after_start(events, ayse, chess):
    with pytest.raises(InvalidEvent):
        events.create(ayse, chess.id, draft(hours=0))


def test_event_that_is_already_over_is_rejected(events, ayse, chess):
    with pytest.raises(InvalidEvent):
        events.create(ayse, chess.id, draft(start_in_hours=-5, hours=2))


def test_event_that_already_started_is_allowed(events, ayse, chess):
    event = events.create(ayse, chess.id, draft(start_in_hours=-1, hours=2))
    assert event.id is not None


# ---------------- edit (FR-13, FR-14, FR-16) ----------------


def later(event, **kwargs):
    return {
        "start_at": event.start_at + timedelta(**kwargs),
        "end_at": event.end_at + timedelta(**kwargs),
    }


def test_time_change_suggests_delayed_and_records_history(events, ayse, practice):
    old_start = practice.start_at
    events.edit(ayse, practice.id, later(practice, minutes=30), reason="Room is busy")

    assert practice.status == EventStatus.DELAYED
    assert practice.sequence == 1
    change = practice.history[-1]
    assert change.reason == "Room is busy"
    assert change.changed_by == ayse
    assert change.changed_at == NOW
    assert change.old_values["start_at"] == old_start.isoformat()
    assert change.old_values["status"] == "ON_TIME"
    assert change.new_values["status"] == "DELAYED"
    assert change.is_notifiable()


def test_location_change_suggests_moved(events, ayse, practice):
    events.edit(ayse, practice.id, {"location": "Library"})

    assert practice.status == EventStatus.MOVED
    assert practice.location == "Library"


def test_time_and_location_change_suggests_moved(events, ayse, practice):
    events.edit(ayse, practice.id, later(practice, hours=1) | {"location": "Library"})
    assert practice.status == EventStatus.MOVED


def test_organizer_can_override_suggested_status(events, ayse, practice):
    events.edit(ayse, practice.id, later(practice, hours=1), status=EventStatus.ON_TIME)

    assert practice.status == EventStatus.ON_TIME
    assert "status" not in practice.history[-1].new_values


def test_status_alone_can_be_changed(events, ayse, practice):
    events.edit(ayse, practice.id, {}, status=EventStatus.DELAYED)

    assert practice.status == EventStatus.DELAYED
    assert practice.history[-1].new_values == {"status": "DELAYED"}


def test_title_change_keeps_status_and_is_not_notifiable(events, ayse, practice):
    events.edit(ayse, practice.id, {"title": "Blitz practice"})

    assert practice.status == EventStatus.ON_TIME
    assert practice.title == "Blitz practice"
    assert not practice.history[-1].is_notifiable()


def test_unchanged_values_record_nothing(db, events, ayse, practice):
    events.edit(ayse, practice.id, {"title": practice.title, "location": practice.location})

    assert practice.sequence == 0
    assert db.query(EventChange).count() == 0


def test_every_change_raises_sequence(events, ayse, practice):
    events.edit(ayse, practice.id, {"title": "A"})
    events.edit(ayse, practice.id, {"title": "B"})

    assert practice.sequence == 2
    assert [c.new_values["title"] for c in practice.history] == ["A", "B"]


def test_edit_cannot_cancel(events, ayse, practice):
    with pytest.raises(InvalidEvent):
        events.edit(ayse, practice.id, {}, status=EventStatus.CANCELED)


def test_edit_checks_new_times(events, ayse, practice):
    with pytest.raises(InvalidEvent):
        events.edit(ayse, practice.id, {"end_at": practice.start_at})
    assert practice.sequence == 0


def test_member_cannot_edit(events, mehmet, practice):
    with pytest.raises(NotOrganizer):
        events.edit(mehmet, practice.id, {"title": "Mine now"})


def test_non_member_gets_not_found(db, events, practice):
    zeynep = make_user(db, "zeynep@uni.edu")
    with pytest.raises(EventNotFound):
        events.edit(zeynep, practice.id, {"title": "x"})


def test_ended_event_cannot_be_edited(events, ayse, practice, clock):
    clock.advance(days=2)
    with pytest.raises(EventClosed):
        events.edit(ayse, practice.id, {"title": "Too late"})


def test_members_to_notify_skips_muted(db, events, practice, mehmet):
    assert events.members_to_notify(practice) == 2

    membership = db.query(Membership).filter_by(user=mehmet).one()
    membership.mute()
    db.commit()

    assert events.members_to_notify(practice) == 1


# ---------------- cancel (FR-15) ----------------


def test_cancel_sets_status_records_change_and_raises_sequence(events, ayse, practice):
    events.cancel(ayse, practice.id, reason="Rain")

    assert practice.status == EventStatus.CANCELED
    assert practice.sequence == 1
    assert practice.history[-1].new_values == {"status": "CANCELED"}
    assert practice.history[-1].reason == "Rain"


def test_canceled_event_cannot_be_canceled_or_edited_again(events, ayse, practice):
    events.cancel(ayse, practice.id)

    with pytest.raises(EventClosed):
        events.cancel(ayse, practice.id)
    with pytest.raises(EventClosed):
        events.edit(ayse, practice.id, {"title": "Back on"})


def test_member_cannot_cancel(events, mehmet, practice):
    with pytest.raises(NotOrganizer):
        events.cancel(mehmet, practice.id)


def test_can_edit_only_open_events_as_organizer(events, ayse, practice, clock):
    assert events.can_edit(practice, Role.ORGANIZER)
    assert not events.can_edit(practice, Role.MEMBER)
    assert not events.can_edit(practice, None)
    clock.advance(days=2)
    assert not events.can_edit(practice, Role.ORGANIZER)


# ---------------- list (FR-18 to FR-20) ----------------


def titles(found):
    return [event.title for event in found]


def test_list_is_sorted_and_limited_to_the_period(events, ayse, mehmet, chess):
    for title, hours in [("Later", 72), ("Next month", 24 * 20), ("Soon", 2)]:
        events.create(ayse, chess.id, draft(start_in_hours=hours, title=title))

    assert titles(events.list_for(mehmet)) == ["Soon", "Later"]
    assert titles(events.list_for(mehmet, Period.MONTH)) == ["Soon", "Later", "Next month"]


def test_today_ends_at_local_midnight(events, ayse, mehmet, chess):
    # NOW is 12:00 local; local midnight is 21:00 UTC today.
    events.create(ayse, chess.id, draft(start_in_hours=11.5, title="Tonight"))
    events.create(ayse, chess.id, draft(start_in_hours=12.5, title="After midnight"))

    assert titles(events.list_for(mehmet, Period.TODAY)) == ["Tonight"]
    assert titles(events.list_for(mehmet, Period.TWO_WEEKS)) == ["Tonight", "After midnight"]


def test_canceled_and_ongoing_events_stay_until_they_end(events, ayse, mehmet, chess, clock):
    event = events.create(ayse, chess.id, draft(start_in_hours=1, hours=2))
    events.cancel(ayse, event.id)

    clock.advance(hours=2)  # started an hour ago
    assert titles(events.list_for(mehmet)) == ["Practice"]
    clock.advance(hours=1, minutes=1)  # ended
    assert events.list_for(mehmet) == []


def test_list_only_shows_my_groups(db, events, ayse, chess, practice):
    zeynep = make_user(db, "zeynep@uni.edu")
    hiking = GroupService(db, RateLimiter(db)).create(zeynep, "Hiking").group
    events.create(zeynep, hiking.id, draft(title="Hike"))

    assert titles(events.list_for(ayse)) == ["Practice"]
    assert titles(events.list_for(zeynep)) == ["Hike"]


def test_left_group_events_disappear(db, events, mehmet, chess, practice):
    # Leaving is #62; deleting the membership is what it does.
    db.delete(db.query(Membership).filter_by(user=mehmet).one())
    db.commit()
    assert events.list_for(mehmet) == []


def test_group_filter(db, events, ayse, chess, practice):
    hiking = GroupService(db, RateLimiter(db)).create(ayse, "Hiking").group
    events.create(ayse, hiking.id, draft(title="Hike"))

    assert titles(events.list_for(ayse, group_id=hiking.id)) == ["Hike"]
    assert titles(events.list_for(ayse)) == ["Practice", "Hike"]


def test_group_filter_for_other_group_raises(db, events, chess):
    zeynep = make_user(db, "zeynep@uni.edu")
    with pytest.raises(GroupNotFound):
        events.list_for(zeynep, group_id=chess.id)


def test_get_for_returns_membership(events, mehmet, practice):
    event, membership = events.get_for(mehmet, practice.id)
    assert event is practice
    assert membership.role == Role.MEMBER


def test_get_for_missing_event(events, mehmet):
    with pytest.raises(EventNotFound):
        events.get_for(mehmet, 999)
