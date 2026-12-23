"""Unit tests for PasswordHasher, TokenService and RateLimiter."""

from datetime import UTC, datetime, timedelta

import jwt
import pytest
from sqlalchemy import select

from app.models import AuthAttempt
from app.security import InvalidToken, PasswordHasher, RateLimiter, TokenService

SECRET = "test-secret-key-that-is-at-least-32-bytes"
CREATED_AT = datetime(2026, 12, 1, 10, 0, 0, 123456)


# ---------------- PasswordHasher ----------------


def test_hash_is_not_the_plain_password():
    hasher = PasswordHasher()
    hashed = hasher.hash("secret123")
    assert hashed != "secret123"
    assert hashed.startswith("$2")  # bcrypt format


def test_verify_accepts_correct_and_rejects_wrong_password():
    hasher = PasswordHasher()
    hashed = hasher.hash("secret123")
    assert hasher.verify("secret123", hashed) is True
    assert hasher.verify("wrong123", hashed) is False


def test_verify_returns_false_for_malformed_hash():
    assert PasswordHasher().verify("secret123", "not-a-bcrypt-hash") is False


# ---------------- TokenService ----------------


def test_token_round_trip_returns_user_id_and_exact_account_creation_time():
    tokens = TokenService(SECRET)
    assert tokens.decode(tokens.create(42, CREATED_AT)) == (42, CREATED_AT)


def test_token_without_account_creation_time_is_rejected():
    # Tokens issued before the BUG-05 fix cannot prove which account they belong to.
    now = datetime.now(UTC)
    payload = {"sub": "42", "iat": now, "exp": now + timedelta(days=7)}
    token = jwt.encode(payload, SECRET, algorithm=TokenService.ALGORITHM)
    with pytest.raises(InvalidToken):
        TokenService(SECRET).decode(token)


def test_expired_token_is_rejected():
    # Arrange: a token issued 8 days ago with a 7-day lifetime
    tokens = TokenService(SECRET, ttl=timedelta(days=7))
    issued = datetime.now(UTC) - timedelta(days=8)
    token = tokens.create(1, CREATED_AT, now=issued)
    # Act + Assert
    with pytest.raises(InvalidToken):
        tokens.decode(token)


def test_token_signed_with_other_secret_is_rejected():
    token = TokenService(SECRET + "-other").create(1, CREATED_AT)
    with pytest.raises(InvalidToken):
        TokenService(SECRET).decode(token)


def test_garbage_token_is_rejected():
    with pytest.raises(InvalidToken):
        TokenService(SECRET).decode("not.a.jwt")


# ---------------- RateLimiter ----------------


class FakeClock:
    """Lets a test move time forward without waiting."""

    def __init__(self):
        self.now = datetime(2026, 12, 1, 10, 0, 0)

    def __call__(self):
        return self.now

    def advance(self, **kwargs):
        self.now += timedelta(**kwargs)


def test_not_blocked_below_limit(db):
    limiter = RateLimiter(db, max_attempts=5)
    for _ in range(4):
        limiter.register_failure("login:a@b.com")
    assert limiter.is_blocked("login:a@b.com") is False


def test_blocked_after_five_failures(db):
    limiter = RateLimiter(db, max_attempts=5)
    for _ in range(5):
        limiter.register_failure("login:a@b.com")
    assert limiter.is_blocked("login:a@b.com") is True


def test_block_is_per_key(db):
    limiter = RateLimiter(db, max_attempts=5)
    for _ in range(5):
        limiter.register_failure("login:a@b.com")
    assert limiter.is_blocked("login:other@b.com") is False


def test_block_expires_after_window(db):
    clock = FakeClock()
    limiter = RateLimiter(db, max_attempts=5, window=timedelta(minutes=15), clock=clock)
    for _ in range(5):
        limiter.register_failure("k")
    assert limiter.is_blocked("k") is True

    clock.advance(minutes=16)

    assert limiter.is_blocked("k") is False


def test_reset_clears_failures(db):
    limiter = RateLimiter(db, max_attempts=5)
    for _ in range(5):
        limiter.register_failure("k")
    limiter.reset("k")
    assert limiter.is_blocked("k") is False


def test_attempts_are_refused_after_five(db):
    limiter = RateLimiter(db, max_attempts=5)
    assert [limiter.try_attempt("k") for _ in range(6)] == [True] * 5 + [False]


def test_refused_attempts_do_not_extend_the_block(db):
    clock = FakeClock()
    limiter = RateLimiter(db, max_attempts=5, window=timedelta(minutes=15), clock=clock)
    for _ in range(5):
        limiter.try_attempt("k")
    clock.advance(minutes=14)
    assert limiter.try_attempt("k") is False

    clock.advance(minutes=2)

    assert limiter.try_attempt("k") is True


def test_expired_attempts_are_deleted(db):
    clock = FakeClock()
    limiter = RateLimiter(db, window=timedelta(minutes=15), clock=clock)
    limiter.register_failure("login:a@b.com")
    clock.advance(minutes=16)

    limiter.register_failure("login:other@b.com")

    assert list(db.scalars(select(AuthAttempt.key))) == ["login:other@b.com"]
