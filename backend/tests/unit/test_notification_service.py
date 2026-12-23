"""Tests for the notification outbox (issue #21; FR-22, FR-24): which jobs a
saved change leaves in the database."""

from datetime import datetime, timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.models import (
    ChangeScope,
    Channel,
    EventChange,
    EventStatus,
    JobStatus,
    Membership,
    NotificationJob,
    User,
)
from app.security import RateLimiter
from app.services.event_service import EventDraft, EventService
from app.services.group_service import GroupService
from app.services.notification_service import NotificationService

NOW = datetime(2026, 12, 16, 9, 0)
EMAIL, SMS = Channel.EMAIL, Channel.SMS


@pytest.fixture
def events(db):
    return EventService(db, clock=lambda: NOW)


@pytest.fixture
def groups(db):
    return GroupService(db, RateLimiter(db))


def make_user(db, name: str) -> User:
    user = User(name=name, email=f"{name}@uni.edu", password_hash="x")
    db.add(user)
    db.commit()
    return user


@pytest.fixture
def ayse(db):
    return make_user(db, "ayse")


@pytest.fixture
def mehmet(db):
    """Opted in to SMS."""
    user = make_user(db, "mehmet")
    user.opt_in_sms("+905551112233")
    db.commit()
    return user


@pytest.fixture
def chess(groups, ayse, mehmet):
    """Ayse organizes the group; Mehmet is a plain member."""
    group = groups.create(ayse, "Chess Club").group
    groups.join(mehmet, passcode=group.passcode)
    return group


def create(events, user, group, start_in_hours: float = 72, **overrides):
    start = NOW + timedelta(hours=start_in_hours)
    draft = EventDraft("Practice", "Room 204", start, start + timedelta(hours=2), **overrides)
    return events.create(user, group.id, draft)


@pytest.fixture
def practice(events, ayse, chess):
    """Starts in three days, so it is not urgent."""
    return create(events, ayse, chess)


@pytest.fixture
def weekly(events, ayse, chess):
    """Three weekly occurrences, the first one in three days."""
    until = (NOW + timedelta(days=17)).date()
    return create(events, ayse, chess, repeat_weekly_until=until).series.occurrences


def move_to(start_in_hours: float) -> dict:
    start = NOW + timedelta(hours=start_in_hours)
    return {"start_at": start, "end_at": start + timedelta(hours=2)}


def queued(db) -> list[tuple[str, Channel]]:
    """Who gets an alert, and how."""
    rows = db.execute(
        select(User.name, NotificationJob.channel)
        .join(User, User.id == NotificationJob.recipient_id)
        .order_by(User.name, NotificationJob.channel)
    )
    return [tuple(row) for row in rows]


def alerted_events(db) -> set[int]:
    return set(db.scalars(select(NotificationJob.event_id)))


# ---------------- who gets an alert (FR-22) ----------------


@pytest.mark.parametrize(
    "edit",
    [
        {"changes": {"location": "Hall A"}},
        {"changes": {"start_at": NOW + timedelta(hours=73)}},
        {"changes": {"end_at": NOW + timedelta(hours=75)}},
        {"changes": {}, "status": EventStatus.DELAYED},
    ],
)
def test_change_queues_an_email_for_every_member(db, events, ayse, practice, edit):
    events.edit(ayse, practice.id, **edit)

    # The organizer who made the change is a recipient too (FR-14).
    assert queued(db) == [("ayse", EMAIL), ("mehmet", EMAIL)]


def test_job_is_ready_to_send_and_points_to_its_change(db, events, ayse, practice):
    events.edit(ayse, practice.id, {"location": "Hall A"})

    change = db.scalars(select(EventChange)).one()
    for job in db.scalars(select(NotificationJob)):
        assert (job.event_id, job.change_id) == (practice.id, change.id)
        assert (job.status, job.attempts, job.next_attempt_at) == (JobStatus.PENDING, 0, NOW)


def test_cancel_queues_an_email_for_every_member(db, events, ayse, practice):
    events.cancel(ayse, practice.id, "Rain")

    assert queued(db) == [("ayse", EMAIL), ("mehmet", EMAIL)]


@pytest.mark.parametrize(
    "changes", [{"title": "Blitz"}, {"description": "Bring a board"}, {"location": "Room 204"}]
)
def test_title_description_or_empty_edit_queues_nothing(db, events, ayse, practice, changes):
    events.edit(ayse, practice.id, changes)

    assert queued(db) == []


def test_muted_member_gets_nothing(db, events, groups, ayse, mehmet, chess, practice):
    groups.set_muted(mehmet, chess.id, True)

    events.cancel(ayse, practice.id)

    assert queued(db) == [("ayse", EMAIL)]


def test_member_who_left_gets_nothing(db, events, groups, ayse, mehmet, chess, practice):
    groups.leave(mehmet, chess.id)
    db.expire_all()  # the next request starts with a fresh session

    events.edit(ayse, practice.id, {"location": "Hall A"})

    assert queued(db) == [("ayse", EMAIL)]


# ---------------- SMS (FR-24) ----------------


