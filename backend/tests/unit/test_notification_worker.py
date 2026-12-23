"""Tests for the NotificationWorker (issue #22; FR-25, NFR-2, NFR-7, SM-3).

They use a database file, as the server does, so that every session has its own
connection. The clock is fake and most tests run polling rounds directly.
"""

import sqlite3
import threading
import time
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker

from app import main
from app.database import Base, make_engine
from app.models import (
    Channel,
    DeliveryLog,
    Event,
    EventChange,
    EventStatus,
    Group,
    JobStatus,
    Membership,
    NotificationJob,
    User,
)
from app.services.alert_composer import AlertComposer
from app.services.ics_builder import IcsBuilder
from app.services.notification_worker import NotificationWorker
from app.services.notifiers import DeliveryResult

NOW = datetime(2026, 12, 16, 9, 0)
OK = DeliveryResult(success=True, provider_id="msg-1")
REFUSED = DeliveryResult(success=False, error="503 from provider")


class FakeClock:
    def __init__(self):
        self.now = NOW

    def __call__(self):
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


class FakeNotifier:
    """Remembers who got an alert. `respond` decides what the provider answers."""

    def __init__(self, respond=lambda message: OK):
        self.respond = respond
        self.sent_to: list[str] = []

    def send(self, message):
        self.sent_to.append(message.to)
        return self.respond(message)


@pytest.fixture
def database(tmp_path):
    return tmp_path / "test.db"


@pytest.fixture
def sessions(database):
    engine = make_engine(f"sqlite:///{database.as_posix()}")
    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    engine.dispose()


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def make_worker(sessions, clock):
    def make(notifier, session_factory=sessions, composer=None, notifiers=None):
        return NotificationWorker(
            session_factory,
            {Channel.EMAIL: notifier, Channel.SMS: notifier} if notifiers is None else notifiers,
            composer or AlertComposer(IcsBuilder("app@uni.edu"), "http://app"),
            clock=clock,
            poll_seconds=0,
        )

    return make


def queue_alerts(sessions, members: int = 1, channel: Channel = Channel.EMAIL, **job) -> None:
    """A moved event in a new group, with one job for each member."""
    with sessions() as db:
        group = Group(name="Chess Club")
        event = Event(
            group=group,
            title="Practice",
            location="Hall A",
            start_at=NOW + timedelta(hours=3),
            end_at=NOW + timedelta(hours=5),
        )
        change = EventChange(
            event=event, old_values={"location": "Room 204"}, new_values={"location": "Hall A"}
        )
        for number in range(members):
            user = User(
                name=f"user{number}", email=f"user{number}@uni.edu", password_hash="x",
                phone="+905551112233", sms_opt_in=True,
            )
            db.add(Membership(user=user, group=group))
            db.add(
                NotificationJob(
                    event=event, change=change, recipient=user, channel=channel,
                    **{"next_attempt_at": NOW, **job},
                )
            )
        db.commit()


def jobs(sessions) -> list[NotificationJob]:
    with sessions() as db:
        return list(db.scalars(select(NotificationJob).order_by(NotificationJob.id)))


def statuses(sessions) -> list[JobStatus]:
    return [job.status for job in jobs(sessions)]


def logs(sessions) -> list[tuple]:
    with sessions() as db:
        rows = db.scalars(select(DeliveryLog).order_by(DeliveryLog.id))
        return [(log.attempt_no, log.success, log.provider_id, log.error) for log in rows]


# ---------------- sending and retrying (SM-3) ----------------


@pytest.mark.parametrize(
    ("channel", "address"),
    [(Channel.EMAIL, "user0@uni.edu"), (Channel.SMS, "+905551112233")],
)
def test_due_job_is_sent_once_and_logged(sessions, make_worker, channel, address):
    queue_alerts(sessions, channel=channel)
    notifier = FakeNotifier()
    worker = make_worker(notifier)

    assert worker.run_round() == 1
    assert worker.run_round() == 0

    assert notifier.sent_to == [address]
    assert statuses(sessions) == [JobStatus.SENT]
    assert logs(sessions) == [(1, True, "msg-1", None)]


