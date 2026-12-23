"""NotificationService: queue the alerts of a changed event (SDD CD-3; FR-22, FR-24)."""

from collections.abc import Callable
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.models import Channel, Event, EventChange, NotificationJob, User, utcnow

SMS_WINDOW_HOURS = 24  # FR-24


class NotificationService:
    def __init__(self, db: Session, clock: Callable[[], datetime] = utcnow):
        self._db = db
        self._clock = clock

    def enqueue_change(self, event: Event, change: EventChange) -> int:
        """Add one job per recipient and channel; return the number of recipients.

        Does not commit: the caller saves the change and its jobs in one
        transaction (SD-3). Nothing is sent here.
        """
        if not change.is_notifiable():
            return 0
        # Gives a new change the id its jobs point to. It also takes SQLite's
        # write lock, so nobody can leave between reading the members and the commit.
        self._db.flush()
        recipients = event.group.alert_recipients()
        urgent = self._is_urgent(event, change)
        for user in recipients:
            self._add_job(change, user, Channel.EMAIL)
            if urgent and user.sms_opt_in:
                self._add_job(change, user, Channel.SMS)
        return len(recipients)

    def _is_urgent(self, event: Event, change: EventChange) -> bool:
        """FR-24: the event starts within 24 hours, or did before this change.

        A student about to leave for an event that just moved to next week
        needs the SMS most.
        """
        now = self._clock()
        if event.starts_within(SMS_WINDOW_HOURS, now):
            return True
        old_start = change.old_values.get("start_at")
        return old_start is not None and (
            now <= datetime.fromisoformat(old_start) <= now + timedelta(hours=SMS_WINDOW_HOURS)
        )

    def _add_job(self, change: EventChange, user: User, channel: Channel) -> None:
        self._db.add(
            NotificationJob(
                event_id=change.event_id,
                change_id=change.id,
                recipient_id=user.id,
                channel=channel,
                next_attempt_at=self._clock(),
            )
        )
