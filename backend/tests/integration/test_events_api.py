"""API tests for the events endpoints, through real HTTP requests."""

from datetime import UTC, datetime, timedelta
from itertools import pairwise

import pytest
from icalendar import Calendar
from sqlalchemy import select

from app.models import (
    Channel,
    DeliveryLog,
    EventChange,
    JobStatus,
    Membership,
    NotificationJob,
    User,
)


def signup(client, email: str, name: str = "User") -> dict:
    body = {"name": name, "email": email, "password": "secret123"}
    token = client.post("/auth/signup", json=body).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def ayse(client):
    return signup(client, "ayse@uni.edu", "Ayse")


@pytest.fixture
def mehmet(client):
    return signup(client, "mehmet@uni.edu", "Mehmet")


@pytest.fixture
def chess(client, ayse, mehmet) -> dict:
    """Ayse organizes Chess Club; Mehmet is a plain member."""
    group = client.post("/groups", json={"name": "Chess Club"}, headers=ayse).json()
    client.post("/groups/join", json={"passcode": group["passcode"]}, headers=mehmet)
    return group


def iso(hours_from_now: float) -> str:
    when = datetime.now(UTC) + timedelta(hours=hours_from_now)
    return when.replace(microsecond=0).isoformat()


def event_body(start_in_hours: float = 24, hours: float = 2, **overrides) -> dict:
    body = {
        "title": "Practice",
        "location": "Room 204",
        "start_at": iso(start_in_hours),
        "end_at": iso(start_in_hours + hours),
    }
    return body | overrides


def create(client, headers, group_id, **overrides):
    return client.post(
        f"/groups/{group_id}/events", json=event_body(**overrides), headers=headers
    )


@pytest.fixture
def practice(client, ayse, chess) -> dict:
    return create(client, ayse, chess["id"]).json()


def parse(value: str) -> datetime:
    return datetime.fromisoformat(value)


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("post", "/groups/1/events"),
        ("get", "/events"),
        ("get", "/events/1"),
        ("get", "/events/1.ics"),
        ("patch", "/events/1"),
        ("post", "/events/1/cancel"),
    ],
)
def test_event_endpoints_require_token(client, method, path):
    assert client.request(method.upper(), path, json={}).status_code == 401


# ---------------- POST /groups/{id}/events ----------------


def test_create_returns_201_on_time_with_uid(client, ayse, chess):
    response = create(client, ayse, chess["id"], description="Bring boards")

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "ON_TIME"
    assert body["sequence"] == 0
    assert body["uid"].endswith("@eventtracker")
    assert body["group_name"] == "Chess Club"
    assert body["description"] == "Bring boards"
    assert body["can_edit"] is True
    assert body["members_to_notify"] == 2
    assert body["latest_change"] is None
    assert body["history"] == []


def test_times_come_back_in_utc_with_zone(client, ayse, chess):
    local = datetime.now(UTC).astimezone() + timedelta(days=1)
    start = local.replace(microsecond=0)
    body = event_body() | {
        "start_at": start.isoformat(),
        "end_at": (start + timedelta(hours=1)).isoformat(),
    }

    created = client.post(f"/groups/{chess['id']}/events", json=body, headers=ayse).json()

    assert created["start_at"].endswith("Z")
    assert parse(created["start_at"]) == start


def test_member_gets_403(client, mehmet, chess):
    response = create(client, mehmet, chess["id"])

    assert response.status_code == 403
    assert response.json() == {"detail": "Only organizers can do this"}


def test_non_member_gets_404(client, chess):
    zeynep = signup(client, "zeynep@uni.edu")
    assert create(client, zeynep, chess["id"]).status_code == 404


def test_end_before_start_is_422(client, ayse, chess):
    assert create(client, ayse, chess["id"], hours=-1).status_code == 422


def test_event_already_over_is_422(client, ayse, chess):
    response = create(client, ayse, chess["id"], start_in_hours=-5, hours=1)

    assert response.status_code == 422
    assert response.json() == {"detail": "The event would already be over"}


