"""AlertComposer: the text of an alert (US-13, US-14; FR-22 to FR-24)."""

from collections.abc import Callable
from datetime import datetime
from html import escape
from typing import NamedTuple

from app.models import (
    ChangeScope,
    Channel,
    Event,
    EventChange,
    EventStatus,
    User,
    utcnow,
)
from app.services.event_service import LOCAL_OFFSET, TIME_FIELDS
from app.services.ics_builder import CalendarMethod, IcsBuilder
from app.services.notifiers import AlertMessage

# The same words as the app shows
STATUS_LABELS = {
    EventStatus.ON_TIME: "On Time",
    EventStatus.DELAYED: "Delayed",
    EventStatus.MOVED: "Moved",
    EventStatus.CANCELED: "Canceled",
}
FIELD_LABELS = {
    "start_at": "Starts",
    "end_at": "Ends",
    "location": "Location",
    "status": "Status",
    "title": "Title",
    "description": "Description",
}
MAX_TITLE = 50  # in subjects and SMS; the email body has the full title
MAX_SUBJECT = 78
MAX_SMS = 160  # without the link


class Row(NamedTuple):
    """One line of the email's table; `old` only for a value that changed."""

    label: str
    value: str
    old: str | None = None


class AlertComposer:
    def __init__(self, ics: IcsBuilder, app_url: str, clock: Callable[[], datetime] = utcnow):
        self._ics = ics
        self._app_url = app_url.rstrip("/")
        self._clock = clock

    def compose(
        self, event: Event, change: EventChange | None, recipient: User, channel: Channel
    ) -> AlertMessage:
        """The alert about `change` (or a new event when `change` is None)
        for one member on one channel."""
        link = f"{self._app_url}/events/{event.id}"
        if change is None:
            return self._compose_new_event(event, recipient, link)
        word = _change_word(event, change)
        headline = f"{word}: {_shorten(event.title, MAX_TITLE)}"
        details = _short_details(event, change)
        full = f"{headline} ({details})" if details else headline
        subject = full if len(full) <= MAX_SUBJECT else headline
        if channel == Channel.SMS:
            text = f"{_shorten(full, MAX_SMS)}\n{link}"
            return AlertMessage(to=recipient.phone or "", subject=subject, text=text)

        files = self._calendar_files(event, change, recipient)
        title = f"{word}: {event.title}"
        rows = _rows(event, change)
        intro = _series_note(change)
        notes = _notes(len(files))
        return AlertMessage(
            to=recipient.email,
            subject=subject,
            text=_as_text(title, intro, rows, notes, link),
            html=_as_html(title, intro, rows, notes, link),
            ics=files,
        )

    def _compose_new_event(self, event: Event, recipient: User, link: str) -> AlertMessage:
        """Calendar-sync email with .ics attachment(s) for a newly created event."""
        headline = f"New event: {_shorten(event.title, MAX_TITLE)}"
        prefix = "weekly from " if event.series is not None else ""
        details = f"{prefix}{_local_time(event.start_at)}, {_one_line(event.location)}"
        full = f"{headline} ({details})"
        subject = full if len(full) <= MAX_SUBJECT else headline

        files = self._new_event_calendar_files(event, recipient)
        title = f"New event: {event.title}"
        rows = _new_event_rows(event)
        intro = (
            "This weekly series was added. The details below are for the first event."
            if event.series is not None
            else None
        )
        notes = _notes(len(files), is_new=True)
        return AlertMessage(
            to=recipient.email,
            subject=subject,
            text=_as_text(title, intro, rows, notes, link),
            html=_as_html(title, intro, rows, notes, link),
            ics=files,
        )

    def _new_event_calendar_files(self, event: Event, recipient: User) -> tuple[bytes, ...]:
        events = [event]
        if event.series is not None:
            now = self._clock()
            events = [
                other for other in event.series.occurrences if other.is_visible(now)
            ] or [event]
        return tuple(
            self._ics.build(item, CalendarMethod.REQUEST, recipient) for item in events
        )

    def _calendar_files(
        self, event: Event, change: EventChange, recipient: User
    ) -> tuple[bytes, ...]:
        """FR-23: one file per event the save changed. A series save sends one
        alert, but every later occurrence changed too and has its own UID."""
        events = [event]
        if change.scope == ChangeScope.THIS_AND_FUTURE and event.series is not None:
            now = self._clock()
            events = [
                other
                for other in event.series.occurrences
                if (other.start_at, other.id) >= (event.start_at, event.id)
                and other.is_visible(now)
                and (other.status == EventStatus.CANCELED) == _is_cancellation(change)
            ]
        return tuple(
            self._ics.build(
                item,
                CalendarMethod.CANCEL
                if item.status == EventStatus.CANCELED
                else CalendarMethod.REQUEST,
                recipient,
            )
            for item in events
        )


def _is_cancellation(change: EventChange) -> bool:
    return change.new_values.get("status") == EventStatus.CANCELED


def _change_word(event: Event, change: EventChange) -> str:
    """The new status, or the current one when the change kept it, for example
    when a moved event moves again."""
    if "status" in change.new_values:
        return STATUS_LABELS[EventStatus(change.new_values["status"])]
    if event.status in (EventStatus.DELAYED, EventStatus.MOVED):
        return STATUS_LABELS[event.status]
    return "Updated"


