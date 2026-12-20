"""Unit tests for GroupService (FR-5, FR-6)."""

import pytest

from app.models import PASSCODE_ALPHABET, PASSCODE_LENGTH, Role, User
from app.services import group_service
from app.services.group_service import GroupNotFound, GroupService


@pytest.fixture
def service(db):
    return GroupService(db)


def make_user(db, email: str) -> User:
    user = User(name="User", email=email, password_hash="x")
    db.add(user)
    db.commit()
    return user


@pytest.fixture
def ayse(db):
    return make_user(db, "ayse@uni.edu")


@pytest.fixture
def mehmet(db):
    return make_user(db, "mehmet@uni.edu")


# ---------------- create ----------------


def test_create_makes_creator_organizer(service, ayse):
    membership = service.create(ayse, "Chess Club")

    assert membership.role == Role.ORGANIZER
    assert membership.user_id == ayse.id
    assert membership.group.name == "Chess Club"
    assert membership.group.organizers() == [ayse]


def test_passcode_is_six_characters_from_alphabet(service, ayse):
    passcode = service.create(ayse, "Chess Club").group.passcode

    assert len(passcode) == PASSCODE_LENGTH == 6
    assert set(passcode) <= set(PASSCODE_ALPHABET)


def test_two_groups_get_different_passcode_and_invite_token(service, ayse):
    first = service.create(ayse, "Chess Club").group
    second = service.create(ayse, "Book Club").group

    assert first.passcode != second.passcode
    assert first.invite_token != second.invite_token


def test_passcode_already_in_use_is_not_reused(service, ayse, monkeypatch):
    taken = service.create(ayse, "Chess Club").group.passcode
    real = group_service.new_passcode
    generated = iter([taken])
    monkeypatch.setattr(group_service, "new_passcode", lambda: next(generated, None) or real())

    second = service.create(ayse, "Book Club").group

    assert second.passcode != taken
    assert len(second.passcode) == PASSCODE_LENGTH


# ---------------- list_for / get_for ----------------


def test_list_for_returns_only_my_groups_in_creation_order(service, ayse, mehmet):
    service.create(ayse, "Chess Club")
    service.create(mehmet, "Hiking")
    service.create(ayse, "Book Club")

    names = [m.group.name for m in service.list_for(ayse)]

    assert names == ["Chess Club", "Book Club"]


def test_get_for_returns_my_membership(service, ayse):
    group = service.create(ayse, "Chess Club").group

    membership = service.get_for(ayse, group.id)

    assert membership.group.id == group.id
    assert membership.role == Role.ORGANIZER


def test_get_for_raises_for_non_member(service, ayse, mehmet):
    group = service.create(ayse, "Chess Club").group

    with pytest.raises(GroupNotFound):
        service.get_for(mehmet, group.id)


def test_get_for_raises_for_missing_group(service, ayse):
    with pytest.raises(GroupNotFound):
        service.get_for(ayse, 999)