@pytest.mark.parametrize("field", ["title", "location", "start_at", "end_at"])
def test_missing_field_is_422(client, ayse, chess, field):
    body = event_body()
    del body[field]
    response = client.post(f"/groups/{chess['id']}/events", json=body, headers=ayse)
    assert response.status_code == 422


def test_blank_title_is_422(client, ayse, chess):
    assert create(client, ayse, chess["id"], title="   ").status_code == 422


# ---------------- GET /events ----------------


def test_my_events_sorted_with_group_name(client, ayse, mehmet, chess):
    create(client, ayse, chess["id"], start_in_hours=48, title="Later")
    create(client, ayse, chess["id"], start_in_hours=3, title="Soon")

    response = client.get("/events", headers=mehmet)

    assert response.status_code == 200
    body = response.json()
    assert [e["title"] for e in body] == ["Soon", "Later"]
    assert {e["group_name"] for e in body} == {"Chess Club"}
    assert all(e["can_edit"] is False and e["members_to_notify"] is None for e in body)


def test_default_period_is_one_week(client, ayse, chess):
    create(client, ayse, chess["id"], start_in_hours=24 * 10, title="In 10 days")

    assert client.get("/events", headers=ayse).json() == []
    two_weeks = client.get("/events?period=2weeks", headers=ayse).json()
    assert [e["title"] for e in two_weeks] == ["In 10 days"]


def test_period_all_has_no_end(client, ayse, chess):
    create(client, ayse, chess["id"], start_in_hours=24 * 100, title="In 100 days")

    assert client.get("/events?period=month", headers=ayse).json() == []
    everything = client.get("/events?period=all", headers=ayse).json()
    assert [e["title"] for e in everything] == ["In 100 days"]


def test_unknown_period_is_422(client, ayse):
    assert client.get("/events?period=year", headers=ayse).status_code == 422


def test_group_filter(client, ayse, chess, practice):
    hiking = client.post("/groups", json={"name": "Hiking"}, headers=ayse).json()
    create(client, ayse, hiking["id"], title="Hike")

    only_hiking = client.get(f"/events?group_id={hiking['id']}", headers=ayse).json()
    assert [e["title"] for e in only_hiking] == ["Hike"]


def test_group_filter_for_other_group_is_404(client, chess):
    zeynep = signup(client, "zeynep@uni.edu")
    assert client.get(f"/events?group_id={chess['id']}", headers=zeynep).status_code == 404


def test_left_group_events_disappear(client, db, mehmet, practice):
    user = db.query(User).filter_by(email="mehmet@uni.edu").one()
    db.delete(db.query(Membership).filter_by(user=user).one())
    db.commit()

    assert client.get("/events", headers=mehmet).json() == []


def test_list_shows_latest_change(client, ayse, mehmet, practice):
    client.patch(
        f"/events/{practice['id']}",
        json={"location": "Library", "reason": "Room 204 is closed"},
        headers=ayse,
    )

    [event] = client.get("/events", headers=mehmet).json()
    change = event["latest_change"]
    assert event["status"] == "MOVED"
    assert change["old_values"]["location"] == "Room 204"
    assert change["new_values"]["location"] == "Library"
    assert change["reason"] == "Room 204 is closed"
    assert change["changed_by"] == "Ayse"


def test_a_later_title_edit_does_not_hide_the_move(client, ayse, mehmet, practice):
    url = f"/events/{practice['id']}"
    client.patch(url, json={"location": "Library", "reason": "Flood"}, headers=ayse)
    client.patch(url, json={"title": "Blitz"}, headers=ayse)

    [event] = client.get("/events", headers=mehmet).json()

    assert event["latest_change"]["old_values"]["location"] == "Room 204"
    assert event["latest_change"]["reason"] == "Flood"


# ---------------- GET /events/{id} ----------------


