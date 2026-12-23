"""Unit tests for EventService (FR-11 to FR-20)."""

from datetime import date, datetime, timedelta
from itertools import pairwise

import pytest

from app.models import ChangeScope, EventChange, EventStatus, Membership, Role, User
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


def test_tomorrow_covers_only_the_next_local_day(events, ayse, mehmet, chess):
    # NOW is 12:00 local; tomorrow runs from +12h to +36h.
    events.create(ayse, chess.id, draft(start_in_hours=2, hours=1, title="Today"))
    events.create(ayse, chess.id, draft(start_in_hours=13, hours=1, title="Tomorrow morning"))
    events.create(ayse, chess.id, draft(start_in_hours=35, hours=1, title="Tomorrow night"))
    events.create(ayse, chess.id, draft(start_in_hours=37, hours=1, title="Day after"))

    assert titles(events.list_for(mehmet, Period.TOMORROW)) == [
        "Tomorrow morning",
        "Tomorrow night",
    ]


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


# ---------------- weekly series (FR-17) ----------------

FIRST_DAY = date(2026, 12, 17)  # draft() starts Thursday 17 Dec, 12:00 in Turkey
FIRST_START = NOW + timedelta(hours=24)


def weekly(events, ayse, chess, weeks: int = 4):
    """A weekly practice from 17 Dec, `weeks` weeks after the first one."""
    until = FIRST_DAY + timedelta(weeks=weeks)
    first = events.create(ayse, chess.id, draft(repeat_weekly_until=until))
    return first.series.occurrences


def history_scopes(event):
    return [change.scope for change in event.history]


def test_weekly_event_creates_one_occurrence_per_week(events, ayse, chess):
    occurrences = weekly(events, ayse, chess, weeks=4)

    assert len(occurrences) == 5
    gaps = {b.start_at - a.start_at for a, b in pairwise(occurrences)}
    assert gaps == {timedelta(weeks=1)}
    assert {o.end_at - o.start_at for o in occurrences} == {timedelta(hours=2)}
    assert len({o.uid for o in occurrences}) == 5
    assert occurrences[0].series.weekday == 3  # Thursday


def test_repeat_until_the_first_day_makes_one_occurrence(events, ayse, chess):
    assert len(weekly(events, ayse, chess, weeks=0)) == 1


def test_series_has_at_most_16_occurrences(events, ayse, chess):
    assert len(weekly(events, ayse, chess, weeks=15)) == 16

    with pytest.raises(InvalidEvent, match="at most 16"):
        weekly(events, ayse, chess, weeks=16)


def test_repeat_end_before_first_day_is_invalid(events, ayse, chess):
    with pytest.raises(InvalidEvent):
        events.create(
            ayse, chess.id, draft(repeat_weekly_until=FIRST_DAY - timedelta(days=1))
        )


def test_this_event_only_changes_one_occurrence(events, ayse, chess):
    first, second, third = weekly(events, ayse, chess, weeks=2)

    events.edit(ayse, second.id, {"location": "Hall A"})

    assert [o.location for o in (first, second, third)] == ["Room 204", "Hall A", "Room 204"]
    assert history_scopes(second) == [ChangeScope.THIS_EVENT]
    assert third.history == []


def test_all_future_changes_this_and_later_occurrences(events, ayse, chess):
    first, second, third, fourth = weekly(events, ayse, chess, weeks=3)
    later = second.start_at + timedelta(hours=1)

    events.edit(
        ayse,
        second.id,
        {"location": "Hall A", "start_at": later, "end_at": later + timedelta(hours=2)},
        reason="New room",
        scope=ChangeScope.THIS_AND_FUTURE,
    )

    assert first.location == "Room 204"
    assert first.history == []
    for o in (second, third, fourth):
        assert o.location == "Hall A"
        assert o.status == EventStatus.MOVED
        assert o.sequence == 1
        assert history_scopes(o) == [ChangeScope.THIS_AND_FUTURE]
        assert o.history[0].reason == "New room"
    # the times moved by one hour and stay a week apart
    assert third.start_at - second.start_at == timedelta(weeks=1)
    assert fourth.start_at == FIRST_START + timedelta(weeks=3, hours=1)


