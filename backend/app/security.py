"""Security building blocks from SDD CD-2: PasswordHasher, TokenService, RateLimiter."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import NamedTuple

import bcrypt
import jwt
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import AuthAttempt, utcnow


class PasswordHasher:
    """Hashes passwords with bcrypt (NFR-3). Plain passwords are never stored."""

    def hash(self, raw: str) -> str:
        return bcrypt.hashpw(raw.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")

    def verify(self, raw: str, hashed: str) -> bool:
        try:
            return bcrypt.checkpw(raw.encode("utf-8"), hashed.encode("utf-8"))
        except ValueError:  # malformed hash
            return False


class InvalidToken(Exception):
    pass


class TokenClaims(NamedTuple):
    user_id: int
    account_created_at: datetime


class TokenService:
    """Creates and decodes JWT access tokens that expire after `ttl` (FR-2).

    SQLite can give a deleted user's id to a later sign-up, so the id alone
    does not identify an account. The token also carries the exact creation
    time of the account; "iat" is no substitute, it has whole seconds only.
    """

    ALGORITHM = "HS256"

    def __init__(self, secret_key: str, ttl: timedelta = timedelta(days=7)):
        self._secret_key = secret_key
        self._ttl = ttl

    def create(
        self, user_id: int, account_created_at: datetime, now: datetime | None = None
    ) -> str:
        now = now or datetime.now(UTC)
        payload = {
            "sub": str(user_id),
            "account_created_at": account_created_at.isoformat(),
            "iat": now,
            "exp": now + self._ttl,
        }
        return jwt.encode(payload, self._secret_key, algorithm=self.ALGORITHM)

    def decode(self, token: str) -> TokenClaims:
        try:
            payload = jwt.decode(token, self._secret_key, algorithms=[self.ALGORITHM])
            return TokenClaims(
                user_id=int(payload["sub"]),
                account_created_at=datetime.fromisoformat(payload["account_created_at"]),
            )
        except (jwt.PyJWTError, KeyError, ValueError) as exc:
            raise InvalidToken("Invalid or expired token") from exc


class RateLimiter:
    """Blocks a key (e.g. 'login:ali@uni.edu') after too many failures.

    Failures are rows in auth_attempts, so the block survives a server
    restart (SDD 2.1 "Checks on the server", FR-2, FR-7).
    `clock` can be replaced in tests to simulate the passing of time.
    """

    def __init__(
        self,
        db: Session,
        max_attempts: int = 5,
        window: timedelta = timedelta(minutes=15),
        clock: Callable[[], datetime] = utcnow,
    ):
        self._db = db
        self.max_attempts = max_attempts
        self.window = window
        self._clock = clock

    def _recent_failures(self, key: str) -> int:
        since = self._clock() - self.window
        stmt = select(func.count(AuthAttempt.id)).where(
            AuthAttempt.key == key, AuthAttempt.attempted_at >= since
        )
        return self._db.scalar(stmt) or 0

    def is_blocked(self, key: str) -> bool:
        return self._recent_failures(key) >= self.max_attempts

    def register_failure(self, key: str) -> None:
        self._db.add(AuthAttempt(key=key, attempted_at=self._clock()))
        self._db.commit()

    def reset(self, key: str) -> None:
        self._db.execute(delete(AuthAttempt).where(AuthAttempt.key == key))
        self._db.commit()