def test_history_shows_both_times_of_each_change(client, ayse, mehmet, practice):
    url = f"/events/{practice['id']}"
    start, new_start = parse(practice["start_at"]), parse(iso(25))
    end, new_end = parse(practice["end_at"]), parse(iso(28))
    client.patch(url, json={"start_at": new_start.isoformat()}, headers=ayse)
    client.patch(url, json={"location": "Library"}, headers=ayse)
    client.patch(url, json={"end_at": new_end.isoformat()}, headers=ayse)

    first, second, third = client.get(url, headers=mehmet).json()["history"]

    def times(values):
        return [parse(values[name]).replace(tzinfo=UTC) for name in ("start_at", "end_at")]

    assert times(first["old_values"]) == [start, end]
    assert times(first["new_values"]) == [new_start, end]
    assert "start_at" not in second["new_values"]
    assert times(third["old_values"]) == [new_start, end]
    assert times(third["new_values"]) == [new_start, new_end]


def test_member_reads_event_with_history(client, ayse, mehmet, practice):
    client.patch(f"/events/{practice['id']}", json={"title": "A"}, headers=ayse)
    client.patch(f"/events/{practice['id']}", json={"title": "B"}, headers=ayse)

    body = client.get(f"/events/{practice['id']}", headers=mehmet).json()

    assert [c["new_values"]["title"] for c in body["history"]] == ["A", "B"]
    assert body["latest_change"]["new_values"]["title"] == "B"
    assert body["sequence"] == 2


def test_non_member_cannot_read_event(client, practice):
    zeynep = signup(client, "zeynep@uni.edu")
    response = client.get(f"/events/{practice['id']}", headers=zeynep)

    assert response.status_code == 404
    assert response.json() == {"detail": "Event not found"}


# ---------------- GET /events/{id}.ics ----------------


def test_member_downloads_calendar_file(client, mehmet, practice):
    response = client.get(f"/events/{practice['id']}.ics", headers=mehmet)

    assert response.status_code == 200
    assert response.headers["content-type"] == "text/calendar; charset=utf-8; method=REQUEST"
    assert (
        response.headers["content-disposition"]
        == f'attachment; filename="event-{practice["id"]}.ics"'
    )
    calendar = Calendar.from_ical(response.content)
    [entry] = calendar.events
    assert calendar["METHOD"] == "REQUEST"
    assert entry["UID"] == practice["uid"]
    assert entry.start == parse(practice["start_at"])


def test_canceled_event_downloads_as_cancel(client, ayse, mehmet, practice):
    client.post(f"/events/{practice['id']}/cancel", headers=ayse)

    response = client.get(f"/events/{practice['id']}.ics", headers=mehmet)

    assert response.status_code == 200
    assert "method=CANCEL" in response.headers["content-type"]
    calendar = Calendar.from_ical(response.content)
    [entry] = calendar.events
    assert calendar["METHOD"] == "CANCEL"
    assert entry["UID"] == practice["uid"]
    assert entry["SEQUENCE"] == 1


def test_non_member_cannot_download_calendar_file(client, practice):
    zeynep = signup(client, "zeynep@uni.edu")
    response = client.get(f"/events/{practice['id']}.ics", headers=zeynep)

    assert response.status_code == 404
    assert response.json() == {"detail": "Event not found"}


# ---------------- PATCH /events/{id} ----------------


