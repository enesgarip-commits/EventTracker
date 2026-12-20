"""API tests for the /groups endpoints, through real HTTP requests."""

import pytest

from app.models import Membership, Role, User


def signup(client, email: str) -> dict:
    body = {"name": "User", "email": email, "password": "secret123"}
    token = client.post("/auth/signup", json=body).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def ayse(client):
    return signup(client, "ayse@uni.edu")


@pytest.fixture
def mehmet(client):
    return signup(client, "mehmet@uni.edu")


def create_group(client, headers: dict, name: str = "Chess Club") -> dict:
    return client.post("/groups", json={"name": name}, headers=headers).json()


# ---------------- POST /groups ----------------


def test_create_group_returns_201_with_organizer_role_and_passcode(client, ayse):
    response = client.post("/groups", json={"name": "  Chess Club "}, headers=ayse)

    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "Chess Club"
    assert body["role"] == "ORGANIZER"
    assert len(body["passcode"]) == 6
    assert body["invite_token"]


@pytest.mark.parametrize("name", ["", "   "], ids=["empty", "whitespace"])
def test_create_group_rejects_blank_name(client, ayse, name):
    response = client.post("/groups", json={"name": name}, headers=ayse)
    assert response.status_code == 422


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("post", "/groups"),
        ("get", "/groups"),
        ("get", "/groups/1"),
        ("post", "/groups/join"),
        ("post", "/groups/1/passcode"),
        ("get", "/groups/1/members"),
        ("patch", "/groups/1/members/1"),
        ("patch", "/groups/1/membership"),
        ("delete", "/groups/1/membership"),
    ],
)
def test_group_endpoints_require_token(client, method, path):
    body = {"name": "Chess Club", "passcode": "ABCDEF", "role": "MEMBER", "muted": True}
    response = client.request(method.upper(), path, json=body)
    assert response.status_code == 401


# ---------------- GET /groups ----------------


def test_list_shows_only_my_groups(client, ayse, mehmet):
    create_group(client, ayse, "Chess Club")
    create_group(client, mehmet, "Hiking")

    response = client.get("/groups", headers=ayse)

    assert response.status_code == 200
    assert [(g["name"], g["role"]) for g in response.json()] == [
        ("Chess Club", "ORGANIZER")
    ]


# ---------------- GET /groups/{id} ----------------


def test_organizer_sees_passcode_and_invite_token(client, ayse):
    created = create_group(client, ayse)

    response = client.get(f"/groups/{created['id']}", headers=ayse)

    assert response.status_code == 200
    assert response.json()["passcode"] == created["passcode"]
    assert response.json()["invite_token"] == created["invite_token"]


def test_member_does_not_see_passcode_or_invite_token(client, db, ayse, mehmet):
    created = create_group(client, ayse)
    # Joining is issue #12, so add the membership directly.
    member = db.query(User).filter_by(email="mehmet@uni.edu").one()
    db.add(Membership(user_id=member.id, group_id=created["id"], role=Role.MEMBER))
    db.commit()

    response = client.get(f"/groups/{created['id']}", headers=mehmet)

    assert response.status_code == 200
    body = response.json()
    assert body["role"] == "MEMBER"
    assert body["name"] == "Chess Club"
    assert body["passcode"] is None
    assert body["invite_token"] is None


def test_non_member_gets_404(client, ayse, mehmet):
    created = create_group(client, ayse)

    response = client.get(f"/groups/{created['id']}", headers=mehmet)

    assert response.status_code == 404
    assert response.json() == {"detail": "Group not found"}


def test_missing_group_gets_404(client, ayse):
    response = client.get("/groups/999", headers=ayse)

    assert response.status_code == 404
    assert response.json() == {"detail": "Group not found"}


# ---------------- POST /groups/join (FR-7) ----------------


def join(client, headers: dict, **code: str):
    return client.post("/groups/join", json=code, headers=headers)


def test_join_by_passcode_returns_member_without_passcode(client, ayse, mehmet):
    created = create_group(client, ayse)

    response = join(client, mehmet, passcode=created["passcode"])

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == created["id"]
    assert body["role"] == "MEMBER"
    assert body["passcode"] is None
    assert body["invite_token"] is None


def test_join_accepts_lowercase_passcode_with_spaces(client, ayse, mehmet):
    created = create_group(client, ayse)

    response = join(client, mehmet, passcode=f"  {created['passcode'].lower()} ")

    assert response.status_code == 200
    assert response.json()["id"] == created["id"]


