"""Requests that arrive at the same moment, each with its own database session."""

import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy.orm import sessionmaker

from app.database import Base, make_engine
from app.models import Group, Membership, Role, User
from app.security import PasswordHasher, RateLimiter, TokenService
from app.services.auth_service import (
    AuthService,
    EmailAlreadyExists,
    InvalidCredentials,
    LoginLocked,
)
from app.services.group_service import (
    AccountDeletionBlocked,
    GroupService,
    JoinCodeNotFound,
    LastOrganizer,
)

SECRET = "test-secret-key-that-is-at-least-32-bytes"
EXPECTED_ERRORS = (
    AccountDeletionBlocked,
    EmailAlreadyExists,
    InvalidCredentials,
    LastOrganizer,
    LoginLocked,
)


@pytest.fixture
def sessions(tmp_path):
    engine = make_engine(f"sqlite:///{(tmp_path / 'test.db').as_posix()}", pool_size=20)
    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    engine.dispose()


@pytest.fixture
def at_once(sessions):
    """Run `action(db, number)` in `count` threads that start together, and
    return what each one returned or the type of its expected error."""

    def run(count, action):
        ready = Barrier(count)

        def one(number):
            with sessions() as db:
                ready.wait(timeout=5)
                try:
                    return action(db, number)
                except EXPECTED_ERRORS as exc:
                    return type(exc)

        with ThreadPoolExecutor(count) as pool:
            return list(pool.map(one, range(count)))

    return run


def slow(function):
    """Leave the other threads time to act on the same state."""

    def wrapped(*args):
        result = function(*args)
        time.sleep(0.2)
        return result

    return wrapped


@pytest.fixture
def chess(sessions):
    """A group with two organizers; returns its id and their ids."""
    with sessions() as db:
        users = [User(name="U", email=f"{n}@uni.edu", password_hash="x") for n in range(2)]
        group = Group(name="Chess Club", passcode="ABC234")
        db.add_all([Membership(user=u, group=group, role=Role.ORGANIZER) for u in users])
        db.commit()
        return group.id, [u.id for u in users]


def test_same_sign_up_twice_creates_one_account(sessions, at_once, monkeypatch):
    monkeypatch.setattr(AuthService, "_find_by_email", slow(AuthService._find_by_email))

    def sign_up(db, _number):
        service = AuthService(db, PasswordHasher(), TokenService(SECRET), RateLimiter(db))
        return service.register("Ayse", "ayse@uni.edu", "secret123").email

    results = at_once(3, sign_up)

    assert results.count("ayse@uni.edu") == 1
    assert results.count(EmailAlreadyExists) == 2


def test_same_join_twice_creates_one_membership(sessions, at_once, chess, monkeypatch):
    group_id, _ = chess
    with sessions() as db:
        user = User(name="Zeynep", email="zeynep@uni.edu", password_hash="x")
        db.add(user)
        db.commit()
    find = GroupService._find_membership
    monkeypatch.setattr(GroupService, "_find_membership", slow(find))

    def join(db, _number):
        service = GroupService(db, RateLimiter(db))
        return service.join(db.get(User, user.id), passcode="ABC234").group_id

    assert at_once(3, join) == [group_id] * 3
    with sessions() as db:
        assert db.query(Membership).filter_by(user_id=user.id).count() == 1


def test_joining_a_group_that_was_just_deleted(sessions, chess, monkeypatch):
    group_id, _ = chess
    find = GroupService._find_membership

    def delete_first(self, *ids):
        with sessions() as other:
            if (group := other.get(Group, group_id)) is not None:
                other.delete(group)
                other.commit()
        return find(self, *ids)

    with sessions() as db:
        user = User(name="Zeynep", email="zeynep@uni.edu", password_hash="x")
        db.add(user)
        db.commit()
        monkeypatch.setattr(GroupService, "_find_membership", delete_first)
        with pytest.raises(JoinCodeNotFound):
            GroupService(db, RateLimiter(db)).join(user, passcode="ABC234")


@pytest.mark.parametrize("action", ["leave", "demote", "delete account"])
def test_one_of_two_organizers_always_stays(sessions, at_once, chess, monkeypatch, action):
    group_id, organizers = chess
    with sessions() as db:
        member = User(name="Zeynep", email="zeynep@uni.edu", password_hash="x")
        db.add(Membership(user=member, group=db.get(Group, group_id)))
        db.commit()
    check = GroupService.ensure_other_organizer
    monkeypatch.setattr(GroupService, "ensure_other_organizer", slow(check))

    def act(db, number):
        service = GroupService(db, RateLimiter(db))
        user = db.get(User, organizers[number])
        if action == "leave":
            service.leave(user, group_id)
        elif action == "demote":
            service.set_role(user, group_id, user.id, Role.MEMBER)
        else:
            service.release_account(user)
            db.delete(user)
            db.commit()

    results = at_once(2, act)

    refused = AccountDeletionBlocked if action == "delete account" else LastOrganizer
    assert results.count(None) == results.count(refused) == 1
    with sessions() as db:
        assert len(db.get(Group, group_id).organizers()) == 1


def test_logins_at_once_check_at_most_five_passwords(sessions, at_once, monkeypatch):
    monkeypatch.setattr(RateLimiter, "_recent_failures", slow(RateLimiter._recent_failures))

    def log_in(db, _number):
        service = AuthService(db, PasswordHasher(), TokenService(SECRET), RateLimiter(db))
        service.authenticate("ayse@uni.edu", "wrong123")

    results = at_once(8, log_in)

    assert results.count(InvalidCredentials) == 5
    assert results.count(LoginLocked) == 3
