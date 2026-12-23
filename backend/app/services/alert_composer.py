"""AlertComposer: the text of an alert (US-13, US-14; FR-22 to FR-24)."""

from app.models import Channel, Event, EventChange, User
from app.services.ics_builder import IcsBuilder
from app.services.notifiers import AlertMessage


class AlertComposer:
    def __init__(self, ics: IcsBuilder, app_url: str):
        self._ics = ics
        self._app_url = app_url.rstrip("/")

    def compose(
        self, event: Event, change: EventChange, recipient: User, channel: Channel
    ) -> AlertMessage:
        """The alert about `change` for one member on one channel."""
        to = recipient.phone if channel == Channel.SMS else recipient.email
        link = f"{self._app_url}/events/{event.id}"
        return AlertMessage(
            to=to or "", subject=event.title, text=f"{event.title}: {change.summary()}\n{link}"
        )
