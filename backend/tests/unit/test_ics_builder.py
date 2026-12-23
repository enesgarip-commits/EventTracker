"""Unit tests for IcsBuilder (FR-21, FR-23): build a file, then read it back."""

from datetime import UTC, datetime, timedelta

import pytest
from icalendar import Calendar

from app.models import Event, EventStatus, User
from app.security import RateLimiter
from app.services.event_service import EventDraft, EventService
from app.services.group_service import GroupService
from app.services.ics_builder import CalendarMethod, IcsBuilder

START = datetime(2026, 12, 17, 9, 0)  # naive UTC, like the database


@pytest.fixture
def builder():
    return IcsBuilder("alerts@eventtracker.example")


def make_event(**overrides) -> Event:
    fields = {
        "uid": "abc@eventtracker",
        "sequence": 0,
        "title": "Practice",
        "location": "Room 204",
        "start_at": START,
        "end_at": START + timedelta(hours=2),
    }
    return Event(**fields | overrides)


def read(data: bytes):
    """The calendar and its only event."""
    calendar = Calendar.from_ical(data)
    [entry] = calendar.events
    return calendar, entry


def test_request_has_the_event_fields(builder):
    event = make_event(sequence=3, description="Bring boards")

    calendar, entry = read(builder.build(event, CalendarMethod.REQUEST))

    assert calendar["METHOD"] == "REQUEST"
    assert entry["STATUS"] == "CONFIRMED"
    assert entry["UID"] == "abc@eventtracker"
    assert entry["SEQUENCE"] == 3
    assert entry["SUMMARY"] == "Practice"
    assert entry["LOCATION"] == "Room 204"
    assert entry["DESCRIPTION"] == "Bring boards"
    assert entry["ORGANIZER"] == "mailto:alerts@eventtracker.example"
    assert "DTSTAMP" in entry


def test_cancel_has_method_and_status(builder):
    calendar, entry = read(builder.build(make_event(sequence=1), CalendarMethod.CANCEL))

    assert calendar["METHOD"] == "CANCEL"
    assert entry["STATUS"] == "CANCELLED"
    assert entry["UID"] == "abc@eventtracker"
    assert entry["SEQUENCE"] == 1


def test_times_are_utc(builder):
    data = builder.build(make_event(), CalendarMethod.REQUEST)

    assert b"DTSTART:20261217T090000Z" in data
    assert b"DTEND:20261217T110000Z" in data
    _, entry = read(data)
    assert entry.start == START.replace(tzinfo=UTC)


def test_edit_keeps_uid_and_raises_sequence(db, builder):
    user = User(name="Ayse", email="ayse@uni.edu", password_hash="x")
    db.add(user)
    db.commit()
    group = GroupService(db, RateLimiter(db)).create(user, "Chess Club").group
    events = EventService(db, lambda: START - timedelta(days=1))
    draft = EventDraft("Practice", "Room 204", START, START + timedelta(hours=2))
    event = events.create(user, group.id, draft)

    _, before = read(builder.build(event, CalendarMethod.REQUEST))
    event = events.edit(user, event.id, {"location": "Room 101"})
    _, after = read(builder.build(event, CalendarMethod.REQUEST))

    assert after["UID"] == before["UID"]
    assert after["SEQUENCE"] > before["SEQUENCE"]
    assert after["LOCATION"] == "Room 101"


def test_special_characters_survive(builder):
    title = "Satranç Kulübü: İğne, şöyle; böyle\\"
    description = "Birinci satır, uzun\nİkinci satır; " + "ğüşıöç" * 30
    event = make_event(title=title, location="Oda 1, Kat 2", description=description)

    _, entry = read(builder.build(event, CalendarMethod.REQUEST))

    assert entry["SUMMARY"] == title
    assert entry["LOCATION"] == "Oda 1, Kat 2"
    assert entry["DESCRIPTION"] == description


def test_text_cannot_add_calendar_lines(builder):
    event = make_event(title="Practice\r\nSTATUS:CANCELLED")

    _, entry = read(builder.build(event, CalendarMethod.REQUEST))

    assert entry["STATUS"] == "CONFIRMED"


def test_attendee_only_when_given(builder):
    member = User(name="Şule, Öz", email="sule@uni.edu", password_hash="x")

    _, invite = read(builder.build(make_event(), CalendarMethod.REQUEST, member))
    _, download = read(builder.build(make_event(), CalendarMethod.REQUEST))

    assert invite["ATTENDEE"] == "mailto:sule@uni.edu"
    assert invite["ATTENDEE"].params["CN"] == "Şule, Öz"
    assert "ATTENDEE" not in download


def test_build_group_contains_all_events_and_calendar_name(builder):
    e1 = make_event(uid="e1@eventtracker", title="Week 1")
    e2 = make_event(
        uid="e2@eventtracker",
        title="Week 2",
        start_at=START + timedelta(days=7),
        end_at=START + timedelta(days=7, hours=2),
        status=EventStatus.CANCELED,
        sequence=1,
    )

    calendar = Calendar.from_ical(builder.build_group("Chess Club", [e1, e2]))

    assert calendar["METHOD"] == "PUBLISH"
    assert calendar["X-WR-CALNAME"] == "Chess Club"
    assert len(calendar.events) == 2
    assert [e["UID"] for e in calendar.events] == ["e1@eventtracker", "e2@eventtracker"]
    assert calendar.events[0]["STATUS"] == "CONFIRMED"
    assert calendar.events[1]["STATUS"] == "CANCELLED"


def test_build_group_handles_empty_event_list(builder):
    calendar = Calendar.from_ical(builder.build_group("Empty Club", []))

    assert calendar["METHOD"] == "PUBLISH"
    assert calendar["X-WR-CALNAME"] == "Empty Club"
    assert calendar.events == []
