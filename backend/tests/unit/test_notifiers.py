"""Unit tests for the notifiers (US-13, US-14; FR-22 to FR-24; NFR-4, NFR-10).

Brevo and the SMS phone are replaced by httpx.MockTransport, so nothing leaves the computer.
"""

import base64
import json
import logging
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from app.config import Settings
from app.models import Channel
from app.services.notifiers import (
    AlertMessage,
    ConsoleNotifier,
    DeliveryResult,
    EmailNotifier,
    SmsNotifier,
    make_notifiers,
)

API_KEY = "xkeysib-test-only"
MAIL_FROM = "alerts@club.example"
MESSAGE = AlertMessage(
    to="ayse@uni.edu",
    subject="Moved: Satranç",
    text="Moved to Room 101",
    html="<p>Moved to Room 101</p>",
    ics=(b"BEGIN:VCALENDAR one", b"BEGIN:VCALENDAR two"),
)


def email_notifier(handler, api_key: str = API_KEY) -> EmailNotifier:
    """An EmailNotifier whose requests are answered by `handler`."""
    return EmailNotifier(SecretStr(api_key), MAIL_FROM, httpx.MockTransport(handler))


def accepted(request: httpx.Request) -> httpx.Response:
    return httpx.Response(201, json={"messageId": "<1@relay.example>"})


def settings(**overrides) -> Settings:
    return Settings(_env_file=None, jwt_secret="x" * 32, **overrides)


# ---- EmailNotifier ---------------------------------------------------------


def test_request_matches_the_brevo_api():
    requests = []

    def handler(request):
        requests.append(request)
        return accepted(request)

    result = email_notifier(handler).send(MESSAGE)

    assert result == DeliveryResult(success=True, provider_id="<1@relay.example>")
    [request] = requests
    assert request.method == "POST"
    assert str(request.url) == "https://api.brevo.com/v3/smtp/email"
    assert request.headers["api-key"] == API_KEY
    assert request.headers["content-type"] == "application/json"
    body = json.loads(request.content)
    files = body.pop("attachment")
    assert body == {
        "sender": {"email": MAIL_FROM, "name": "EventTracker"},
        "to": [{"email": "ayse@uni.edu"}],
        "subject": "Moved: Satranç",
        "textContent": "Moved to Room 101",
        "htmlContent": "<p>Moved to Room 101</p>",
    }
    assert [file["name"] for file in files] == ["event-1.ics", "event-2.ics"]
    assert tuple(base64.b64decode(file["content"]) for file in files) == MESSAGE.ics


def test_no_attachment_field_without_calendar_files():
    bodies = []

    def handler(request):
        bodies.append(json.loads(request.content))
        return accepted(request)

    email_notifier(handler).send(AlertMessage(to="a@uni.edu", subject="s", text="t", html="h"))

    assert "attachment" not in bodies[0]


@pytest.mark.parametrize(
    ("response", "error"),
    [
        (
            httpx.Response(401, json={"code": "unauthorized", "message": "Key not found"}),
            "Brevo answered 401: Key not found",
        ),
        (
            httpx.Response(429, json={"message": "Too many requests"}),
            "Brevo answered 429: Too many requests",
        ),
        (httpx.Response(502, html="<h1>Oops</h1>"), "Brevo answered 502: Bad Gateway"),
        (httpx.Response(500, json=["odd"]), "Brevo answered 500: Internal Server Error"),
    ],
    ids=["refused", "rate-limit", "not-json", "not-an-object"],
)
def test_http_error_is_a_failed_result(response, error):
    result = email_notifier(lambda request: response).send(MESSAGE)

    assert result == DeliveryResult(success=False, error=error)


def test_long_error_is_cut():
    response = httpx.Response(400, json={"message": "x" * 5000})

    result = email_notifier(lambda request: response).send(MESSAGE)

    assert len(result.error) == 200


@pytest.mark.parametrize("error", [httpx.ReadTimeout, httpx.ConnectTimeout, httpx.ConnectError])
def test_network_error_is_a_failed_result(error):
    def handler(request):
        raise error("no answer")

    result = email_notifier(handler).send(MESSAGE)

    assert not result.success
    assert error.__name__ in result.error


def test_accepted_email_is_a_success_even_with_an_odd_body():
    """A failed result would make the worker send the same email again."""
    result = email_notifier(lambda request: httpx.Response(201, text="ok")).send(MESSAGE)

    assert result.success


def test_api_key_stays_out_of_results_logs_and_repr(caplog):
    caplog.set_level(logging.DEBUG)

    def bad_header(request):
        # What httpx raises for a key with a line break in it.
        raise httpx.LocalProtocolError(f"Illegal header value b'{API_KEY}'")

    notifier = email_notifier(bad_header)
    result = notifier.send(MESSAGE)
    email_notifier(accepted).send(MESSAGE)

    assert not result.success
    for output in (result.error, caplog.text, repr(notifier), repr(vars(notifier))):
        assert API_KEY not in output