def test_join_by_invite_token(client, ayse, mehmet):
    created = create_group(client, ayse)

    response = join(client, mehmet, invite_token=created["invite_token"])

    assert response.status_code == 200
    assert response.json()["role"] == "MEMBER"


def test_joined_group_appears_in_my_groups(client, ayse, mehmet):
    created = create_group(client, ayse)
    join(client, mehmet, passcode=created["passcode"])

    response = client.get("/groups", headers=mehmet)

    assert [(g["id"], g["role"]) for g in response.json()] == [
        (created["id"], "MEMBER")
    ]


@pytest.mark.parametrize(
    ("code", "message"),
    [
        ({"passcode": "ZZZZZZ"}, "Passcode not found"),
        ({"invite_token": "no-such-token"}, "Invite link not found"),
    ],
    ids=["passcode", "invite_token"],
)
def test_join_with_unknown_code_gets_404(client, mehmet, code, message):
    response = join(client, mehmet, **code)

    assert response.status_code == 404
    assert response.json() == {"detail": message}


def test_sixth_try_after_five_wrong_passcodes_is_locked(client, ayse, mehmet):
    created = create_group(client, ayse)
    for _ in range(5):
        assert join(client, mehmet, passcode="ZZZZZZ").status_code == 404

    response = join(client, mehmet, passcode=created["passcode"])

    assert response.status_code == 429
    assert response.json() == {
        "detail": "Too many wrong passcodes. Try again in 15 minutes."
    }


def test_lockout_does_not_affect_another_user(client, ayse, mehmet):
    created = create_group(client, ayse)
    for _ in range(5):
        join(client, mehmet, passcode="ZZZZZZ")
    zeynep = signup(client, "zeynep@uni.edu")

    response = join(client, zeynep, passcode=created["passcode"])

    assert response.status_code == 200


def test_joining_twice_is_a_no_op(client, ayse, mehmet):
    created = create_group(client, ayse)

    first = join(client, mehmet, passcode=created["passcode"])
    second = join(client, mehmet, passcode=created["passcode"])

    assert first.status_code == second.status_code == 200
    assert [g["id"] for g in client.get("/groups", headers=mehmet).json()] == [
        created["id"]
    ]


def test_organizer_joining_own_group_stays_organizer(client, ayse):
    created = create_group(client, ayse)

    response = join(client, ayse, passcode=created["passcode"])

    assert response.status_code == 200
    assert response.json()["role"] == "ORGANIZER"
    assert response.json()["passcode"] == created["passcode"]


@pytest.mark.parametrize(
    "body",
    [{}, {"passcode": "ABCDEF", "invite_token": "token"}],
    ids=["neither", "both"],
)
def test_join_needs_exactly_one_code(client, mehmet, body):
    response = client.post("/groups/join", json=body, headers=mehmet)
    assert response.status_code == 422


# ---------------- managing a group (FR-8, FR-9) ----------------


def user_id(client, headers: dict) -> int:
    return client.get("/auth/me", headers=headers).json()["id"]


def set_role(client, headers: dict, group_id: int, target_id: int, role: str):
    return client.patch(
        f"/groups/{group_id}/members/{target_id}", json={"role": role}, headers=headers
    )


@pytest.fixture
def chess(client, ayse, mehmet) -> dict:
    """Ayse organizes Chess Club; Mehmet is a plain member."""
    created = create_group(client, ayse)
    join(client, mehmet, passcode=created["passcode"])
    return created


def test_regenerate_replaces_passcode_and_invite_token(client, ayse, mehmet, chess):
    response = client.post(f"/groups/{chess['id']}/passcode", headers=ayse)

    assert response.status_code == 200
    body = response.json()
    assert body["passcode"] != chess["passcode"]
    assert body["invite_token"] != chess["invite_token"]
    assert len(body["passcode"]) == 6

    zeynep = signup(client, "zeynep@uni.edu")
    assert join(client, zeynep, passcode=chess["passcode"]).status_code == 404
    assert join(client, zeynep, invite_token=chess["invite_token"]).status_code == 404
    assert join(client, zeynep, passcode=body["passcode"]).status_code == 200
    assert client.get(f"/groups/{chess['id']}", headers=mehmet).status_code == 200


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("post", "/groups/{id}/passcode"),
        ("get", "/groups/{id}/members"),
        ("patch", "/groups/{id}/members/1"),
    ],
    ids=["passcode", "members", "set_role"],
)
def test_member_gets_403_and_non_member_404(client, mehmet, chess, method, path):
    url = path.format(id=chess["id"])
    zeynep = signup(client, "zeynep@uni.edu")
    body = {"role": "ORGANIZER"}

    member = client.request(method.upper(), url, json=body, headers=mehmet)
    outsider = client.request(method.upper(), url, json=body, headers=zeynep)

    assert member.status_code == 403
    assert member.json() == {"detail": "Only organizers can do this"}
    assert outsider.status_code == 404
    assert outsider.json() == {"detail": "Group not found"}


