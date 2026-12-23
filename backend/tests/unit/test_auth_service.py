"""Unit tests for AuthService (FR-1, FR-2, FR-3, NFR-3)."""

from unittest.mock import MagicMock

import pytest

from app.models import User
from app.security import PasswordHasher, RateLimiter, TokenService
from app.services.auth_service import (
    AuthError,
    AuthService,
    EmailAlreadyExists,
    InvalidCredentials,
    LoginLocked,
    WeakPassword,
)

SECRET = "test-secret-key-that-is-at-least-32-bytes"


@pytest.fixture
def service(db):
    return AuthService(db, PasswordHasher(), TokenService(SECRET), RateLimiter(db))


# ---------------- register ----------------


def test_register_creates_user_with_hashed_password(service, db):
    user = service.register("Ayse", "Ayse@Uni.edu ", "secret123")

    assert user.id is not None
    assert user.email == "ayse@uni.edu"  # normalised
    assert user.password_hash != "secret123"
    assert db.query(User).count() == 1


def test_register_rejects_duplicate_email(service):
    service.register("Ayse", "ayse@uni.edu", "secret123")
    with pytest.raises(EmailAlreadyExists):
        service.register("Other", "AYSE@uni.edu", "secret456")


@pytest.mark.parametrize(
    "password",
    ["short1", "onlyletters", "12345678", "", "a1" * 37, "ş1" * 25],
    ids=["too-short", "no-digit", "no-letter", "empty", "73-bytes", "75-bytes-in-50-chars"],
)
def test_register_rejects_weak_passwords(service, password):
    with pytest.raises(WeakPassword):
        service.register("Ayse", "ayse@uni.edu", password)


def test_register_accepts_a_password_of_exactly_72_bytes(service):
    user = service.register("Ayse", "ayse@uni.edu", "a1" * 36)
    assert user.id is not None


# ---------------- authenticate ----------------


def test_authenticate_returns_token_for_valid_credentials(service):
    user = service.register("Ayse", "ayse@uni.edu", "secret123")
    token = service.authenticate("ayse@uni.edu", "secret123")
    assert TokenService(SECRET).decode(token).user_id == user.id


def test_authenticate_rejects_wrong_password(service):
    service.register("Ayse", "ayse@uni.edu", "secret123")
    with pytest.raises(InvalidCredentials):
        service.authenticate("ayse@uni.edu", "wrong123")


def test_authenticate_rejects_unknown_email(service):
    with pytest.raises(InvalidCredentials):
        service.authenticate("nobody@uni.edu", "secret123")


def test_login_locked_after_five_failures_even_with_right_password(service):
    service.register("Ayse", "ayse@uni.edu", "secret123")
    for _ in range(5):
        with pytest.raises(InvalidCredentials):
            service.authenticate("ayse@uni.edu", "wrong123")

    with pytest.raises(LoginLocked):
        service.authenticate("ayse@uni.edu", "secret123")


def test_successful_login_resets_failure_counter(db):
    # Mocking: replace the RateLimiter with a fake to check the interaction
    limiter = MagicMock(spec=RateLimiter)
    limiter.is_blocked.return_value = False
    service = AuthService(db, PasswordHasher(), TokenService(SECRET), limiter)
    service.register("Ayse", "ayse@uni.edu", "secret123")
    limiter.reset_mock()  # signing up resets the counter too

    service.authenticate("ayse@uni.edu", "secret123")

    limiter.reset.assert_called_once_with("login:ayse@uni.edu")
    limiter.register_failure.assert_not_called()


# ---------------- profile ----------------


def test_sms_opt_out_removes_phone_number(service):
    user = service.register("Ayse", "ayse@uni.edu", "secret123")
    service.update_profile(user, None, "+905551112233", True)
    assert user.phone == "+905551112233"

    service.update_profile(user, None, None, False)

    assert user.sms_opt_in is False
    assert user.phone is None  # FR-3: stored only while opted in


@pytest.mark.parametrize(
    "written",
    ["+905551112233", "+90 (555) 111-22-33", "0090 555 111 22 33", "0555 111 22 33", "5551112233"],
)
def test_phone_number_is_stored_in_international_form(service, written):
    user = service.register("Ayse", "ayse@uni.edu", "secret123")
    service.update_profile(user, None, written, True)
    assert user.phone == "+905551112233"


def test_foreign_phone_number_is_kept(service):
    user = service.register("Ayse", "ayse@uni.edu", "secret123")
    service.update_profile(user, None, "+44 7911 123456", True)
    assert user.phone == "+447911123456"


@pytest.mark.parametrize(
    "written", ["not a phone", "   ", "12345", "0212 111 22 33", "+0555111223", "+90555111223344556"]
)
def test_invalid_phone_number_keeps_sms_off(service, written):
    user = service.register("Ayse", "ayse@uni.edu", "secret123")
    with pytest.raises(AuthError):
        service.update_profile(user, None, written, True)
    assert user.phone is None and user.sms_opt_in is False


def test_sms_opt_in_requires_phone(service):
    user = service.register("Ayse", "ayse@uni.edu", "secret123")
    with pytest.raises(AuthError):
        service.update_profile(user, None, None, True)
