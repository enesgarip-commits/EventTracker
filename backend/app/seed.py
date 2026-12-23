"""Fill the database with demo data (issue #10, NFR-8).

Run from the backend/ folder:
    python -m app.seed            # add demo data to an empty database
    python -m app.seed --reset    # delete EVERYTHING first, then add demo data

Every demo account uses the password printed at the end. Times are relative
to now, so the demo always shows upcoming events.
"""

import argparse
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Event,
    EventChange,
    EventSeries,
    EventStatus,
    Group,
    Membership,
    Role,
    User,
    utcnow,
)
from app.security import PasswordHasher

DEMO_PASSWORD = "Demo1234"
# Reserved for examples, so an alert can never reach a real mailbox.
DEMO_DOMAIN = "example.com"
# Turkey stays on UTC+3 all year, so demo times read as local times there.
LOCAL_OFFSET = timedelta(hours=3)
WEEKLY_OCCURRENCES = 8


class SeedAlreadyApplied(Exception):
    pass


@dataclass
class SeedSummary:
    users: list[User] = field(default_factory=list)
    groups: list[Group] = field(default_factory=list)
    events: list[Event] = field(default_factory=list)
    changes: list[EventChange] = field(default_factory=list)


def local_time(day: datetime, hour: int, minute: int = 0) -> datetime:
    """A local (UTC+3) wall-clock time on `day`, stored as naive UTC."""
    local = day.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return local - LOCAL_OFFSET


def seed(db: Session, now: datetime | None = None) -> SeedSummary:
    """Add demo users, groups, events and changes. Refuses to run twice."""
    if db.scalar(select(User.id).where(User.email.endswith(f"@{DEMO_DOMAIN}"))):
        raise SeedAlreadyApplied(
            "Demo data is already there. Use --reset to start from scratch."
        )

    now = now or utcnow()
    today = (now + LOCAL_OFFSET).replace(hour=0, minute=0, second=0, microsecond=0)
    summary = SeedSummary()
    password_hash = PasswordHasher().hash(DEMO_PASSWORD)

    def user(name: str, email: str) -> User:
        account = User(
            name=name, email=f"{email}@{DEMO_DOMAIN}", password_hash=password_hash
        )
        db.add(account)
        summary.users.append(account)
        return account

    ayse = user("Ayşe Yılmaz", "ayse")
    mehmet = user("Mehmet Demir", "mehmet")
    zeynep = user("Zeynep Kaya", "zeynep")
    can = user("Can Öztürk", "can")

    def group(
        name: str, passcode: str, members: list[tuple[User, Role, bool]]
    ) -> Group:
        new_group = Group(name=name, passcode=passcode)
        for member, role, muted in members:
            db.add(Membership(user=member, group=new_group, role=role, muted=muted))
        summary.groups.append(new_group)
        return new_group

    chess = group(
        "Chess Club",
        "CHESS1",
        [
            (ayse, Role.ORGANIZER, False),
            (mehmet, Role.MEMBER, False),
            (zeynep, Role.MEMBER, True),  # muted: sees events, gets no alerts
        ],
    )
    cs101 = group(
        "CS101 Lecture",
        "CS1010",
        [
            (mehmet, Role.ORGANIZER, False),
            (ayse, Role.ORGANIZER, False),
            (zeynep, Role.MEMBER, False),
            (can, Role.MEMBER, False),
        ],
    )

    def event(
        target: Group, title: str, start: datetime, hours: float, location: str
    ) -> Event:
        new_event = Event(
            group=target,
            title=title,
            start_at=start,
            end_at=start + timedelta(hours=hours),
            location=location,
            status=EventStatus.ON_TIME,
            sequence=0,
        )
        db.add(new_event)
        summary.events.append(new_event)
        return new_event

    def change(target: Event, by: User, reason: str, **new_values) -> None:
        """Apply a change and record it in the event's history (FR-16)."""
        old_values = {}
        for name, value in new_values.items():
            old_values[name] = _as_json(getattr(target, name))
            setattr(target, name, value)
        target.sequence += 1
        record = EventChange(
            event=target,
            changed_by=by,
            old_values=old_values,
            new_values={name: _as_json(value) for name, value in new_values.items()},
            reason=reason,
            changed_at=now,
        )
        db.add(record)
        summary.changes.append(record)

    # One-off Chess Club events: one of each status.
    event(
        chess,
        "Weekly practice games",
        local_time(today + timedelta(days=1), 18),
        2,
        "Student Center, Room 204",
    )
    tournament = event(
        chess,
        "Spring tournament",
        local_time(today + timedelta(days=3), 14),
        4,
        "Library, Hall B",
    )
    change(
        tournament,
        ayse,
        "The hall is booked until 14:30",
        start_at=tournament.start_at + timedelta(minutes=30),
        status=EventStatus.DELAYED,
    )
    lecture_night = event(
        chess,
        "Guest lecture: endgames",
        local_time(today + timedelta(days=5), 19),
        1.5,
        "Engineering Building, A101",
    )
    change(
        lecture_night,
        ayse,
        "More people signed up than A101 can hold",
        location="Main Auditorium",
        status=EventStatus.MOVED,
    )
    picnic = event(
        chess,
        "Club picnic",
        local_time(today + timedelta(days=6), 12),
        3,
        "Campus Park",
    )
    change(picnic, ayse, "Rain is forecast", status=EventStatus.CANCELED)
    # Ended yesterday: hidden from upcoming lists (FR-15).
    event(
        chess,
        "Beginners' workshop",
        local_time(today - timedelta(days=1), 17),
        2,
        "Student Center, Room 204",
    )

    # A weekly CS101 lecture with one moved occurrence (FR-17, FR-18).
    first = today + timedelta(days=(7 - today.weekday()) % 7 or 7)  # next Monday
    series = EventSeries(
        group=cs101,
        weekday=first.weekday(),
        first_date=local_time(first, 9),
        until=local_time(first + timedelta(weeks=WEEKLY_OCCURRENCES - 1), 9),
    )
    db.add(series)
    for week in range(WEEKLY_OCCURRENCES):
        occurrence = event(
            cs101,
            "CS101: Introduction to Programming",
            local_time(first + timedelta(weeks=week), 9),
            2,
            "Lecture Hall D1",
        )
        occurrence.series = series
        if week == 1:
            change(
                occurrence,
                mehmet,
                "D1 is closed for maintenance this week",
                location="Lecture Hall D3",
                status=EventStatus.MOVED,
            )

    db.commit()
    return summary


def _as_json(value):
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, EventStatus):
        return value.value
    return value


def _print_summary(summary: SeedSummary) -> None:
    print(
        f"Added {len(summary.users)} users, {len(summary.groups)} groups, "
        f"{len(summary.events)} events and {len(summary.changes)} changes.\n"
    )
    print(f"Log in with any of these (password: {DEMO_PASSWORD}):")
    for account in summary.users:
        print(f"  {account.email:<20} {account.name}")
    print("\nGroup passcodes:")
    for group in summary.groups:
        print(f"  {group.passcode}  {group.name}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Fill the database with demo data.")
    parser.add_argument(
        "--reset", action="store_true", help="delete all data first (cannot be undone)"
    )
    args = parser.parse_args(argv)

    from app.database import Base, SessionLocal, engine

    if args.reset:
        Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        try:
            summary = seed(db)
        except SeedAlreadyApplied as exc:
            raise SystemExit(str(exc)) from exc
    _print_summary(summary)


if __name__ == "__main__":
    main()