def test_failing_job_is_retried_after_10_and_30_seconds_then_fails(sessions, make_worker, clock):
    queue_alerts(sessions)
    notifier = FakeNotifier(lambda message: REFUSED)
    worker = make_worker(notifier)

    worker.run_round()
    assert statuses(sessions) == [JobStatus.RETRY_WAIT]
    for wait, attempts in [(10, 2), (30, 3)]:
        clock.advance(wait - 1)
        worker.run_round()
        assert len(notifier.sent_to) == attempts - 1  # too early
        clock.advance(1)
        worker.run_round()
        assert len(notifier.sent_to) == attempts

    clock.advance(3600)
    assert worker.run_round() == 0
    [job] = jobs(sessions)
    assert (job.status, job.attempts) == (JobStatus.FAILED, 3)
    assert job.last_error == "503 from provider"
    assert logs(sessions) == [(n, False, None, "503 from provider") for n in (1, 2, 3)]


def test_retry_can_succeed_and_keeps_the_last_error(sessions, make_worker, clock):
    queue_alerts(sessions)
    answers = iter([REFUSED, OK])
    worker = make_worker(FakeNotifier(lambda message: next(answers)))

    worker.run_round()
    clock.advance(10)
    worker.run_round()

    [job] = jobs(sessions)
    assert (job.status, job.last_error) == (JobStatus.SENT, "503 from provider")
    assert [log[:2] for log in logs(sessions)] == [(1, False), (2, True)]


def test_raising_notifier_is_a_failed_attempt_and_others_still_get_theirs(sessions, make_worker):
    queue_alerts(sessions, members=3)

    def respond(message):
        if message.to == "user1@uni.edu":
            raise TimeoutError("no answer")
        return OK

    make_worker(FakeNotifier(respond)).run_round()

    assert statuses(sessions) == [JobStatus.SENT, JobStatus.RETRY_WAIT, JobStatus.SENT]
    assert jobs(sessions)[1].last_error == "TimeoutError: no answer"
    assert (1, False, None, "TimeoutError: no answer") in logs(sessions)


def test_raising_composer_is_a_failed_attempt(sessions, make_worker):
    class BrokenComposer:
        def compose(self, *_args):
            raise ValueError("bad event")

    queue_alerts(sessions)
    notifier = FakeNotifier()

    make_worker(notifier, composer=BrokenComposer()).run_round()

    assert notifier.sent_to == []
    assert statuses(sessions) == [JobStatus.RETRY_WAIT]
    assert logs(sessions) == [(1, False, None, "ValueError: bad event")]


# ---------------- skipping ----------------


def leave(db):
    db.execute(delete(Membership))


def mute(db):
    db.scalars(select(Membership)).one().mute()


def opt_out(db):
    db.scalars(select(User)).one().opt_out_sms()


@pytest.mark.parametrize(
    ("happened", "channel", "status"),
    [
        (leave, Channel.EMAIL, JobStatus.SKIPPED),
        (mute, Channel.EMAIL, JobStatus.SKIPPED),
        (opt_out, Channel.SMS, JobStatus.SKIPPED),
        (opt_out, Channel.EMAIL, JobStatus.SENT),
    ],
)
def test_member_who_no_longer_wants_the_alert_is_skipped(
    sessions, make_worker, happened, channel, status
):
    queue_alerts(sessions, channel=channel)
    with sessions() as db:
        happened(db)
        db.commit()
    notifier = FakeNotifier()

    make_worker(notifier).run_round()

    assert statuses(sessions) == [status]
    assert len(notifier.sent_to) == len(logs(sessions)) == (status == JobStatus.SENT)


def test_member_of_another_group_only_is_skipped(sessions, make_worker):
    queue_alerts(sessions)
    with sessions() as db:
        db.scalars(select(Membership)).one().group = Group(name="Other")
        db.commit()

    make_worker(FakeNotifier()).run_round()

    assert statuses(sessions) == [JobStatus.SKIPPED]


def test_channel_that_is_off_is_skipped(sessions, make_worker):
    queue_alerts(sessions, channel=Channel.SMS)

    make_worker(None, notifiers={Channel.EMAIL: FakeNotifier()}).run_round()

    assert statuses(sessions) == [JobStatus.SKIPPED]


# ---------------- crashes, deletes and database trouble (NFR-7) ----------------


@pytest.mark.parametrize("attempts", [1, 3])
def test_job_cut_off_by_a_crash_is_sent_after_a_restart(sessions, make_worker, attempts):
    """Even on its last attempt: a possible duplicate is better than a lost alert."""
    queue_alerts(sessions, status=JobStatus.SENDING, attempts=attempts)
    notifier = FakeNotifier()

    make_worker(notifier).run_round()

    assert notifier.sent_to == ["user0@uni.edu"]
    assert statuses(sessions) == [JobStatus.SENT]
    assert logs(sessions) == [(attempts, True, "msg-1", None)]


