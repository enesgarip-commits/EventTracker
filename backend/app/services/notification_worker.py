"""NotificationWorker: deliver the queued alerts in the background
(SDD CD-3, SD-4, AD-3, SM-3; FR-25, NFR-2, NFR-7).

A save only adds jobs to the database. This worker sends them later on its own
thread, so a slow or broken provider never affects the save.

Only one worker may run per database: two would send every alert twice.
"""

import logging
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models import Channel, DeliveryLog, JobStatus, NotificationJob, User, utcnow
from app.services.alert_composer import AlertComposer
from app.services.notifiers import AlertMessage, DeliveryResult, Notifier

logger = logging.getLogger(__name__)

POLL_SECONDS = 2
RETRY_DELAYS = (timedelta(seconds=10), timedelta(seconds=30))
MAX_ATTEMPTS = len(RETRY_DELAYS) + 1
# NFR-2: 300 members within 60 s. A provider call takes about 0.5 s, so one by
# one would need 150 s. A batch is larger than the pool so that one slow call
# doesn't leave the other threads idle.
SEND_THREADS = 10
BATCH_SIZE = 50


class NotificationWorker:
    def __init__(
        self,
        session_factory: Callable[[], Session],
        notifiers: dict[Channel, Notifier],
        composer: AlertComposer,
        clock: Callable[[], datetime] = utcnow,
        poll_seconds: float = POLL_SECONDS,
    ):
        self._session_factory = session_factory
        self._notifiers = notifiers
        self._composer = composer
        self._clock = clock
        self._poll_seconds = poll_seconds
        self._stopping = threading.Event()
        self._thread: threading.Thread | None = None
        # Results the database refused, for example because it was locked.
        # Kept so the next round saves them instead of sending the alert again.
        self._unsaved: dict[int, DeliveryResult] = {}

    def start(self) -> None:
        self._stopping.clear()
        self._thread = threading.Thread(
            target=self._run, name="notification-worker", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        """Wait for the calls in progress; the next start sends the rest."""
        self._stopping.set()
        if self._thread is not None:
            self._thread.join()
            self._thread = None

    def _run(self) -> None:
        pause = self._poll_seconds
        while not self._stopping.wait(pause):
            try:
                handled = self.run_round()
            except Exception:
                logger.exception("Notification round failed, trying again")
                handled = 0
            pause = 0 if handled else self._poll_seconds

    def run_round(self) -> int:
        """Handle one batch of due jobs (AD-3) and return its size.

        All database work happens on the calling thread. No transaction is open
        during a provider call: SQLite has one writer, so that would block
        organizers from saving events.
        """
        handled, outbox = self._claim_due_jobs()
        for job_id, result in list(self._unsaved.items()):
            self._finish(job_id, result)
        with ThreadPoolExecutor(SEND_THREADS) as pool:
            sends = {
                pool.submit(self._send, notifier, message): job_id
                for job_id, notifier, message in outbox
            }
            # Save each result at once, so a crash repeats as few alerts as possible.
            for send in as_completed(sends):
                result = send.result()
                if result is not None:
                    self._finish(sends[send], result)
        return handled

    def _claim_due_jobs(self) -> tuple[int, list[tuple[int, Notifier, AlertMessage]]]:
        """Mark due jobs SENDING, or SKIPPED, and build their messages."""
        outbox = []
        with self._session_factory() as db:
            jobs = db.scalars(
                select(NotificationJob)
                .where(
                    # No send is in progress between rounds, so a job that is still
                    # SENDING was cut off by a crash or a stop. It is sent again. If
                    # the provider already had it, the member gets the alert twice,
                    # which is better than never.
                    NotificationJob.status.in_(
                        [JobStatus.PENDING, JobStatus.RETRY_WAIT, JobStatus.SENDING]
                    ),
                    NotificationJob.next_attempt_at <= self._clock(),
                    NotificationJob.id.not_in(list(self._unsaved)),
                )
                # Emails first: an SMS phone that does not answer is slow (NFR-2).
                .order_by(
                    NotificationJob.channel, NotificationJob.next_attempt_at, NotificationJob.id
                )
                .limit(BATCH_SIZE)
                .options(
                    joinedload(NotificationJob.event),
                    joinedload(NotificationJob.change),
                    joinedload(NotificationJob.recipient).selectinload(User.memberships),
                )
            ).all()
            for job in jobs:
                notifier = self._notifiers.get(job.channel)
                if notifier is None or not _still_wanted(job):
                    job.status = JobStatus.SKIPPED
                    continue
                if job.status != JobStatus.SENDING:  # a cut-off attempt is repeated
                    job.attempts += 1
                job.status = JobStatus.SENDING
                try:
                    message = self._composer.compose(
                        job.event, job.change, job.recipient, job.channel
                    )
                except Exception as exc:
                    logger.exception("Could not write the alert of job %d", job.id)
                    self._unsaved[job.id] = _failure(exc)
                else:
                    outbox.append((job.id, notifier, message))
            db.commit()
        return len(jobs), outbox

    def _send(self, notifier: Notifier, message: AlertMessage) -> DeliveryResult | None:
        """Runs on a pool thread. None: not sent, because the app is stopping."""
        if self._stopping.is_set():
            return None
        try:
            return notifier.send(message)
        except Exception as exc:
            logger.exception("Notifier failed")
            return _failure(exc)

    def _finish(self, job_id: int, result: DeliveryResult) -> None:
        """Save the result, or keep it for the next round."""
        try:
            self._save(job_id, result)
        except Exception:
            logger.exception("Could not save the result of job %d", job_id)
            self._unsaved[job_id] = result
        else:
            self._unsaved.pop(job_id, None)

    def _save(self, job_id: int, result: DeliveryResult) -> None:
        now = self._clock()
        with self._session_factory() as db:
            job = db.get(NotificationJob, job_id)
            # Deleting an account deletes its jobs, even during a send. SQLite may
            # then give the id to a new job, which is not SENDING yet.
            if job is None or job.status != JobStatus.SENDING:
                return
            if result.success:
                job.mark_sent()
            elif job.attempts < MAX_ATTEMPTS:
                job.mark_retry(result.error, now + RETRY_DELAYS[job.attempts - 1])
            else:
                job.mark_failed(result.error)
                logger.error("Gave up on job %d: %s", job_id, result.error)
            db.add(
                DeliveryLog(
                    job_id=job_id,
                    attempt_no=job.attempts,
                    sent_at=now,
                    success=result.success,
                    provider_id=result.provider_id,
                    error=result.error,
                )
            )
            db.commit()


def _still_wanted(job: NotificationJob) -> bool:
    """False if the member left or muted the group, opted out of SMS (FR-3),
    or turned off calendar sync for a new-event invite after the job was queued.
    An invite is not wanted either once the event, or its whole series, is canceled."""
    if job.channel == Channel.SMS and not job.recipient.phone:
        return False
    if job.change_id is None and not job.event.open_occurrences():
        return False
    return any(
        membership.group_id == job.event.group_id
        and not membership.muted
        and (job.change_id is not None or membership.calendar_sync)
        for membership in job.recipient.memberships
    )


def _failure(exc: Exception) -> DeliveryResult:
    return DeliveryResult(success=False, error=f"{type(exc).__name__}: {exc}")
