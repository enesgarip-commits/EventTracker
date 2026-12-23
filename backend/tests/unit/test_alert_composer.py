"""Unit tests for AlertComposer (US-13, US-14; FR-22 to FR-24): save a real
change, compose its alert, then read what the member receives."""

import re
from datetime import datetime, timedelta

import pytest
from icalendar import Calendar

from app.models import ChangeScope, Channel, EventStatus, User
from app.security import RateLimiter
from app.services.alert_composer import AlertComposer
from app.services.event_service import EventDraft, EventService
from app.services.group_service import GroupService
from app.services.ics_builder import IcsBuilder

NOW = datetime(2026, 12, 16, 9, 0)
START = datetime(2026, 12, 17, 9, 0)  # UTC; 12:00 in Turkey
WEEK = timedelta(weeks=1)
SERIES = ChangeScope.THIS_AND_FUTURE


@pytest.fixture
def events(db):
    return EventService(db, clock=lambda: NOW)


@pytest.fixture
def ayse(db):
    user = User(name="Ayse", email="ayse@uni.edu", password_hash="x")
    db.add(user)
    db.commit()
    return user


@pytest.fixture
def mehmet(db):
    user = User(name="Mehmet", email="mehmet@uni.edu", password_hash="x")
    user.opt_in_sms("+905551112233")
    db.add(user)
    db.commit()
    return user


@pytest.fixture
def chess(db, ayse):
    return GroupService(db, RateLimiter(db)).create(ayse, "Chess Club").group


@pytest.fixture
def practice(events, ayse, chess):
    return create(events, ayse, chess)


@pytest.fixture
def weekly(events, ayse, chess):
    """Four weekly occurrences."""
    until = (START + 3 * WEEK).date()
    return create(events, ayse, chess, repeat_weekly_until=until).series.occurrences


def create(events, user, group, title="Practice", start=START, **overrides):
    draft = EventDraft(title, "Room 204", start, start + timedelta(hours=2), **overrides)
    return events.create(user, group.id, draft)


def compose(event, recipient, channel=Channel.EMAIL, now=NOW):
    """The alert about the event's latest change."""
    composer = AlertComposer(
        IcsBuilder("alerts@club.example"), "http://192.168.1.20:5173/", clock=lambda: now
    )
    return composer.compose(event, event.history[-1], recipient, channel)


def invites(message) -> list[tuple]:
    """(UID, METHOD, start) of every attached calendar file."""
    found = []
    for data in message.ics:
        calendar = Calendar.from_ical(data)
        [entry] = calendar.events
        found.append((entry["UID"], calendar["METHOD"], entry.start.replace(tzinfo=None)))
    return found


# ---- email -----------------------------------------------------------------


def test_moved_email_shows_old_and_new_values(events, ayse, mehmet, practice):
    events.edit(ayse, practice.id, {"location": "Room 101"}, reason="Projector is broken")

    message = compose(practice, mehmet)

    assert message.to == "mehmet@uni.edu"
    assert message.subject == "Moved: Practice (Room 101)"
    assert message.text.splitlines() == [
        "Moved: Practice",
        "",
        "Group: Chess Club",
        "Starts: Thu 17 Dec 2026, 12:00",
        "Location: Room 101 (was Room 204)",
        "Status: Moved (was On Time)",
        "Reason: Projector is broken",
        "Changed by: Ayse",
        "",
        "Open the attached calendar file to update your calendar.",
        "Times are in Turkey time (UTC+3).",
        "",
        f"See the event: http://192.168.1.20:5173/events/{practice.id}",
    ]
    assert re.search(r"<s [^>]*>Room 204</s>.*<strong>Room 101</strong>", message.html)
    for expected in ("Projector is broken", "Ayse", "Chess Club"):
        assert expected in message.html
    assert f'href="http://192.168.1.20:5173/events/{practice.id}"' in message.html


def test_only_changed_fields_are_shown(events, ayse, mehmet, practice):
    events.edit(ayse, practice.id, {"end_at": START + timedelta(hours=3)})

    message = compose(practice, mehmet)

    assert message.subject == "Delayed: Practice (until Thu 17 Dec 2026, 15:00)"
    assert "Ends: Thu 17 Dec 2026, 15:00 (was Thu 17 Dec 2026, 14:00)" in message.text
    for label in ("Location", "Title", "Description", "Reason"):
        assert f"{label}:" not in message.text
        assert label not in message.html


def test_times_cross_midnight_in_turkey(events, ayse, mehmet, chess):
    """20:30 UTC on New Year's Eve is still 2026 in Turkey; 21:30 UTC is 2027."""
    event = create(events, ayse, chess, start=datetime(2026, 12, 31, 20, 30))
    later = datetime(2026, 12, 31, 21, 30)
    events.edit(ayse, event.id, {"start_at": later, "end_at": later + timedelta(hours=2)})

    message = compose(event, mehmet)

    assert message.subject == "Delayed: Practice (Fri 1 Jan 2027, 00:30)"
    assert "Starts: Fri 1 Jan 2027, 00:30 (was Thu 31 Dec 2026, 23:30)" in message.text