def test_members_list_shows_names_and_roles_without_email(client, ayse, chess):
    response = client.get(f"/groups/{chess['id']}/members", headers=ayse)

    assert response.status_code == 200
    members = response.json()
    assert [(m["name"], m["role"]) for m in members] == [
        ("User", "ORGANIZER"),
        ("User", "MEMBER"),
    ]
    assert set(members[0]) == {"user_id", "name", "role", "joined_at"}


def test_promoted_member_sees_passcode(client, ayse, mehmet, chess):
    response = set_role(client, ayse, chess["id"], user_id(client, mehmet), "ORGANIZER")

    assert response.status_code == 200
    assert response.json()["role"] == "ORGANIZER"
    group = client.get(f"/groups/{chess['id']}", headers=mehmet).json()
    assert group["passcode"] == chess["passcode"]


def test_organizer_can_be_demoted_when_another_remains(client, ayse, mehmet, chess):
    set_role(client, ayse, chess["id"], user_id(client, mehmet), "ORGANIZER")

    response = set_role(client, mehmet, chess["id"], user_id(client, ayse), "MEMBER")

    assert response.status_code == 200
    assert response.json()["role"] == "MEMBER"
    assert client.get(f"/groups/{chess['id']}", headers=ayse).json()["passcode"] is None


def test_last_organizer_cannot_demote_themselves(client, ayse, chess):
    response = set_role(client, ayse, chess["id"], user_id(client, ayse), "MEMBER")

    assert response.status_code == 409
    assert response.json() == {"detail": "A group must keep at least one organizer"}
    assert client.get(f"/groups/{chess['id']}", headers=ayse).json()["role"] == "ORGANIZER"


def test_second_to_last_demotion_leaves_one_organizer(client, ayse, mehmet, chess):
    set_role(client, ayse, chess["id"], user_id(client, mehmet), "ORGANIZER")
    assert set_role(client, ayse, chess["id"], user_id(client, ayse), "MEMBER").status_code == 200

    response = set_role(client, mehmet, chess["id"], user_id(client, mehmet), "MEMBER")

    assert response.status_code == 409


def test_set_role_for_unknown_member_gets_404(client, ayse, chess):
    zeynep = signup(client, "zeynep@uni.edu")

    response = set_role(client, ayse, chess["id"], user_id(client, zeynep), "ORGANIZER")

    assert response.status_code == 404
    assert response.json() == {"detail": "Member not found"}


def test_set_role_rejects_invalid_role(client, ayse, mehmet, chess):
    response = set_role(client, ayse, chess["id"], user_id(client, mehmet), "ADMIN")
    assert response.status_code == 422


def test_setting_same_role_twice_is_a_no_op(client, ayse, mehmet, chess):
    target = user_id(client, mehmet)

    first = set_role(client, ayse, chess["id"], target, "ORGANIZER")
    second = set_role(client, ayse, chess["id"], target, "ORGANIZER")

    assert first.status_code == second.status_code == 200
    assert second.json()["role"] == "ORGANIZER"


# ---------------- DELETE /auth/me and group organizers (FR-4, FR-9) ----------------


def test_sole_organizer_of_shared_group_cannot_delete_account(client, ayse, mehmet, chess):
    response = client.delete("/auth/me", headers=ayse)

    assert response.status_code == 409
    assert "Chess Club" in response.json()["detail"]
    assert client.get("/auth/me", headers=ayse).status_code == 200
    assert client.get(f"/groups/{chess['id']}", headers=mehmet).status_code == 200


def test_only_member_deletes_account_and_group(client, ayse):
    created = create_group(client, ayse)

    assert client.delete("/auth/me", headers=ayse).status_code == 204

    zeynep = signup(client, "zeynep@uni.edu")
    assert join(client, zeynep, passcode=created["passcode"]).status_code == 404


def test_organizer_with_second_organizer_deletes_account(client, ayse, mehmet, chess):
    set_role(client, ayse, chess["id"], user_id(client, mehmet), "ORGANIZER")

    assert client.delete("/auth/me", headers=ayse).status_code == 204

    group = client.get(f"/groups/{chess['id']}", headers=mehmet)
    assert group.status_code == 200
    assert group.json()["passcode"] == chess["passcode"]


