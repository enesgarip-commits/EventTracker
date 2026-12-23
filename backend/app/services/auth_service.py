"""AuthService: sign-up, login and account rules (SDD CD-2, SD-1; FR-1 to FR-4)."""

import re

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import User
from app.security import PasswordHasher, RateLimiter, TokenService


class AuthError(Exception):
    """Base class for errors the router turns into HTTP responses."""


class EmailAlreadyExists(AuthError):
    pass


class WeakPassword(AuthError):
    pass


class InvalidCredentials(AuthError):
    pass


class LoginLocked(AuthError):
    pass


def normalize_phone(raw: str) -> str:
    """The number in international form (+905551234567), as SMS services need it.
    A Turkish mobile number may be written without its country code."""
    number = re.sub(r"[\s().-]", "", raw)
    number = re.sub(r"^00", "+", number)
    number = re.sub(r"^0?(5\d{9})$", r"+90\1", number, flags=re.ASCII)
    if not re.fullmatch(r"\+[1-9]\d{7,14}", number, flags=re.ASCII):
        raise AuthError("Enter a valid phone number, such as +90 555 123 4567")
    return number


class AuthService:
    MIN_PASSWORD_LENGTH = 8  # NFR-3
    MAX_PASSWORD_BYTES = 72  # bcrypt rejects longer passwords

    def __init__(
        self,
        db: Session,
        hasher: PasswordHasher,
        tokens: TokenService,
        limiter: RateLimiter,
    ):
        self._db = db
        self._hasher = hasher
        self._tokens = tokens
        self._limiter = limiter

    # ---- registration -------------------------------------------------

    def register(self, name: str, email: str, password: str) -> User:
        email = self._normalize_email(email)
        self._check_password_policy(password)
        if self._find_by_email(email) is not None:
            raise EmailAlreadyExists("An account with this email already exists")

        user = User(name=name.strip(), email=email, password_hash=self._hasher.hash(password))
        self._db.add(user)
        try:
            self._db.commit()
        except IntegrityError as exc:  # the same sign-up arrived twice at once
            self._db.rollback()
            raise EmailAlreadyExists("An account with this email already exists") from exc
        self._db.refresh(user)
        # Failures from before the account existed were not its owner's.
        self._limiter.reset(self._login_key(email))
        return user

    # ---- login (SD-1) ---------------------------------------------------

    def authenticate(self, email: str, password: str) -> str:
        """Return a JWT for valid credentials; enforce the 5-in-15-min lock."""
        email = self._normalize_email(email)
        key = self._login_key(email)

        # Counted before the slow password check, so logins sent at the same time
        # cannot all pass the limit.
        if not self._limiter.try_attempt(key):
            raise LoginLocked("Too many failed attempts. Try again in 15 minutes.")

        user = self._find_by_email(email)
        if user is None or not self._hasher.verify(password, user.password_hash):
            # Same message for unknown email and wrong password, so attackers
            # cannot find out which emails are registered.
            raise InvalidCredentials("Wrong email or password")

        self._limiter.reset(key)
        return self.issue_token(user)

    def issue_token(self, user: User) -> str:
        return self._tokens.create(user.id, user.created_at)

    # ---- profile & account ---------------------------------------------

    def update_profile(
        self, user: User, name: str | None, phone: str | None, sms_opt_in: bool | None
    ) -> User:
        if name is not None:
            user.name = name.strip()
        if sms_opt_in is True:
            if not phone:
                raise AuthError("A phone number is required for SMS alerts")
            user.opt_in_sms(normalize_phone(phone))
        elif sms_opt_in is False:
            user.opt_out_sms()
        self._db.commit()
        self._db.refresh(user)
        return user

    def delete_account(self, user: User) -> None:
        """FR-4 / NFR-4: delete the user, their memberships and their login
        attempts, which contain the email address."""
        login_key = self._login_key(user.email)
        self._db.delete(user)
        self._db.commit()
        self._limiter.reset(login_key)

    # ---- helpers --------------------------------------------------------

    def _find_by_email(self, email: str) -> User | None:
        return self._db.scalar(select(User).where(User.email == email))

    @staticmethod
    def _normalize_email(email: str) -> str:
        return email.strip().lower()

    @staticmethod
    def _login_key(email: str) -> str:
        return f"login:{email}"

    @classmethod
    def _check_password_policy(cls, password: str) -> None:
        """NFR-3: 8 to 72 bytes with at least one letter and one number."""
        if len(password) < cls.MIN_PASSWORD_LENGTH:
            raise WeakPassword("Password must be at least 8 characters")
        if len(password.encode("utf-8")) > cls.MAX_PASSWORD_BYTES:
            raise WeakPassword(
                "Password must be at most 72 characters (fewer with letters like ç, ğ, ş)"
            )
        if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
            raise WeakPassword("Password must contain a letter and a number")