def test_time_change_suggests_delayed(client, ayse, practice):
    new_start = parse(practice["start_at"]) + timedelta(minutes=30)
    new_end = parse(practice["end_at"]) + timedelta(minutes=30)

    response = client.patch(
        f"/events/{practice['id']}",
        json={"start_at": new_start.isoformat(), "end_at": new_end.isoformat()},
        headers=ayse,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "DELAYED"
    assert body["sequence"] == 1
    assert parse(body["start_at"]) == new_start


def test_organizer_overrides_status(client, ayse, practice):
    response = client.patch(
        f"/events/{practice['id']}",
        json={"location": "Library", "status": "ON_TIME"},
        headers=ayse,
    )
    assert response.json()["status"] == "ON_TIME"


def test_description_can_be_cleared(client, ayse, chess):
    event = create(client, ayse, chess["id"], description="Bring boards").json()

    body = client.patch(
        f"/events/{event['id']}", json={"description": None}, headers=ayse
    ).json()

    assert body["description"] is None


@pytest.mark.parametrize("field", ["title", "location", "start_at", "end_at"])
def test_required_field_cannot_be_cleared(client, ayse, practice, field):
    response = client.patch(f"/events/{practice['id']}", json={field: None}, headers=ayse)
    assert response.status_code == 422


def test_reason_longer_than_200_is_422(client, ayse, practice):
    response = client.patch(
        f"/events/{practice['id']}", json={"title": "x", "reason": "a" * 201}, headers=ayse
    )
    assert response.status_code == 422


def test_patch_cannot_cancel(client, ayse, practice):
    response = client.patch(
        f"/events/{practice['id']}", json={"status": "CANCELED"}, headers=ayse
    )
    assert response.status_code == 422


def test_member_cannot_edit(client, mehmet, practice):
    response = client.patch(f"/events/{practice['id']}", json={"title": "x"}, headers=mehmet)
    assert response.status_code == 403


def test_bad_new_end_is_422(client, ayse, practice):
    response = client.patch(
        f"/events/{practice['id']}", json={"end_at": practice["start_at"]}, headers=ayse
    )
    assert response.status_code == 422


# ---------------- POST /events/{id}/cancel ----------------


def test_cancel_keeps_event_in_list(client, ayse, mehmet, practice):
    response = client.post(
        f"/events/{practice['id']}/cancel", json={"reason": "Rain"}, headers=ayse
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "CANCELED"
    assert body["can_edit"] is False
    assert body["latest_change"]["reason"] == "Rain"
    [listed] = client.get("/events", headers=mehmet).json()
    assert listed["status"] == "CANCELED"


def test_cancel_without_body(client, ayse, practice):
    response = client.post(f"/events/{practice['id']}/cancel", headers=ayse)
    assert response.json()["latest_change"]["reason"] is None


def test_canceled_event_cannot_change(client, ayse, practice):
    client.post(f"/events/{practice['id']}/cancel", headers=ayse)

    again = client.post(f"/events/{practice['id']}/cancel", headers=ayse)
    edit = client.patch(f"/events/{practice['id']}", json={"title": "x"}, headers=ayse)

    assert again.status_code == edit.status_code == 409
    assert again.json() == {"detail": "This event was canceled"}


def test_member_cannot_cancel(client, mehmet, practice):
    assert client.post(f"/events/{practice['id']}/cancel", headers=mehmet).status_code == 403


# ---------------- weekly series (FR-17) ----------------


def create_weekly(client, headers, group_id, weeks: int):
    first_day = (datetime.now(UTC) + timedelta(hours=24 + 3)).date()  # local date
    until = (first_day + timedelta(weeks=weeks)).isoformat()
    return create(client, headers, group_id, repeat_weekly_until=until)


def test_weekly_event_lists_every_occurrence(client, ayse, mehmet, chess):
    response = create_weekly(client, ayse, chess["id"], weeks=3)

    assert response.status_code == 201
    series_id = response.json()["series_id"]
    assert series_id is not None
    listed = client.get("/events?period=month", headers=mehmet).json()
    assert [e["series_id"] for e in listed] == [series_id] * 4
    starts = [parse(e["start_at"]) for e in listed]
    assert {b - a for a, b in pairwise(starts)} == {timedelta(weeks=1)}


def test_single_event_has_no_series(client, practice):
    assert practice["series_id"] is None


def test_more_than_16_weeks_is_422(client, ayse, chess):
    response = create_weekly(client, ayse, chess["id"], weeks=16)

    assert response.status_code == 422
    assert "at most 16" in response.json()["detail"]


def test_edit_all_future_over_http(client, ayse, mehmet, chess):
    first = create_weekly(client, ayse, chess["id"], weeks=2).json()
    listed = client.get("/events?period=month", headers=ayse).json()
    second_id = listed[1]["id"]

    response = client.patch(
        f"/events/{second_id}",
        json={"location": "Hall A", "scope": "THIS_AND_FUTURE"},
        headers=ayse,
    )

    assert response.status_code == 200
    locations = [e["location"] for e in client.get("/events?period=month", headers=mehmet).json()]
    assert locations == ["Room 204", "Hall A", "Hall A"]
    assert client.get(f"/events/{first['id']}", headers=ayse).json()["history"] == []


def test_cancel_all_future_over_http(client, ayse, chess):
    first = create_weekly(client, ayse, chess["id"], weeks=2).json()

    response = client.post(
        f"/events/{first['id']}/cancel", json={"scope": "THIS_AND_FUTURE"}, headers=ayse
    )

    assert response.status_code == 200
    statuses = {e["status"] for e in client.get("/events?period=month", headers=ayse).json()}
    assert statuses == {"CANCELED"}


def test_all_future_on_single_event_is_422(client, ayse, practice):
    response = client.patch(
        f"/events/{practice['id']}",
        json={"title": "x", "scope": "THIS_AND_FUTURE"},
        headers=ayse,
    )
    assert response.status_code == 422


def test_unknown_scope_is_422(client, ayse, practice):
    response = client.patch(
        f"/events/{practice['id']}", json={"title": "x", "scope": "ALL"}, headers=ayse
    )
    assert response.status_code == 422


# ---------------- Group .ics & calendar sync ----------------


def test_download_group_ics_includes_all_upcoming_events(client, ayse, mehmet, chess):
    create(client, ayse, chess["id"], title="Meeting 1", start_in_hours=10)
    create(client, ayse, chess["id"], title="Meeting 2", start_in_hours=24 * 45)

    res = client.get(f"/groups/{chess['id']}/events.ics", headers=mehmet)

    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/calendar")
    assert f'filename="group-{chess["id"]}.ics"' in res.headers["content-disposition"]
    calendar = Calendar.from_ical(res.content)
    assert calendar["METHOD"] == "PUBLISH"
    assert calendar["X-WR-CALNAME"] == "Chess Club"
    assert [str(e["SUMMARY"]) for e in calendar.events] == ["Meeting 1", "Meeting 2"]


def test_download_group_ics_returns_404_for_non_member(client, chess):
    outsider = signup(client, "outsider@uni.edu", "Outsider")
    assert client.get(f"/groups/{chess['id']}/events.ics", headers=outsider).status_code == 404
    assert client.get(f"/groups/{chess['id']}/events.ics").status_code == 401


def test_calendar_sync_toggle_enqueues_email_ics_for_new_events(client, db, ayse, mehmet, chess):
    # Off by default -> creating an event queues no email jobs.
    groups_before = client.get("/groups", headers=mehmet).json()
    assert groups_before[0]["calendar_sync"] is False
    create(client, ayse, chess["id"], title="Before Sync", start_in_hours=12)
    assert list(db.scalars(select(NotificationJob))) == []

    # Turn calendar sync ON for Mehmet.
    toggle_on = client.patch(
        f"/groups/{chess['id']}/membership", json={"calendar_sync": True}, headers=mehmet
    )
    assert toggle_on.status_code == 200
    assert toggle_on.json()["calendar_sync"] is True
    assert toggle_on.json()["muted"] is False

    # Creating a new event queues an EMAIL NotificationJob (change_id=None) for Mehmet only.
    created = create(client, ayse, chess["id"], title="After Sync", start_in_hours=24).json()
    jobs = list(db.scalars(select(NotificationJob)))
    assert len(jobs) == 1
    assert jobs[0].event_id == created["id"]
    assert jobs[0].change_id is None
    assert jobs[0].channel == Channel.EMAIL
    assert jobs[0].status == JobStatus.PENDING

    # Muting the group stops new-event calendar sync emails too.
    client.patch(f"/groups/{chess['id']}/membership", json={"muted": True}, headers=mehmet)
    create(client, ayse, chess["id"], title="While Muted", start_in_hours=36)
    assert len(list(db.scalars(select(NotificationJob)))) == 1

    # Unmuting and turning calendar sync OFF stops new-event emails.
    client.patch(
        f"/groups/{chess['id']}/membership",
        json={"muted": False, "calendar_sync": False},
        headers=mehmet,
    )
    create(client, ayse, chess["id"], title="After Sync Off", start_in_hours=48)
    assert len(list(db.scalars(select(NotificationJob)))) == 1


def test_empty_membership_patch_is_422(client, mehmet, chess):
    res = client.patch(f"/groups/{chess['id']}/membership", json={}, headers=mehmet)
    assert res.status_code == 422


# ---------------- notification jobs (issue #21) ----------------


def recipients(db) -> list[int]:
    return sorted(db.scalars(select(NotificationJob.recipient_id)))


def user_id(client, headers) -> int:
    return client.get("/auth/me", headers=headers).json()["id"]


def test_change_queues_jobs_and_keeps_the_response(client, db, ayse, mehmet, practice):
    response = client.patch(
        f"/events/{practice['id']}", json={"location": "Hall A"}, headers=ayse
    )

    assert response.status_code == 200
    assert response.json().keys() == practice.keys()
    assert response.json()["members_to_notify"] == 2
    assert recipients(db) == [user_id(client, ayse), user_id(client, mehmet)]


def test_deleted_account_takes_its_queued_jobs_along(client, db, ayse, mehmet, practice):
    client.post(f"/events/{practice['id']}/cancel", headers=ayse)
    for job in db.scalars(select(NotificationJob)):
        job.logs.append(DeliveryLog(attempt_no=1, success=False))
    db.commit()

    assert client.delete("/auth/me", headers=mehmet).status_code == 204

    # SQLite gives Mehmet's id to the next new user, who must not get his alert.
    signup(client, "zeynep@uni.edu")
    assert recipients(db) == [user_id(client, ayse)]
    assert db.query(DeliveryLog).count() == 1


def test_history_outlives_the_organizer_who_changed_it(client, db, ayse, mehmet, chess, practice):
    client.patch(f"/events/{practice['id']}", json={"location": "Hall A"}, headers=ayse)
    client.patch(
        f"/groups/{chess['id']}/members/{user_id(client, mehmet)}",
        json={"role": "ORGANIZER"},
        headers=ayse,
    )

    assert client.delete("/auth/me", headers=ayse).status_code == 204

    assert db.scalars(select(EventChange.changed_by_id)).all() == [None]
    assert recipients(db) == [user_id(client, mehmet)]


def test_group_deleted_with_its_only_member_takes_its_jobs_along(client, db):
    zeynep = signup(client, "zeynep@uni.edu")
    group = client.post("/groups", json={"name": "Solo"}, headers=zeynep).json()
    event = create(client, zeynep, group["id"]).json()
    client.patch(f"/events/{event['id']}", json={"location": "Hall A"}, headers=zeynep)
    assert len(recipients(db)) == 1

    assert client.delete("/auth/me", headers=zeynep).status_code == 204

    assert recipients(db) == []
    assert db.query(EventChange).count() == 0


# ---------------- values that are too large to work with --------------------


@pytest.mark.parametrize(
    "dates",
    [
        {"start_at": "0001-01-01T00:00:00+03:00"},
        {"end_at": "9999-12-31T23:00:00-05:00"},
        {"repeat_weekly_until": "9999-12-31"},
    ],
)
def test_impossible_dates_are_422(client, ayse, chess, dates):
    response = client.post(
        f"/groups/{chess['id']}/events", json=event_body(**dates), headers=ayse
    )
    assert response.status_code == 422
    assert "between 2000 and 2100" in response.text


def test_ids_that_do_not_fit_in_the_database_are_422(client, ayse):
    for path in ("/events/{}", "/events/{}.ics", "/events?group_id={}", "/groups/{}"):
        assert client.get(path.format(10**20), headers=ayse).status_code == 422