def test_second_move_is_still_called_moved(events, ayse, mehmet, practice):
    events.edit(ayse, practice.id, {"location": "Room 101"})
    events.edit(ayse, practice.id, {"location": "Room 5"})

    message = compose(practice, mehmet)

    assert message.subject == "Moved: Practice (Room 5)"
    assert "Location: Room 5 (was Room 101)" in message.text
    assert "Status" not in message.text


def test_change_that_stays_on_time_is_called_updated(events, ayse, mehmet, practice):
    events.edit(ayse, practice.id, {"location": "Room 5"}, status=EventStatus.ON_TIME)

    assert compose(practice, mehmet).subject == "Updated: Practice (Room 5)"


def test_deleted_organizer_is_left_out(db, events, ayse, mehmet, practice):
    events.edit(ayse, practice.id, {"location": "Room 101"})
    practice.history[-1].changed_by = None  # what the database does

    assert "Changed by" not in compose(practice, mehmet).text


def test_removed_description_is_shown_as_none(events, ayse, mehmet, chess):
    event = create(events, ayse, chess, description="Bring a board")
    events.edit(ayse, event.id, {"description": None, "location": "Room 5"})

    assert "Description: (none) (was Bring a board)" in compose(event, mehmet).text


def test_user_values_are_escaped_in_html(db, events, ayse, mehmet, chess):
    attack = "<img src=x onerror=alert(1)>"
    ayse.name = chess.name = attack
    event = create(events, ayse, chess, title=attack, description=attack)
    changes = {"title": attack + "!", "location": attack, "description": attack + "!"}
    events.edit(ayse, event.id, changes, reason=attack)
    events.edit(ayse, event.id, {"location": "Room 5"}, reason=attack)

    for change in event.history:
        html = AlertComposer(IcsBuilder("a@b.example"), "http://x").compose(
            event, change, mehmet, Channel.EMAIL
        ).html
        assert "<img" not in html
        assert "&lt;img src=x onerror=alert(1)&gt;" in html


def test_subject_is_one_short_line(events, ayse, mehmet, chess):
    title = "Practice\r\nBcc: all@uni.edu " + "x" * 160
    event = create(events, ayse, chess, title=title)
    events.edit(ayse, event.id, {"location": "Hall\nB " + "y" * 150})

    subject = compose(event, mehmet).subject

    assert subject.startswith("Moved: Practice Bcc: all@uni.edu xxx")
    assert len(subject) <= 78
    assert len(subject.splitlines()) == 1


# ---- calendar files --------------------------------------------------------


def test_edit_attaches_an_updated_invite(events, ayse, mehmet, practice):
    start = START + timedelta(hours=3)
    events.edit(ayse, practice.id, {"start_at": start, "end_at": start + timedelta(hours=2)})

    message = compose(practice, mehmet)

    assert invites(message) == [(practice.uid, "REQUEST", start)]
    [entry] = Calendar.from_ical(message.ics[0]).events
    assert entry["ATTENDEE"] == "mailto:mehmet@uni.edu"
    assert entry["SEQUENCE"] == 1


def test_cancel_attaches_a_cancellation(events, ayse, mehmet, practice):
    events.cancel(ayse, practice.id, "Teacher is ill")

    message = compose(practice, mehmet)

    assert message.subject == "Canceled: Practice (Thu 17 Dec 2026, 12:00)"
    assert "Status: Canceled (was On Time)" in message.text
    assert "Reason: Teacher is ill" in message.text
    assert invites(message) == [(practice.uid, "CANCEL", START)]


def test_edit_of_an_event_canceled_meanwhile_cancels_it(events, ayse, mehmet, practice):
    """The file shows the event as it is now, also when an old alert is late."""
    events.edit(ayse, practice.id, {"location": "Room 101"})
    events.cancel(ayse, practice.id)
    composer = AlertComposer(IcsBuilder("a@b.example"), "http://x")

    message = composer.compose(practice, practice.history[0], mehmet, Channel.EMAIL)

    assert invites(message) == [(practice.uid, "CANCEL", START)]


def test_series_edit_attaches_every_later_open_event(events, ayse, mehmet, weekly):
    _, second, third, fourth = weekly
    events.cancel(ayse, third.id)
    hour = timedelta(hours=1)
    changes = {"start_at": second.start_at + hour, "end_at": second.end_at + hour}
    events.edit(ayse, second.id, changes, scope=SERIES)

    message = compose(second, mehmet)

    assert message.subject == "Delayed: Practice (all from Thu 24 Dec 2026, 13:00)"
    assert "This event and all later events in the weekly series changed." in message.text
    assert "all later events in the weekly series changed." in message.html
    assert "Open the 2 attached calendar files" in message.text
    assert invites(message) == [
        (second.uid, "REQUEST", START + WEEK + hour),
        (fourth.uid, "REQUEST", START + 3 * WEEK + hour),
    ]