def test_stop_waits_for_sends_in_progress_and_the_next_start_sends_the_rest(
    sessions, make_worker
):
    queue_alerts(sessions, members=40)
    ten_busy = threading.Barrier(11)
    release = threading.Event()

    def respond(message):
        ten_busy.wait(timeout=5)
        release.wait(timeout=5)
        return OK

    first = FakeNotifier(respond)
    worker = make_worker(first)
    worker.start()
    ten_busy.wait(timeout=5)
    stopper = threading.Thread(target=worker.stop)
    stopper.start()
    assert worker._stopping.wait(timeout=5)
    release.set()
    stopper.join(timeout=5)

    assert statuses(sessions).count(JobStatus.SENT) == len(first.sent_to) == 10

    second = FakeNotifier()
    make_worker(second).run_round()
    assert set(statuses(sessions)) == {JobStatus.SENT}
    assert len(second.sent_to) == 30  # nobody gets it twice after a clean stop
    assert {log[0] for log in logs(sessions)} == {1}


def test_account_deleted_during_the_send(sessions, make_worker):
    queue_alerts(sessions, members=2)

    def respond(message):
        if message.to == "user1@uni.edu":
            with sessions() as db:
                db.delete(db.scalar(select(User).where(User.email == message.to)))
                db.commit()
        return OK

    worker = make_worker(FakeNotifier(respond))
    worker.run_round()

    assert statuses(sessions) == [JobStatus.SENT]
    assert len(logs(sessions)) == 1
    assert worker.run_round() == 0


def test_new_job_that_reuses_the_id_of_a_deleted_one_is_still_sent(sessions, make_worker):
    queue_alerts(sessions)
    [old] = jobs(sessions)

    def respond(message):
        if len(notifier.sent_to) == 1:
            with sessions() as db:
                db.delete(db.get(User, old.recipient_id))
                db.commit()
            queue_alerts(sessions)
        return OK

    notifier = FakeNotifier(respond)
    worker = make_worker(notifier)
    worker.run_round()
    assert [(job.id, job.status) for job in jobs(sessions)] == [(old.id, JobStatus.PENDING)]

    worker.run_round()
    assert len(notifier.sent_to) == 2
    assert statuses(sessions) == [JobStatus.SENT]


def test_organizers_can_save_while_alerts_are_being_sent(sessions, database, make_worker):
    queue_alerts(sessions)

    def respond(message):
        # timeout=0: fails at once if the worker still holds a transaction.
        other = sqlite3.connect(database, timeout=0)
        with other:
            other.execute("UPDATE events SET title = 'Saved during the send'")
        other.close()
        return OK

    make_worker(FakeNotifier(respond)).run_round()

    assert statuses(sessions) == [JobStatus.SENT]
    with sessions() as db:
        assert db.scalars(select(Event)).one().title == "Saved during the send"


def test_result_that_could_not_be_saved_is_saved_later_without_a_second_send(
    sessions, make_worker
):
    queue_alerts(sessions)
    locked = False

    def session_factory():
        if locked:
            raise OperationalError("UPDATE", {}, Exception("database is locked"))
        return sessions()

    def respond(message):
        nonlocal locked
        locked = True
        return OK

    notifier = FakeNotifier(respond)
    worker = make_worker(notifier, session_factory=session_factory)
    worker.run_round()
    assert statuses(sessions) == [JobStatus.SENDING]

    locked = False
    worker.run_round()
    assert statuses(sessions) == [JobStatus.SENT]
    assert len(notifier.sent_to) == len(logs(sessions)) == 1


def test_worker_survives_a_round_that_fails(sessions, make_worker):
    queue_alerts(sessions)
    failures = iter([OperationalError("SELECT", {}, Exception("database is locked"))])
    sent = threading.Event()

    def session_factory():
        for error in failures:
            raise error
        return sessions()

    def respond(message):
        sent.set()
        return OK

    worker = make_worker(FakeNotifier(respond), session_factory=session_factory)
    worker.start()
    assert sent.wait(timeout=5)
    worker.stop()

    assert statuses(sessions) == [JobStatus.SENT]


# ---------------- speed (NFR-2) ----------------


def test_300_member_group_is_handed_over_in_time(sessions, make_worker):
    """NFR-2 allows 60 s with a provider that needs 0.5 s per call. This one
    needs 0.2 s, so the limit shrinks to 24 s. One by one would take 60 s."""

    def respond(message):
        time.sleep(0.2)
        return OK

    queue_alerts(sessions, members=300)
    notifier = FakeNotifier(respond)
    worker = make_worker(notifier)

    started = time.perf_counter()
    while worker.run_round():
        pass
    elapsed = time.perf_counter() - started

    assert statuses(sessions) == [JobStatus.SENT] * 300
    assert len(set(notifier.sent_to)) == len(notifier.sent_to) == 300
    assert elapsed < 12


