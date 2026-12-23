"""IcsBuilder: calendar files for "Add to calendar" and alert emails.

Realises FR-21, FR-23 and the "Stable calendar identity" rule of SDD 2.1:
every version of an event has the same UID and a higher SEQUENCE, so a
calendar app updates the entry it already has instead of adding a second one.
"""

import enum
from datetime import UTC

from icalendar import STATUS, Calendar, vCalAddress
from icalendar import Event as CalendarEvent

from app.models import Event, User


class CalendarMethod(str, enum.Enum):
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
        canceled = method == CalendarMethod.CANCEL
        entry = CalendarEvent.new(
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
        # Not Calendar.new(): it adds a second, random UID to every file.
        calendar = Calendar()
        calendar.add("version", "2.0")
        calendar.add("prodid", "-//EventTracker//EN")
        calendar.add("method", method.value)
        calendar.add_component(entry)
        return calendar.to_ical()