def test_series_cancel_attaches_every_later_cancellation(events, ayse, mehmet, weekly):
    events.cancel(ayse, weekly[1].id, scope=SERIES)

    message = compose(weekly[1], mehmet)

    assert "all later events in the weekly series were canceled." in message.text
    assert invites(message) == [
        (event.uid, "CANCEL", START + week * WEEK) for week, event in enumerate(weekly) if week > 0
    ]


def test_ended_events_of_a_series_are_left_out(events, ayse, mehmet, weekly):
    """A retry can be late."""
    events.edit(ayse, weekly[0].id, {"location": "Room 101"}, scope=SERIES)

    message = compose(weekly[0], mehmet, now=START + WEEK)

    assert [uid for uid, _, _ in invites(message)] == [event.uid for event in weekly[1:]]


def test_longest_series_fits_in_one_email(events, ayse, mehmet, chess):
    until = (START + 15 * WEEK).date()
    event = create(events, ayse, chess, repeat_weekly_until=until)
    events.cancel(ayse, event.id, scope=SERIES)

    assert len({uid for uid, _, _ in invites(compose(event, mehmet))}) == 16


def test_one_event_of_a_series_attaches_one_file(events, ayse, mehmet, weekly):
    events.edit(ayse, weekly[1].id, {"location": "Room 101"})

    message = compose(weekly[1], mehmet)

    assert [uid for uid, _, _ in invites(message)] == [weekly[1].uid]
    assert "later events" not in message.text


# ---- SMS (US-14) -----------------------------------------------------------


def test_sms_is_one_short_text(events, ayse, mehmet, practice):
    start = START + timedelta(hours=3)
    changes = {"start_at": start, "end_at": start + timedelta(hours=2), "location": "Room 101"}
    events.edit(ayse, practice.id, changes)

    message = compose(practice, mehmet, Channel.SMS)

    assert message.to == "+905551112233"
    assert message.text == (
        "Moved: Practice (Thu 17 Dec 2026, 15:00, Room 101)\n"
        f"http://192.168.1.20:5173/events/{practice.id}"
    )
    assert message.html is None
    assert message.ics == ()


def test_series_sms_says_that_later_events_changed_too(events, ayse, mehmet, weekly):
    events.cancel(ayse, weekly[0].id, scope=SERIES)

    text = compose(weekly[0], mehmet, Channel.SMS).text

    assert text.startswith("Canceled: Practice (all from Thu 17 Dec 2026, 12:00)\n")


def test_long_sms_is_cut_but_keeps_the_link(events, ayse, mehmet, chess):
    event = create(events, ayse, chess, title="T" * 200)
    events.edit(ayse, event.id, {"location": "L" * 200})

    text, link = compose(event, mehmet, Channel.SMS).text.split("\n")

    assert len(text) == 160
    assert "LLL" in text
    assert link.endswith(f"/events/{event.id}")


# ---- New-event calendar sync emails (change=None) --------------------------


def test_new_event_email_has_details_link_and_ics_attachment(practice, mehmet):
    composer = AlertComposer(IcsBuilder("alerts@uni.edu"), "http://192.168.1.20:5173", lambda: NOW)

    message = composer.compose(practice, None, mehmet, Channel.EMAIL)

    assert message.to == "mehmet@uni.edu"
    assert message.subject.startswith("New event: Practice")
    assert "Chess Club" in message.text
    assert "Room 204" in message.text
    assert f"http://192.168.1.20:5173/events/{practice.id}" in message.text
    assert message.html is not None
    assert invites(message) == [(practice.uid, "REQUEST", practice.start_at)]
    entry = Calendar.from_ical(message.ics[0]).events[0]
    assert entry["ATTENDEE"] == "mailto:mehmet@uni.edu"


def test_new_weekly_series_email_leaves_out_canceled_weeks(events, ayse, weekly, mehmet):
    events.cancel(ayse, weekly[0].id)
    composer = AlertComposer(IcsBuilder("alerts@uni.edu"), "http://192.168.1.20:5173", lambda: NOW)

    message = composer.compose(weekly[0], None, mehmet, Channel.EMAIL)

    assert [uid for uid, _, _ in invites(message)] == [e.uid for e in weekly[1:]]
    assert f"/events/{weekly[1].id}" in message.text


def test_new_weekly_series_email_attaches_all_occurrences(weekly, mehmet):
    composer = AlertComposer(IcsBuilder("alerts@uni.edu"), "http://192.168.1.20:5173", lambda: NOW)

    message = composer.compose(weekly[0], None, mehmet, Channel.EMAIL)

    assert "weekly series" in message.text
    assert [uid for uid, _, _ in invites(message)] == [e.uid for e in weekly]
    assert all(method == "REQUEST" for _, method, _ in invites(message))