def test_emails_go_out_before_sms(sessions, make_worker):
    queue_alerts(sessions, members=60, channel=Channel.SMS)
    email = FakeNotifier()
    sms = FakeNotifier()
    with sessions() as db:
        first = db.query(NotificationJob).first()
        db.add(
            NotificationJob(
                event_id=first.event_id,
                change_id=first.change_id,
                recipient_id=first.recipient_id,
                channel=Channel.EMAIL,
                next_attempt_at=NOW,
            )
        )
        db.commit()
    worker = make_worker(
        None, notifiers={Channel.EMAIL: email, Channel.SMS: sms}
    )

    worker.run_round()

    assert email.sent_to == ["user0@uni.edu"]


# ---------------- start-up ----------------


def worker_is_running() -> bool:
    return any(thread.name == "notification-worker" for thread in threading.enumerate())


def test_only_the_real_server_runs_the_worker(client):
    assert client.get("/health").status_code == 200
    assert not worker_is_running()  # `client` uses create_app(), as every API test does

    with TestClient(main.app):
        assert worker_is_running()
    assert not worker_is_running()


# ---------------- new-event calendar sync jobs (change_id=None) -------------


def test_new_event_calendar_sync_job_sends_email_with_ics(sessions, make_worker):
    with sessions() as db:
        group = Group(name="Chess Club")
        user = User(name="Mehmet", email="mehmet@uni.edu", password_hash="x")
        db.add(Membership(user=user, group=group, calendar_sync=True))
        event = Event(
            group=group,
            title="Practice",
            location="Room 204",
            start_at=NOW + timedelta(hours=24),
            end_at=NOW + timedelta(hours=26),
        )
        db.add(event)
        db.flush()
        db.add(
            NotificationJob(
                event_id=event.id,
                change_id=None,
                recipient_id=user.id,
                channel=Channel.EMAIL,
                next_attempt_at=NOW,
            )
        )
        db.commit()

    received = []
    notifier = FakeNotifier(lambda msg: (received.append(msg), OK)[1])
    worker = make_worker(notifier)

    assert worker.run_round() == 1
    assert statuses(sessions) == [JobStatus.SENT]
    assert len(received) == 1
    assert received[0].to == "mehmet@uni.edu"
    assert received[0].subject.startswith("New event: Practice")
    assert len(received[0].ics) == 1


def test_new_event_calendar_sync_job_skipped_when_sync_turned_off(sessions, make_worker):
    with sessions() as db:
        group = Group(name="Chess Club")
        user = User(name="Mehmet", email="mehmet@uni.edu", password_hash="x")
        db.add(Membership(user=user, group=group, calendar_sync=False))
        event = Event(
            group=group,
            title="Practice",
            location="Room 204",
            start_at=NOW + timedelta(hours=24),
            end_at=NOW + timedelta(hours=26),
        )
        db.add(event)
        db.flush()
        db.add(
            NotificationJob(
                event_id=event.id,
                change_id=None,
                recipient_id=user.id,
                channel=Channel.EMAIL,
                next_attempt_at=NOW,
            )
        )
        db.commit()

    notifier = FakeNotifier()
    worker = make_worker(notifier)

    assert worker.run_round() == 1
    assert statuses(sessions) == [JobStatus.SKIPPED]
    assert notifier.sent_to == []


def test_new_event_calendar_sync_job_skipped_when_event_is_canceled(sessions, make_worker):
    with sessions() as db:
        group = Group(name="Chess Club")
        user = User(name="Mehmet", email="mehmet@uni.edu", password_hash="x")
        db.add(Membership(user=user, group=group, calendar_sync=True))
        event = Event(
            group=group,
            title="Practice",
            location="Room 204",
            start_at=NOW + timedelta(hours=24),
            end_at=NOW + timedelta(hours=26),
            status=EventStatus.CANCELED,
        )
        db.add(event)
        db.flush()
        db.add(
            NotificationJob(
                event_id=event.id,
                change_id=None,
                recipient_id=user.id,
                channel=Channel.EMAIL,
                next_attempt_at=NOW,
            )
        )
        db.commit()

    notifier = FakeNotifier()
    worker = make_worker(notifier)

    assert worker.run_round() == 1
    assert statuses(sessions) == [JobStatus.SKIPPED]
    assert notifier.sent_to == []
