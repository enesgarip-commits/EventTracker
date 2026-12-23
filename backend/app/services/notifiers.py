"""Notifiers: how an alert leaves the app (SDD CD-3; NFR-10).

The NotificationWorker only knows the Notifier interface. Which notifier
handles each channel is chosen in .env, so SMS can be switched off without
code changes.
"""

import logging
from dataclasses import dataclass
from typing import Protocol

from app.config import Settings
from app.models import Channel

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AlertMessage:
    to: str  # an email address or a phone number
    subject: str
    text: str
    html: str | None = None
    # Calendar files (FR-23). More than one when a save changed several
    # events of a weekly series, because every event has its own UID.
    ics: tuple[bytes, ...] = ()


@dataclass(frozen=True)
class DeliveryResult:
    success: bool
    provider_id: str | None = None
    error: str | None = None


class Notifier(Protocol):
    def send(self, message: AlertMessage) -> DeliveryResult:
        """Hand the message to the provider. A refused message is a result with
        success=False, not an exception."""
        ...


class ConsoleNotifier:
    """Development only: logs the alert instead of sending it."""

    def send(self, message: AlertMessage) -> DeliveryResult:
        logger.info(
            "Alert to %s: %s\n%s\n(%d calendar files)",
            message.to,
            message.subject,
            message.text,
            len(message.ics),
        )
        return DeliveryResult(success=True)


def make_notifiers(settings: Settings) -> dict[Channel, Notifier]:
    """The active notifier of each channel; a channel that is off has none."""
    notifiers: dict[Channel, Notifier] = {}
    if settings.email_notifier == "console":
        notifiers[Channel.EMAIL] = ConsoleNotifier()
    if settings.sms_notifier == "console":
        notifiers[Channel.SMS] = ConsoleNotifier()
    return notifiers
