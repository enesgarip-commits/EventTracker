"""Unit tests for the domain model methods (SDD CD-1).

These are pure in-memory objects: no database or HTTP is needed.
"""

from datetime import datetime, timedelta

from app.models import (
    PASSCODE_ALPHABET,
    Event,
    EventChange,
    Group,
    Membership,
    Role,
    User,
)

NOW = datetime(2026, 12, 1, 10, 0)


def make_event(start_in_hours: float, duration_hours: float = 2) -> Event:
    start = NOW + timedelta(hours=start_in_hours)
    return Event(
        title="CS101 Lecture",
        start_at=start,
        end_at=start + timedelta(hours=duration_hours),
        location="A-101",
    )


def make_group_with(*members: tuple[str, Role, bool]) -> Group:
    group = Group(name="CS101")
    for name, role, muted in members:
        group.memberships.append(
            Membership(user=User(name=name, email=f"{name}@uni.edu"), role=role, muted=muted)
        )
    return group


# ---------------- Group ----------------


def test_regenerate_passcode_replaces_code_and_invite_link():
    group = Group(name="CS101", passcode="AAAAAA", invite_token="old-token")

    new_code = group.regenerate_passcode()

    assert new_code == group.passcode
    assert group.passcode != "AAAAAA"
    assert group.invite_token != "old-token"  # FR-8: old link disabled
    assert len(new_code) == 6 and all(c in PASSCODE_ALPHABET for c in new_code)


def test_alert_recipients_excludes_muted_members():
    group = make_group_with(
        ("ali", Role.ORGANIZER, False),
        ("ayse", Role.MEMBER, False),
        ("mehmet", Role.MEMBER, True),  # muted
    )
    names = {u.name for u in group.alert_recipients()}
    assert names == {"ali", "ayse"}


def test_organizers_returns_only_organizers():
    group = make_group_with(("ali", Role.ORGANIZER, False), ("ayse", Role.MEMBER, False))
    assert [u.name for u in group.organizers()] == ["ali"]


def test_membership_promote_and_mute():
    m = Membership(role=Role.MEMBER, muted=False)
    m.promote()
    m.mute()
    assert m.role == Role.ORGANIZER and m.muted is True
    m.demote()
    m.unmute()
    assert m.role == Role.MEMBER and m.muted is False


# ---------------- Event ----------------


def test_starts_within_24h_true_for_event_tomorrow_morning():
    assert make_event(start_in_hours=20).starts_within(24, now=NOW) is True


def test_starts_within_24h_false_for_event_in_two_days():
    assert make_event(start_in_hours=48).starts_within(24, now=NOW) is False


def test_starts_within_false_for_event_already_started():
    assert make_event(start_in_hours=-1).starts_within(24, now=NOW) is False


def test_event_visible_until_its_end_time():
    event = make_event(start_in_hours=-1, duration_hours=2)  # ends in 1 h
    assert event.is_visible(now=NOW) is True
    assert event.is_visible(now=NOW + timedelta(hours=2)) is False


# ---------------- EventChange ----------------


def test_location_change_is_notifiable():
    change = EventChange(old_values={"location": "A-101"}, new_values={"location": "B-202"})
    assert change.is_notifiable() is True


def test_title_only_change_is_not_notifiable():
    # FR-22: no alert for title/description-only edits
    change = EventChange(
        old_values={"title": "Lecture"}, new_values={"title": "Lecture 5", "description": "x"}
    )
    assert change.is_notifiable() is False


def test_change_summary_shows_old_and_new_value():
    change = EventChange(old_values={"location": "A-101"}, new_values={"location": "B-202"})
    assert change.summary() == "location: A-101 -> B-202"


# ---------------- User ----------------


def test_opt_out_sms_deletes_phone_number():
    user = User(name="ayse", email="ayse@uni.edu")
    user.opt_in_sms("+905551112233")
    user.opt_out_sms()
    assert user.phone is None and user.sms_opt_in is False