def test_plain_member_deletes_account(client, ayse, mehmet, chess):
    assert client.delete("/auth/me", headers=mehmet).status_code == 204

    group = client.get(f"/groups/{chess['id']}", headers=ayse)
    assert group.status_code == 200
    assert group.json()["passcode"] == chess["passcode"]
    members = client.get(f"/groups/{chess['id']}/members", headers=ayse).json()
    assert [m["role"] for m in members] == ["ORGANIZER"]


def test_refused_deletion_keeps_solo_group(client, ayse, chess):
    solo = create_group(client, ayse, "Hiking")

    assert client.delete("/auth/me", headers=ayse).status_code == 409

    zeynep = signup(client, "zeynep@uni.edu")
    assert join(client, zeynep, passcode=solo["passcode"]).status_code == 200
    assert client.get(f"/groups/{solo['id']}", headers=ayse).status_code == 200


# ---------------- PATCH /groups/{id}/membership (mute) ----------------


def mute(client, headers: dict, group_id: int, muted: bool = True):
    return client.patch(
        f"/groups/{group_id}/membership", json={"muted": muted}, headers=headers
    )


def test_new_membership_is_not_muted(client, ayse, chess):
    assert client.get(f"/groups/{chess['id']}", headers=ayse).json()["muted"] is False


def test_member_mutes_and_unmutes_group(client, mehmet, chess):
    muted = mute(client, mehmet, chess["id"])
    assert muted.status_code == 200
    assert muted.json()["muted"] is True
    assert client.get(f"/groups/{chess['id']}", headers=mehmet).json()["muted"] is True

    unmuted = mute(client, mehmet, chess["id"], muted=False)
    assert unmuted.json()["muted"] is False


def test_muting_is_per_member(client, ayse, mehmet, chess):
    mute(client, mehmet, chess["id"])

    assert client.get(f"/groups/{chess['id']}", headers=ayse).json()["muted"] is False


def test_muted_member_still_sees_group(client, mehmet, chess):
    mute(client, mehmet, chess["id"])

    groups = client.get("/groups", headers=mehmet).json()
    assert [g["id"] for g in groups] == [chess["id"]]


def test_non_member_cannot_mute(client, chess):
    zeynep = signup(client, "zeynep@uni.edu")

    assert mute(client, zeynep, chess["id"]).status_code == 404


def test_mute_requires_muted_flag(client, mehmet, chess):
    response = client.patch(
        f"/groups/{chess['id']}/membership", json={}, headers=mehmet
    )
    assert response.status_code == 422


# ---------------- DELETE /groups/{id}/membership (leave) ----------------


def leave(client, headers: dict, group_id: int):
    return client.delete(f"/groups/{group_id}/membership", headers=headers)


def test_member_leaves_group(client, ayse, mehmet, chess):
    assert leave(client, mehmet, chess["id"]).status_code == 204

    assert client.get("/groups", headers=mehmet).json() == []
    assert client.get(f"/groups/{chess['id']}", headers=mehmet).status_code == 404
    members = client.get(f"/groups/{chess['id']}/members", headers=ayse).json()
    assert [m["role"] for m in members] == ["ORGANIZER"]


def test_member_can_rejoin_after_leaving(client, mehmet, chess):
    leave(client, mehmet, chess["id"])

    assert join(client, mehmet, passcode=chess["passcode"]).status_code == 200


def test_last_organizer_cannot_leave_shared_group(client, ayse, mehmet, chess):
    response = leave(client, ayse, chess["id"])

    assert response.status_code == 409
    assert client.get(f"/groups/{chess['id']}", headers=ayse).status_code == 200


def test_organizer_leaves_after_handing_over_role(client, db, ayse, mehmet, chess):
    mehmet_id = db.query(User).filter_by(email="mehmet@uni.edu").one().id
    client.patch(
        f"/groups/{chess['id']}/members/{mehmet_id}",
        json={"role": "ORGANIZER"},
        headers=ayse,
    )

    assert leave(client, ayse, chess["id"]).status_code == 204
    assert client.get(f"/groups/{chess['id']}", headers=mehmet).json()["role"] == (
        "ORGANIZER"
    )


def test_only_member_leaving_deletes_group(client, ayse):
    solo = create_group(client, ayse, "Hiking")

    assert leave(client, ayse, solo["id"]).status_code == 204

    zeynep = signup(client, "zeynep@uni.edu")
    assert join(client, zeynep, passcode=solo["passcode"]).status_code == 404


def test_non_member_cannot_leave(client, chess):
    zeynep = signup(client, "zeynep@uni.edu")

    assert leave(client, zeynep, chess["id"]).status_code == 404
