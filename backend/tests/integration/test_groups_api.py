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
    [("post", "/groups"), ("get", "/groups"), ("get", "/groups/1")],
)
def test_group_endpoints_require_token(client, method, path):
    response = client.request(method.upper(), path, json={"name": "Chess Club"})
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