def test_threads_can_share_one_notifier():
    def handler(request):
        [to] = json.loads(request.content)["to"]
        return httpx.Response(201, json={"messageId": to["email"]})

    notifier = email_notifier(handler)
    addresses = [f"member{n}@uni.edu" for n in range(50)]
    messages = [AlertMessage(to=address, subject="s", text="t") for address in addresses]

    with ThreadPoolExecutor(10) as pool:
        results = list(pool.map(notifier.send, messages))

    assert [result.provider_id for result in results] == addresses


# ---- SmsNotifier -----------------------------------------------------------

SMS_PASSWORD = "gateway-test-only"
SMS = AlertMessage(
    to="+905551112233", subject="Moved: Satranç", text="Moved: Satranç (Room 101)\nhttp://app/events/1"
)
SMS_PHONE = {
    "sms_notifier": "android",
    "sms_gateway_url": "http://192.168.1.30:8080",
    "sms_gateway_username": "sms",
    "sms_gateway_password": SMS_PASSWORD,
}


def sms_notifier(handler) -> SmsNotifier:
    return SmsNotifier(
        "http://192.168.1.30:8080/", "sms", SecretStr(SMS_PASSWORD), httpx.MockTransport(handler)
    )


def test_request_matches_the_sms_gateway_api():
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(202, json={"id": "abc123", "state": "Pending"})

    result = sms_notifier(handler).send(SMS)

    assert result == DeliveryResult(success=True, provider_id="abc123")
    [request] = requests
    assert request.method == "POST"
    assert str(request.url) == "http://192.168.1.30:8080/message"
    credentials = base64.b64encode(f"sms:{SMS_PASSWORD}".encode()).decode()
    assert request.headers["authorization"] == f"Basic {credentials}"
    assert json.loads(request.content) == {
        "textMessage": {"text": SMS.text},
        "phoneNumbers": ["+905551112233"],
    }


def test_refused_sms_is_a_failed_result():
    result = sms_notifier(lambda request: httpx.Response(401)).send(SMS)

    assert result == DeliveryResult(
        success=False, error="The SMS phone answered 401: Unauthorized"
    )


def test_sms_phone_that_is_off_is_a_failed_result():
    def handler(request):
        raise httpx.ConnectTimeout("no answer")

    result = sms_notifier(handler).send(SMS)

    assert not result.success
    assert result.error == "The SMS phone could not be reached: ConnectTimeout"


# ---- settings --------------------------------------------------------------


def test_android_sends_the_sms():
    assert isinstance(make_notifiers(settings(**SMS_PHONE))[Channel.SMS], SmsNotifier)


@pytest.mark.parametrize(
    "missing", ["sms_gateway_url", "sms_gateway_username", "sms_gateway_password"]
)
def test_android_refuses_to_start_without_its_settings(missing):
    with pytest.raises(ValidationError, match="SMS_NOTIFIER=android needs") as error:
        settings(**SMS_PHONE | {missing: ""})

    assert SMS_PASSWORD not in str(error.value)


def test_console_is_the_default():
    notifiers = make_notifiers(settings())

    assert isinstance(notifiers[Channel.EMAIL], ConsoleNotifier)


def test_brevo_sends_email_only():
    notifiers = make_notifiers(
        settings(
            email_notifier="brevo",
            brevo_api_key=API_KEY,
            mail_from=MAIL_FROM,
            sms_notifier="off",
        )
    )

    assert list(notifiers) == [Channel.EMAIL]
    assert isinstance(notifiers[Channel.EMAIL], EmailNotifier)


@pytest.mark.parametrize(
    ("overrides", "missing"),
    [
        ({"mail_from": MAIL_FROM}, "BREVO_API_KEY"),
        ({"mail_from": MAIL_FROM, "brevo_api_key": ""}, "BREVO_API_KEY"),
        ({"brevo_api_key": API_KEY}, "MAIL_FROM"),
        ({"brevo_api_key": API_KEY, "mail_from": ""}, "MAIL_FROM"),
    ],
    ids=["no-key", "empty-key", "default-sender", "empty-sender"],
)
def test_brevo_refuses_to_start_without_its_settings(overrides, missing):
    with pytest.raises(ValidationError, match=f"EMAIL_NOTIFIER=brevo needs {missing}") as error:
        settings(email_notifier="brevo", **overrides)

    # The start-up error ends up in the terminal and in logs.
    assert API_KEY not in str(error.value)
    assert "x" * 32 not in str(error.value)


def test_api_key_is_hidden_in_the_settings():
    loaded = settings(email_notifier="brevo", brevo_api_key=API_KEY, mail_from=MAIL_FROM)

    assert API_KEY not in repr(loaded)