@pytest.mark.parametrize(
    "changes",
    [
        {"start_at": FIRST_START + timedelta(minutes=90)},
        {"end_at": FIRST_START + timedelta(minutes=30)},
    ],
)
def test_all_future_cannot_end_a_shorter_week_before_it_starts(events, ayse, chess, changes):
    first, second, third = weekly(events, ayse, chess, weeks=2)
    second_start = second.start_at
    events.edit(ayse, second.id, {"end_at": second_start + timedelta(hours=1)})

    with pytest.raises(InvalidEvent, match="24 Dec 2026"):
        events.edit(ayse, first.id, changes, scope=ChangeScope.THIS_AND_FUTURE)

    # Nothing is saved, also not for the weeks that would have been fine.
    assert [o.start_at for o in (first, second, third)] == [
        FIRST_START,
        second_start,
        FIRST_START + timedelta(weeks=2),
    ]
    assert first.history == third.history == []


def test_all_future_copies_a_place_this_event_already_has(events, ayse, chess):
    first, second, third = weekly(events, ayse, chess, weeks=2)
    events.edit(ayse, second.id, {"location": "Hall A"})

    events.edit(ayse, second.id, {"location": "Hall A"}, scope=ChangeScope.THIS_AND_FUTURE)

    assert [o.location for o in (first, second, third)] == ["Room 204", "Hall A", "Hall A"]
    assert third.status == EventStatus.MOVED
    assert len(second.history) == 1  # nothing changed there the second time


def test_all_future_keeps_each_occurrence_status_when_only_title_changes(
    events, ayse, chess
):
    first, second, third = weekly(events, ayse, chess, weeks=2)
    events.edit(ayse, third.id, {"location": "Hall A"})  # third is now Moved

    events.edit(ayse, second.id, {"title": "Blitz"}, scope=ChangeScope.THIS_AND_FUTURE)

    assert [o.title for o in (first, second, third)] == ["Practice", "Blitz", "Blitz"]
    assert [o.status for o in (second, third)] == [EventStatus.ON_TIME, EventStatus.MOVED]


def test_all_future_skips_canceled_occurrences(events, ayse, chess):
    first, second, third = weekly(events, ayse, chess, weeks=2)
    events.cancel(ayse, second.id)

    events.edit(ayse, first.id, {"title": "Blitz"}, scope=ChangeScope.THIS_AND_FUTURE)

    assert [o.title for o in (first, second, third)] == ["Blitz", "Practice", "Blitz"]


def test_one_save_records_the_edited_occurrence_first(db, events, ayse, chess):
    """#21 queues the alerts of a series save from its first change only, so a
    member gets one alert per save, not one per occurrence."""
    _, second, third = weekly(events, ayse, chess, weeks=2)

    events.edit(ayse, second.id, {"location": "Hall A"}, scope=ChangeScope.THIS_AND_FUTURE)

    changes = db.query(EventChange).order_by(EventChange.id).all()
    assert [c.event_id for c in changes] == [second.id, third.id]


def test_cancel_all_future(events, ayse, chess):
    first, second, third = weekly(events, ayse, chess, weeks=2)

    events.cancel(ayse, second.id, "Exams", scope=ChangeScope.THIS_AND_FUTURE)

    assert [o.status for o in (first, second, third)] == [
        EventStatus.ON_TIME,
        EventStatus.CANCELED,
        EventStatus.CANCELED,
    ]
    assert third.history[0].reason == "Exams"


def test_all_future_needs_a_series(events, ayse, practice):
    with pytest.raises(InvalidEvent, match="weekly series"):
        events.edit(ayse, practice.id, {"title": "x"}, scope=ChangeScope.THIS_AND_FUTURE)
    with pytest.raises(InvalidEvent, match="weekly series"):
        events.cancel(ayse, practice.id, scope=ChangeScope.THIS_AND_FUTURE)