def _short_details(event: Event, change: EventChange) -> str:
    """The new time and place, for the subject and the SMS."""
    new = change.new_values
    since = "all from " if change.scope == ChangeScope.THIS_AND_FUTURE else ""
    parts = []
    if "start_at" in new:
        parts.append(since + _display("start_at", new["start_at"]))
    elif since or _is_cancellation(change):
        parts.append(since + _local_time(event.start_at))  # which event of a series
    if "end_at" in new and "start_at" not in new:
        parts.append("until " + _display("end_at", new["end_at"]))
    if "location" in new:
        parts.append(_one_line(new["location"]))
    return ", ".join(parts)


def _rows(event: Event, change: EventChange) -> list[Row]:
    rows = [
        Row(label, _display(name, change.new_values[name]), _display(name, change.old_values[name]))
        for name, label in FIELD_LABELS.items()
        if name in change.new_values
    ]
    if "start_at" not in change.new_values:
        # Always there: it tells the weeks of a series apart.
        rows.insert(0, Row(FIELD_LABELS["start_at"], _local_time(event.start_at)))
    rows.insert(0, Row("Group", event.group.name))
    if change.reason:
        rows.append(Row("Reason", change.reason))
    if change.changed_by is not None:
        rows.append(Row("Changed by", change.changed_by.name))
    return rows


def _new_event_rows(event: Event) -> list[Row]:
    rows = [
        Row("Group", event.group.name),
        Row(FIELD_LABELS["start_at"], _local_time(event.start_at)),
        Row(FIELD_LABELS["end_at"], _local_time(event.end_at)),
        Row(FIELD_LABELS["location"], event.location),
    ]
    if event.description:
        rows.append(Row(FIELD_LABELS["description"], event.description))
    return rows


def _series_note(change: EventChange) -> str | None:
    if change.scope != ChangeScope.THIS_AND_FUTURE:
        return None
    verb = "were canceled" if _is_cancellation(change) else "changed"
    return (
        f"This event and all later events in the weekly series {verb}. "
        "The details below are for the first one."
    )


def _notes(file_count: int, *, is_new: bool = False) -> list[str]:
    notes = []
    action = "add this event to" if is_new else "update"
    plural_action = "add them to" if is_new else "update"
    if file_count == 1:
        notes.append(f"Open the attached calendar file to {action} your calendar.")
    elif file_count > 1:
        notes.append(
            f"Open the {file_count} attached calendar files, one for each event, "
            f"to {plural_action} your calendar."
        )
    notes.append("Times are in Turkey time (UTC+3).")
    return notes


def _as_text(
    title: str, intro: str | None, rows: list[Row], notes: list[str], link: str
) -> str:
    lines = [
        f"{row.label}: {row.value}" + (f" (was {row.old})" if row.old else "") for row in rows
    ]
    top = [title, "", intro, ""] if intro else [title, ""]
    return "\n".join([*top, *lines, "", *notes, "", f"See the event: {link}"])


def _as_html(
    title: str, intro: str | None, rows: list[Row], notes: list[str], link: str
) -> str:
    """Inline styles only: mail apps drop style sheets."""
    cells = "".join(
        '<tr><td style="padding:4px 16px 4px 0;color:#475569;vertical-align:top">'
        f'{escape(row.label)}</td><td style="padding:4px 0">'
        + (f'<s style="color:#64748b">{escape(row.old)}</s><br>' if row.old else "")
        + (f"<strong>{escape(row.value)}</strong>" if row.old else escape(row.value))
        + "</td></tr>"
        for row in rows
    )
    paragraphs = "".join(
        f'<p style="margin:0 0 8px;color:#475569;font-size:14px">{escape(note)}</p>'
        for note in notes
    )
    return (
        '<div style="max-width:560px;margin:0 auto;padding:16px;'
        'font-family:Arial,sans-serif;font-size:16px;line-height:1.4;color:#0f172a">'
        f'<h1 style="margin:0 0 12px;font-size:20px">{escape(title)}</h1>'
        + (f'<p style="margin:0 0 12px">{escape(intro)}</p>' if intro else "")
        + f'<table style="border-collapse:collapse;font-size:16px">{cells}</table>'
        f'<p style="margin:20px 0"><a href="{escape(link)}" style="display:inline-block;'
        "padding:10px 18px;border-radius:8px;background:#2563eb;color:#ffffff;"
        f'text-decoration:none">See the event</a></p>{paragraphs}</div>'
    )


def _display(name: str, value: str | None) -> str:
    """A value of EventChange.old_values or new_values, as the member reads it."""
    if name in TIME_FIELDS:
        return _local_time(datetime.fromisoformat(value))
    if name == "status":
        return STATUS_LABELS[EventStatus(value)]
    return value or "(none)"


def _local_time(utc: datetime) -> str:
    """Naive UTC as Turkey time, for example "Thu 17 Dec 2026, 15:00"."""
    local = utc + LOCAL_OFFSET
    return f"{local:%a} {local.day} {local:%b %Y, %H:%M}"


def _one_line(text: str) -> str:
    """Without line breaks, which would add headers to an email."""
    return " ".join(text.split())


def _shorten(text: str, limit: int) -> str:
    text = _one_line(text)
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."
