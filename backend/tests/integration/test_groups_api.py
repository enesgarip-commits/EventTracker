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
    ],
)
def test_group_endpoints_require_token(client, method, path):
    body = {"name": "Chess Club", "passcode": "ABCDEF"}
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
