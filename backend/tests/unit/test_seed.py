"""Tests for the demo data script (issue #10)."""

from datetime import datetime, timedelta
from itertools import pairwise

import pytest

from app import seed as seed_module
from app.models import Event, EventChange, EventStatus, Group, Membership, Role, User
from app.security import PasswordHasher
from app.seed import DEMO_PASSWORD, WEEKLY_OCCURRENCES, SeedAlreadyApplied, seed

NOW = datetime(2026, 12, 16, 12, 0)  # a Wednesday, naive UTC like the models


@pytest.fixture
def summary(db):
    return seed(db, now=NOW)


def test_creates_users_groups_events_and_changes(db, summary):
    assert db.query(User).count() == 4
    assert db.query(Group).count() == 2
    assert db.query(Event).count() == len(summary.events) == 5 + WEEKLY_OCCURRENCES
    assert db.query(EventChange).count() == len(summary.changes) == 4


def test_demo_users_log_in_with_the_demo_password(summary):
    hasher = PasswordHasher()
    assert all(hasher.verify(DEMO_PASSWORD, user.password_hash) for user in summary.users)


def test_every_group_has_an_organizer(summary):
    for group in summary.groups:
        assert group.organizers()


def test_muted_member_gets_no_alerts(db, summary):
    chess = db.query(Group).filter_by(name="Chess Club").one()
    zeynep = db.query(User).filter_by(email="zeynep@example.com").one()

    membership = db.query(Membership).filter_by(user=zeynep, group=chess).one()
    assert membership.muted and membership.role == Role.MEMBER
    assert zeynep not in chess.alert_recipients()


def test_events_cover_every_status(summary):
    statuses = {event.status for event in summary.events}
    assert statuses == set(EventStatus)


def test_changed_events_have_history_and_new_sequence(summary):
    for change in summary.changes:
        assert change.event.sequence == 1
        assert change.reason
        assert change.is_notifiable()
        assert set(change.old_values) == set(change.new_values)
        assert None not in change.old_values.values()


def test_delay_moves_start_time(db, summary):
    tournament = db.query(Event).filter_by(title="Spring tournament").one()
    change = tournament.history[0]

    old_start = datetime.fromisoformat(change.old_values["start_at"])
    assert tournament.start_at - old_start == timedelta(minutes=30)
    assert tournament.status == EventStatus.DELAYED


def test_weekly_series_is_on_the_same_weekday(db, summary):
    occurrences = [e for e in summary.events if e.series is not None]

    assert len(occurrences) == WEEKLY_OCCURRENCES
    assert len({e.start_at.weekday() for e in occurrences}) == 1
    gaps = {b.start_at - a.start_at for a, b in pairwise(occurrences)}
    assert gaps == {timedelta(weeks=1)}
    assert occurrences[0].start_at > NOW


def test_only_one_event_is_already_over(summary):
    finished = [e for e in summary.events if not e.is_visible(NOW)]
    assert [e.title for e in finished] == ["Beginners' workshop"]


def test_local_time_is_stored_as_utc():
    day = datetime(2026, 12, 17)
    assert seed_module.local_time(day, 18) == datetime(2026, 12, 17, 15, 0)


def test_refuses_to_run_twice(db, summary):
    with pytest.raises(SeedAlreadyApplied):
        seed(db, now=NOW)
    assert db.query(User).count() == 4


def test_demo_user_can_log_in_through_the_api(client, db):
    seed(db)

    response = client.post(
        "/auth/login", json={"email": "ayse@example.com", "password": DEMO_PASSWORD}
    )
    assert response.status_code == 200
    token = response.json()["access_token"]
    groups = client.get("/groups", headers={"Authorization": f"Bearer {token}"}).json()
    assert {g["name"] for g in groups} == {"Chess Club", "CS101 Lecture"}
