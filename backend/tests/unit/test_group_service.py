"""Unit tests for GroupService (FR-5 to FR-10)."""

import pytest

from app.models import PASSCODE_ALPHABET, PASSCODE_LENGTH, Group, Membership, Role, User
from app.security import RateLimiter
from app.services import group_service
from app.services.group_service import (
    AccountDeletionBlocked,
    GroupNotFound,
    GroupService,
    JoinCodeNotFound,
    JoinLocked,
    LastOrganizer,
    MemberNotFound,
    NotOrganizer,
)


@pytest.fixture
def service(db):
    return GroupService(db, RateLimiter(db))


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


# ---------------- join (FR-7) ----------------


def test_join_by_passcode_adds_member(service, ayse, mehmet):
    group = service.create(ayse, "Chess Club").group

    membership = service.join(mehmet, passcode=group.passcode)

    assert membership.role == Role.MEMBER
    assert [m.group.id for m in service.list_for(mehmet)] == [group.id]


def test_join_by_invite_token_adds_member(service, ayse, mehmet):
    group = service.create(ayse, "Chess Club").group

    membership = service.join(mehmet, invite_token=group.invite_token)

    assert membership.group.id == group.id
    assert membership.role == Role.MEMBER


def test_join_with_unknown_code_raises(service, mehmet):
    with pytest.raises(JoinCodeNotFound):
        service.join(mehmet, passcode="ZZZZZZ")
    with pytest.raises(JoinCodeNotFound):
        service.join(mehmet, invite_token="nope")


def test_join_twice_keeps_one_membership(service, db, ayse, mehmet):
    group = service.create(ayse, "Chess Club").group

    first = service.join(mehmet, passcode=group.passcode)
    second = service.join(mehmet, passcode=group.passcode)

    assert second.id == first.id
    assert db.query(Membership).filter_by(user_id=mehmet.id).count() == 1


def test_organizer_joining_own_group_stays_organizer(service, ayse):
    group = service.create(ayse, "Chess Club").group

    assert service.join(ayse, passcode=group.passcode).role == Role.ORGANIZER


def test_five_wrong_codes_lock_joining(service, ayse, mehmet):
    group = service.create(ayse, "Chess Club").group
    for _ in range(5):
        with pytest.raises(JoinCodeNotFound):
            service.join(mehmet, passcode="ZZZZZZ")

    with pytest.raises(JoinLocked):
        service.join(mehmet, passcode=group.passcode)
    assert service.join(ayse, passcode=group.passcode).role == Role.ORGANIZER


def test_known_passcode_does_not_allow_more_guesses(service, ayse, mehmet):
    own = service.create(mehmet, "My group").group
    group = service.create(ayse, "Chess Club").group
    for _ in range(4):
        with pytest.raises(JoinCodeNotFound):
            service.join(mehmet, passcode="ZZZZZZ")
    service.join(mehmet, passcode=own.passcode)

    with pytest.raises(JoinCodeNotFound):
        service.join(mehmet, passcode="ZZZZZZ")

    with pytest.raises(JoinLocked):
        service.join(mehmet, passcode=group.passcode)


# ---------------- managing a group (FR-8, FR-9) ----------------


@pytest.fixture
def chess(service, ayse, mehmet):
    """Ayse organizes the group; Mehmet is a plain member."""
    group = service.create(ayse, "Chess Club").group
    service.join(mehmet, passcode=group.passcode)
    return group


def test_ensure_other_organizer_raises_for_sole_organizer(service, ayse, chess):
    with pytest.raises(LastOrganizer):
        service.ensure_other_organizer(service.get_for(ayse, chess.id))


def test_ensure_other_organizer_passes_with_two_organizers(service, ayse, mehmet, chess):
    service.set_role(ayse, chess.id, mehmet.id, Role.ORGANIZER)

    service.ensure_other_organizer(service.get_for(ayse, chess.id))


def test_ensure_other_organizer_passes_for_plain_member(service, mehmet, chess):
    service.ensure_other_organizer(service.get_for(mehmet, chess.id))


def test_regenerate_passcode_keeps_members(service, ayse, mehmet, chess):
    old = (chess.passcode, chess.invite_token)

    service.regenerate_passcode(ayse, chess.id)

    assert (chess.passcode, chess.invite_token) != old
    assert service.get_for(mehmet, chess.id).role == Role.MEMBER


def test_manage_operations_reject_plain_member(service, mehmet, chess):
    with pytest.raises(NotOrganizer):
        service.regenerate_passcode(mehmet, chess.id)
    with pytest.raises(NotOrganizer):
        service.list_members(mehmet, chess.id)
    with pytest.raises(NotOrganizer):
        service.set_role(mehmet, chess.id, mehmet.id, Role.ORGANIZER)


def test_manage_operations_hide_group_from_outsider(service, db, chess):
    outsider = make_user(db, "zeynep@uni.edu")

    with pytest.raises(GroupNotFound):
        service.list_members(outsider, chess.id)


def test_set_role_raises_for_non_member_target(service, db, ayse, chess):
    outsider = make_user(db, "zeynep@uni.edu")

    with pytest.raises(MemberNotFound):
        service.set_role(ayse, chess.id, outsider.id, Role.ORGANIZER)


def test_list_members_in_join_order(service, ayse, mehmet, chess):
    assert [m.user_id for m in service.list_members(ayse, chess.id)] == [ayse.id, mehmet.id]


def test_release_account_refused_changes_nothing(service, db, ayse, chess):
    solo = service.create(ayse, "Hiking").group

    with pytest.raises(AccountDeletionBlocked):
        service.release_account(ayse)
    db.commit()

    assert db.get(Group, solo.id) is not None
    assert [m.group.name for m in service.list_for(ayse)] == ["Chess Club", "Hiking"]


# ---------------- mute and leave (FR-10) ----------------


def test_set_muted_mutes_and_unmutes(service, mehmet, chess):
    assert service.set_muted(mehmet, chess.id, True).muted is True
    assert chess.alert_recipients() == [chess.organizers()[0]]

    assert service.set_muted(mehmet, chess.id, False).muted is False
    assert mehmet in chess.alert_recipients()


def test_set_muted_for_non_member_raises(service, db, chess):
    zeynep = make_user(db, "zeynep@uni.edu")

    with pytest.raises(GroupNotFound):
        service.set_muted(zeynep, chess.id, True)


def test_leave_removes_membership(service, db, mehmet, chess):
    service.leave(mehmet, chess.id)

    assert service.list_for(mehmet) == []
    assert db.get(Group, chess.id) is not None


def test_last_organizer_cannot_leave(service, ayse, chess):
    with pytest.raises(LastOrganizer):
        service.leave(ayse, chess.id)

    assert service.get_for(ayse, chess.id).role == Role.ORGANIZER


def test_organizer_can_leave_when_another_organizer_exists(service, ayse, mehmet, chess):
    service.set_role(ayse, chess.id, mehmet.id, Role.ORGANIZER)

    service.leave(ayse, chess.id)

    assert service.list_for(ayse) == []
    assert service.get_for(mehmet, chess.id).role == Role.ORGANIZER


def test_only_member_leaving_deletes_group(service, db, ayse):
    group = service.create(ayse, "Hiking").group

    service.leave(ayse, group.id)

    assert db.get(Group, group.id) is None
    assert db.query(Membership).count() == 0


def test_leave_for_non_member_raises(service, db, chess):
    zeynep = make_user(db, "zeynep@uni.edu")

    with pytest.raises(GroupNotFound):
        service.leave(zeynep, chess.id)
