"""SQLAlchemy models: the persistent entities of SDD CD-1 and CD-3.

Every class here is one table in eventtracker.db. Business rules that need
other objects (rate limits, notifications, recurrence) live in app/services;
the small methods here only touch the object's own fields.
"""

import enum
import secrets
import string
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


PASSCODE_ALPHABET = string.ascii_uppercase + string.digits
PASSCODE_LENGTH = 6  # FR-6


def new_passcode() -> str:
    return "".join(secrets.choice(PASSCODE_ALPHABET) for _ in range(PASSCODE_LENGTH))


def new_invite_token() -> str:
    return secrets.token_urlsafe(16)


# --------------------------------------------------------------------------
# Enumerations
# --------------------------------------------------------------------------


class Role(str, enum.Enum):
    ORGANIZER = "ORGANIZER"
    MEMBER = "MEMBER"


class EventStatus(str, enum.Enum):
    ON_TIME = "ON_TIME"
    DELAYED = "DELAYED"
    MOVED = "MOVED"
    CANCELED = "CANCELED"


class ChangeScope(str, enum.Enum):
    THIS_EVENT = "THIS_EVENT"
    THIS_AND_FUTURE = "THIS_AND_FUTURE"


class Channel(str, enum.Enum):
    EMAIL = "EMAIL"
    SMS = "SMS"


class JobStatus(str, enum.Enum):
    PENDING = "PENDING"
    SENDING = "SENDING"
    SENT = "SENT"
    RETRY_WAIT = "RETRY_WAIT"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"


