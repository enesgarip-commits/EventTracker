"""Notifiers: how an alert leaves the app (SDD CD-3; NFR-10).

The NotificationWorker only knows the Notifier interface. Which notifier
handles each channel is chosen in .env, so SMS can be switched off without
code changes.
"""

import base64
import logging
from dataclasses import dataclass
from typing import Protocol

import httpx
from pydantic import SecretStr

from app.config import Settings
from app.models import Channel

logger = logging.getLogger(__name__)

BREVO_URL = "https://api.brevo.com/v3/smtp/email"
TIMEOUT_SECONDS = 10  # for each step: connecting, sending, waiting for the answer
MAX_ERROR_LENGTH = 200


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


class EmailNotifier:
    """Sends alert emails through Brevo (US-13, FR-22, FR-23).

    One instance serves all worker threads: an httpx.Client can be shared.
    """

    def __init__(
        self, api_key: SecretStr, mail_from: str, transport: httpx.BaseTransport | None = None
    ):
        self._sender = {"email": mail_from, "name": "EventTracker"}
        self._client = httpx.Client(
            headers={"api-key": api_key.get_secret_value()},
            timeout=TIMEOUT_SECONDS,
            transport=transport,  # tests pass a fake one
        )

    def send(self, message: AlertMessage) -> DeliveryResult:
        return _post(self._client, "Brevo", BREVO_URL, self._body(message), id_field="messageId")

    def _body(self, message: AlertMessage) -> dict:
        body = {
            "sender": self._sender,
            "to": [{"email": message.to}],
            "subject": message.subject,
            "textContent": message.text,
        }
        if message.html:
            body["htmlContent"] = message.html
        if message.ics:
            body["attachment"] = [
                {"name": f"event-{number}.ics", "content": base64.b64encode(data).decode()}
                for number, data in enumerate(message.ics, start=1)
            ]
        return body


class SmsNotifier:
    """Sends alert SMS through an Android phone (US-14, FR-24).

    The phone runs the open-source app "SMS Gateway for Android" and sends the
    text with its own SIM card. SMS services such as Twilio only deliver to
    Turkish numbers from a sender name that is registered there.
    """

    def __init__(
        self,
        url: str,
        username: str,
        password: SecretStr,
        transport: httpx.BaseTransport | None = None,
    ):
        self._url = f"{url.rstrip('/')}/message"
        self._client = httpx.Client(
            auth=(username, password.get_secret_value()),
            timeout=TIMEOUT_SECONDS,
            transport=transport,  # tests pass a fake one
        )

    def send(self, message: AlertMessage) -> DeliveryResult:
        body = {"textMessage": {"text": message.text}, "phoneNumbers": [message.to]}
        return _post(self._client, "The SMS phone", self._url, body, id_field="id")


def _post(
    client: httpx.Client, provider: str, url: str, body: dict, id_field: str
) -> DeliveryResult:
    try:
        response = client.post(url, json=body)
    except httpx.HTTPError as error:
        # Only the type: the text of a header error would contain the API key.
        return DeliveryResult(
            success=False, error=f"{provider} could not be reached: {type(error).__name__}"
        )
    answer = _json_object(response)
    if response.is_success:
        return DeliveryResult(success=True, provider_id=answer.get(id_field))
    reason = answer.get("message") or response.reason_phrase
    return DeliveryResult(
        success=False,
        error=f"{provider} answered {response.status_code}: {reason}"[:MAX_ERROR_LENGTH],
    )


def _json_object(response: httpx.Response) -> dict:
    """The JSON object in the answer; empty for anything else, such as a
    proxy's HTML error page."""
    try:
        data = response.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def make_notifiers(settings: Settings) -> dict[Channel, Notifier]:
    """The active notifier of each channel; a channel that is off has none."""
    notifiers: dict[Channel, Notifier] = {}
    if settings.email_notifier == "console":
        notifiers[Channel.EMAIL] = ConsoleNotifier()
    elif settings.email_notifier == "brevo":
        notifiers[Channel.EMAIL] = EmailNotifier(settings.brevo_api_key, settings.mail_from)
    if settings.sms_notifier == "console":
        notifiers[Channel.SMS] = ConsoleNotifier()
    elif settings.sms_notifier == "android":
        notifiers[Channel.SMS] = SmsNotifier(
            settings.sms_gateway_url,
            settings.sms_gateway_username,
            settings.sms_gateway_password,
        )
    return notifiers