@pytest.mark.parametrize(
    ("old_start", "new_start", "sms"),
    [
        (5, 6, True),
        (5, 7 * 24, True),  # moved away: a student may be about to leave for it
        (72, 5, True),  # moved closer
        (24, 72, True),
        (72, 24, True),
        (24.5, 72, False),
        (72, 96, False),
        (-1, 72, False),  # it had already started
    ],
)
def test_sms_when_old_or_new_start_is_within_24_hours(
    db, events, ayse, chess, old_start, new_start, sms
):
    event = create(events, ayse, chess, start_in_hours=old_start)

    events.edit(ayse, event.id, move_to(new_start))

    # Only Mehmet opted in, and he gets the email as well.
    expected = [("ayse", EMAIL), ("mehmet", EMAIL)] + ([("mehmet", SMS)] if sms else [])
    assert queued(db) == expected


def test_cancel_and_place_change_send_sms_for_an_event_that_starts_soon(db, events, ayse, chess):
    moved = create(events, ayse, chess, start_in_hours=3)
    canceled = create(events, ayse, chess, start_in_hours=3)

    events.edit(ayse, moved.id, {"location": "Hall A"})
    events.cancel(ayse, canceled.id)

    sms = select(NotificationJob.event_id).where(NotificationJob.channel == SMS)
    assert sorted(db.scalars(sms)) == [moved.id, canceled.id]


def test_muted_member_gets_no_sms(db, events, groups, ayse, mehmet, chess):
    event = create(events, ayse, chess, start_in_hours=3)
    groups.set_muted(mehmet, chess.id, True)

    events.cancel(ayse, event.id)

    assert queued(db) == [("ayse", EMAIL)]


# ---------------- weekly series (FR-17) ----------------


def test_series_edit_sends_one_alert_about_the_edited_occurrence(db, events, ayse, weekly):
    events.edit(
        ayse, weekly[1].id, {"location": "Hall A"}, scope=ChangeScope.THIS_AND_FUTURE
    )

    assert db.query(EventChange).count() == 2
    assert queued(db) == [("ayse", EMAIL), ("mehmet", EMAIL)]
    assert alerted_events(db) == {weekly[1].id}


def test_series_cancel_sends_one_alert_about_the_edited_occurrence(db, events, ayse, weekly):
    events.cancel(ayse, weekly[0].id, scope=ChangeScope.THIS_AND_FUTURE)

    assert db.query(EventChange).count() == 3
    assert queued(db) == [("ayse", EMAIL), ("mehmet", EMAIL)]
    assert alerted_events(db) == {weekly[0].id}


@pytest.mark.parametrize("changes", [{}, {"title": "Blitz"}])
def test_series_alert_is_about_a_later_occurrence_if_only_those_changed(
    db, events, ayse, weekly, changes
):
    """The edited occurrence is already Delayed, so the save gives a new status
    to the later ones only. Members still need to hear about it, once."""
    weekly[0].status = EventStatus.DELAYED
    db.commit()

    events.edit(
        ayse,
        weekly[0].id,
        changes,
        status=EventStatus.DELAYED,
        scope=ChangeScope.THIS_AND_FUTURE,
    )

    assert queued(db) == [("ayse", EMAIL), ("mehmet", EMAIL)]
    assert alerted_events(db) == {weekly[1].id}


# ---------------- one transaction (NFR-2, NFR-7) ----------------


@pytest.mark.parametrize("action", ["edit", "cancel"])
def test_failure_while_queueing_saves_neither_the_change_nor_jobs(
    db, events, ayse, practice, action
):
    # The database accepts Ayse's job and then refuses Mehmet's.
    db.execute(
        text(
            "CREATE TRIGGER refuse BEFORE INSERT ON notification_jobs WHEN NEW.recipient_id > 1 "
            "BEGIN SELECT RAISE(ABORT, 'refused'); END"
        )
    )
    db.commit()

    with pytest.raises(IntegrityError):
        if action == "edit":
            events.edit(ayse, practice.id, {"location": "Hall A"})
        else:
            events.cancel(ayse, practice.id)
    db.rollback()  # what closing the request's session does

    db.refresh(practice)
    assert (practice.location, practice.status) == ("Room 204", EventStatus.ON_TIME)
    assert practice.sequence == 0
    assert db.query(EventChange).count() == 0
    assert db.query(NotificationJob).count() == 0


def test_enqueue_change_counts_recipients_and_does_not_commit(db, ayse, chess, events):
    event = create(events, ayse, chess, start_in_hours=3)
    change = EventChange(event=event, new_values={"location": "Hall A"})
    db.add(change)

    # Two members, three jobs: Mehmet gets an email and an SMS.
    assert NotificationService(db, lambda: NOW).enqueue_change(event, change) == 2
    db.flush()
    assert db.query(NotificationJob).count() == 3

    db.rollback()
    assert db.query(NotificationJob).count() == 0


def test_no_recipients_when_everyone_muted(db, events, ayse, chess, practice):
    for membership in db.scalars(select(Membership)):
        membership.mute()
    db.commit()

    events.cancel(ayse, practice.id)

    assert practice.status == EventStatus.CANCELED
    assert queued(db) == []