# --------------------------------------------------------------------------
# Accounts and groups
# --------------------------------------------------------------------------


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(100))
    phone: Mapped[str | None] = mapped_column(String(30), default=None)
    sms_opt_in: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    memberships: Mapped[list["Membership"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )

    def opt_in_sms(self, phone: str) -> None:
        self.phone = phone
        self.sms_opt_in = True

    def opt_out_sms(self) -> None:
        # FR-3: the number is stored only while the user is opted in.
        self.phone = None
        self.sms_opt_in = False


class Group(Base):
    __tablename__ = "groups"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    passcode: Mapped[str] = mapped_column(
        String(PASSCODE_LENGTH), unique=True, index=True, default=new_passcode
    )
    invite_token: Mapped[str] = mapped_column(
        String(64), unique=True, index=True, default=new_invite_token
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    memberships: Mapped[list["Membership"]] = relationship(
        back_populates="group", cascade="all, delete-orphan"
    )
    events: Mapped[list["Event"]] = relationship(
        back_populates="group", cascade="all, delete-orphan"
    )
    series: Mapped[list["EventSeries"]] = relationship(
        back_populates="group", cascade="all, delete-orphan"
    )

    def regenerate_passcode(self) -> str:
        """FR-8: new passcode and invite link; the old ones stop working."""
        self.passcode = new_passcode()
        self.invite_token = new_invite_token()
        return self.passcode

    def organizers(self) -> list[User]:
        return [m.user for m in self.memberships if m.role == Role.ORGANIZER]

    def alert_recipients(self) -> list[User]:
        """FR-22: every member who has not muted the group."""
        return [m.user for m in self.memberships if not m.muted]

    def calendar_sync_recipients(self) -> list[User]:
        """Members who opted in to receive new events by email .ics (and not muted)."""
        return [m.user for m in self.memberships if m.calendar_sync and not m.muted]


class Membership(Base):
    """Association class between User and Group (role + mute + calendar sync flags)."""

    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("user_id", "group_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    group_id: Mapped[int] = mapped_column(ForeignKey("groups.id", ondelete="CASCADE"))
    role: Mapped[Role] = mapped_column(Enum(Role), default=Role.MEMBER)
    muted: Mapped[bool] = mapped_column(Boolean, default=False)
    calendar_sync: Mapped[bool] = mapped_column(Boolean, default=False)
    joined_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    user: Mapped[User] = relationship(back_populates="memberships")
    group: Mapped[Group] = relationship(back_populates="memberships")

    def mute(self) -> None:
        self.muted = True

    def unmute(self) -> None:
        self.muted = False

    def enable_calendar_sync(self) -> None:
        self.calendar_sync = True

    def disable_calendar_sync(self) -> None:
        self.calendar_sync = False

    def promote(self) -> None:
        self.role = Role.ORGANIZER

    def demote(self) -> None:
        self.role = Role.MEMBER


# --------------------------------------------------------------------------
# Events
# --------------------------------------------------------------------------


class EventSeries(Base):
    """A weekly series; owns one Event row per occurrence (max. 16, FR-17)."""

    __tablename__ = "event_series"

    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("groups.id", ondelete="CASCADE"))
    weekday: Mapped[int] = mapped_column(Integer)  # 0 = Monday
    first_date: Mapped[datetime] = mapped_column(DateTime)
    until: Mapped[datetime] = mapped_column(DateTime)

    group: Mapped[Group] = relationship(back_populates="series")
    occurrences: Mapped[list["Event"]] = relationship(
        back_populates="series", order_by="Event.start_at"
    )


class Event(Base):
    __tablename__ = "events"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Permanent calendar identity (FR-23): same UID on every .ics update.
    uid: Mapped[str] = mapped_column(
        String(64), unique=True, default=lambda: f"{uuid.uuid4()}@eventtracker"
    )
    group_id: Mapped[int] = mapped_column(ForeignKey("groups.id", ondelete="CASCADE"))
    series_id: Mapped[int | None] = mapped_column(
        ForeignKey("event_series.id", ondelete="SET NULL"), default=None
    )
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text, default=None)
    start_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    end_at: Mapped[datetime] = mapped_column(DateTime)
    location: Mapped[str] = mapped_column(String(200))
    status: Mapped[EventStatus] = mapped_column(
        Enum(EventStatus), default=EventStatus.ON_TIME
    )
    # Grows on every change so calendar apps replace the old entry.
    sequence: Mapped[int] = mapped_column(Integer, default=0)

    group: Mapped[Group] = relationship(back_populates="events")
    series: Mapped[EventSeries | None] = relationship(back_populates="occurrences")
    history: Mapped[list["EventChange"]] = relationship(
        back_populates="event",
        cascade="all, delete-orphan",
        order_by="(EventChange.changed_at, EventChange.id)",
    )

    def starts_within(self, hours: int, now: datetime | None = None) -> bool:
        """FR-24: SMS only when the event starts within the next N hours."""
        now = now or utcnow()
        return now <= self.start_at <= now + timedelta(hours=hours)

    def open_occurrences(self) -> list["Event"]:
        """The events of its series, or only itself, that are not canceled."""
        events = self.series.occurrences if self.series is not None else [self]
        return [event for event in events if event.status != EventStatus.CANCELED]

    def is_visible(self, now: datetime | None = None) -> bool:
        """FR-15: events (cancelled ones too) stay visible until their end."""
        now = now or utcnow()
        return self.end_at > now


class EventChange(Base):
    """One entry of an event's history (FR-16)."""

    __tablename__ = "event_changes"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"))
    changed_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    old_values: Mapped[dict] = mapped_column(JSON, default=dict)
    new_values: Mapped[dict] = mapped_column(JSON, default=dict)
    reason: Mapped[str | None] = mapped_column(String(200), default=None)
    scope: Mapped[ChangeScope] = mapped_column(
        Enum(ChangeScope), default=ChangeScope.THIS_EVENT
    )
    changed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    event: Mapped[Event] = relationship(back_populates="history")
    changed_by: Mapped[User | None] = relationship()

    NOTIFIABLE_FIELDS = frozenset({"start_at", "end_at", "location", "status"})

    def is_notifiable(self) -> bool:
        """FR-22: alert on date/time/location changes or cancel, not on title."""
        return bool(self.NOTIFIABLE_FIELDS & set(self.new_values))

    def summary(self) -> str:
        parts = [
            f"{field}: {self.old_values.get(field)} -> {value}"
            for field, value in self.new_values.items()
        ]
        return "; ".join(parts)


# --------------------------------------------------------------------------
# Notifications (outbox) and security log
# --------------------------------------------------------------------------


class NotificationJob(Base):
    """One alert to one member on one channel (SDD SM-3)."""

    __tablename__ = "notification_jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"))
    change_id: Mapped[int | None] = mapped_column(
        ForeignKey("event_changes.id", ondelete="CASCADE"), default=None
    )
    recipient_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    channel: Mapped[Channel] = mapped_column(Enum(Channel))
    status: Mapped[JobStatus] = mapped_column(Enum(JobStatus), default=JobStatus.PENDING)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_error: Mapped[str | None] = mapped_column(Text, default=None)

    event: Mapped[Event] = relationship()
    change: Mapped[EventChange] = relationship()
    recipient: Mapped[User] = relationship()
    logs: Mapped[list["DeliveryLog"]] = relationship(
        back_populates="job", cascade="all, delete-orphan"
    )

    def mark_sent(self) -> None:
        self.status = JobStatus.SENT

    def mark_retry(self, error: str | None, at: datetime) -> None:
        self.status = JobStatus.RETRY_WAIT
        self.last_error = error
        self.next_attempt_at = at

    def mark_failed(self, error: str | None) -> None:
        self.status = JobStatus.FAILED
        self.last_error = error


class DeliveryLog(Base):
    """FR-25: every delivery attempt is logged."""

    __tablename__ = "delivery_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(
        ForeignKey("notification_jobs.id", ondelete="CASCADE")
    )
    attempt_no: Mapped[int] = mapped_column(Integer)
    sent_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    success: Mapped[bool] = mapped_column(Boolean)
    provider_id: Mapped[str | None] = mapped_column(String(100), default=None)
    error: Mapped[str | None] = mapped_column(Text, default=None)

    job: Mapped[NotificationJob] = relationship(back_populates="logs")


class AuthAttempt(Base):
    """A failed login or passcode attempt, used by the RateLimiter."""

    __tablename__ = "auth_attempts"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(255), index=True)
    attempted_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
