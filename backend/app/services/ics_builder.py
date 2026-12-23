"""IcsBuilder: calendar files for "Add to calendar" and alert emails.

Realises FR-21, FR-23 and the "Stable calendar identity" rule of SDD 2.1:
every version of an event has the same UID and a higher SEQUENCE, so a
calendar app updates the entry it already has instead of adding a second one.
"""

import enum
from collections.abc import Iterable
from datetime import UTC

from icalendar import STATUS, Calendar, vCalAddress
from icalendar import Event as CalendarEvent

from app.models import Event, EventStatus, User


class CalendarMethod(str, enum.Enum):
    PUBLISH = "PUBLISH"  # standalone calendar download (e.g. group export)
    REQUEST = "REQUEST"  # create or update the entry
    CANCEL = "CANCEL"


class IcsBuilder:
    def __init__(self, mail_from: str):
        self._mail_from = mail_from

    def build(
        self, event: Event, method: CalendarMethod, attendee: User | None = None
    ) -> bytes:
        """The event as an RFC 5545 file. Emails pass the recipient as attendee:
        Gmail and Outlook only show an invite to someone who is invited."""
        calendar = self._new_calendar(method)
        calendar.add_component(self._to_component(event, method, attendee))
        return calendar.to_ical()

    def build_group(self, group_name: str, events: Iterable[Event]) -> bytes:
        """All upcoming events of a group as one RFC 5545 .ics file."""
        calendar = self._new_calendar(CalendarMethod.PUBLISH)
        calendar.add("x-wr-calname", group_name)
        for event in events:
            method = (
                CalendarMethod.CANCEL
                if event.status == EventStatus.CANCELED
                else CalendarMethod.PUBLISH
            )
            calendar.add_component(self._to_component(event, method))
        return calendar.to_ical()

    def _new_calendar(self, method: CalendarMethod) -> Calendar:
        # Not Calendar.new(): it adds a second, random UID to every file.
        calendar = Calendar()
        calendar.add("version", "2.0")
        calendar.add("prodid", "-//EventTracker//EN")
        calendar.add("method", method.value)
        return calendar

    def _to_component(
        self, event: Event, method: CalendarMethod, attendee: User | None = None
    ) -> CalendarEvent:
        canceled = method == CalendarMethod.CANCEL
        return CalendarEvent.new(
            uid=event.uid,
            sequence=event.sequence,
            # The models store UTC without a zone.
            start=event.start_at.replace(tzinfo=UTC),
            end=event.end_at.replace(tzinfo=UTC),
            summary=event.title,
            location=event.location,
            description=event.description,
            status=STATUS.CANCELLED if canceled else STATUS.CONFIRMED,
            organizer=vCalAddress.new(self._mail_from, cn="EventTracker"),
            attendees=[vCalAddress.new(attendee.email, cn=attendee.name)] if attendee else None,
        )
