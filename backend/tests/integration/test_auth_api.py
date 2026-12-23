"""API tests for the /auth endpoints, through real HTTP requests."""

from datetime import timedelta

import pytest

from app.models import AuthAttempt, User

SIGNUP = {"name": "Ayse", "email": "ayse@uni.edu", "password": "secret123"}
OTHER_SIGNUP = {"name": "Mehmet", "email": "mehmet@uni.edu", "password": "secret456"}


def signup_token(client) -> str:
    return client.post("/auth/signup", json=SIGNUP).json()["access_token"]


def login_token(client, account: dict) -> str:
    body = {"email": account["email"], "password": account["password"]}
    return client.post("/auth/login", json=body).json()["access_token"]


def auth_header(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


# ---------------- POST /auth/signup ----------------


def test_signup_valid_returns_201_and_token(client):
    response = client.post("/auth/signup", json=SIGNUP)
    assert response.status_code == 201
    assert "access_token" in response.json()


def test_signup_duplicate_email_returns_409(client):
    client.post("/auth/signup", json=SIGNUP)
    response = client.post("/auth/signup", json=SIGNUP)
    assert response.status_code == 409


def test_signup_weak_password_returns_400(client):
    response = client.post("/auth/signup", json={**SIGNUP, "password": "abc"})
    assert response.status_code == 400


def test_signup_missing_fields_returns_422(client):
    response = client.post("/auth/signup", json={"email": "ayse@uni.edu"})
    assert response.status_code == 422


def test_signup_invalid_email_returns_422(client):
    response = client.post("/auth/signup", json={**SIGNUP, "email": "not-an-email"})
    assert response.status_code == 422


# ---------------- POST /auth/login ----------------


def test_login_valid_returns_200(client):
    client.post("/auth/signup", json=SIGNUP)
    response = client.post(
        "/auth/login", json={"email": SIGNUP["email"], "password": SIGNUP["password"]}
    )
    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"


def test_login_wrong_password_returns_401(client):
    client.post("/auth/signup", json=SIGNUP)
    response = client.post(
        "/auth/login", json={"email": SIGNUP["email"], "password": "wrong123"}
    )
    assert response.status_code == 401


def test_login_sixth_attempt_after_five_failures_returns_429(client):
    client.post("/auth/signup", json=SIGNUP)
    wrong = {"email": SIGNUP["email"], "password": "wrong123"}
    for _ in range(5):
        assert client.post("/auth/login", json=wrong).status_code == 401

    response = client.post(
        "/auth/login", json={"email": SIGNUP["email"], "password": SIGNUP["password"]}
    )
    assert response.status_code == 429


# ---------------- GET / PATCH / DELETE /auth/me ----------------


def test_me_with_token_returns_profile_without_phone(client):
    token = signup_token(client)
    response = client.get("/auth/me", headers=auth_header(token))
    assert response.status_code == 200
    body = response.json()
    assert body["email"] == "ayse@uni.edu"
    assert body["phone"] is None
    assert "password_hash" not in body


def test_me_without_token_returns_401(client):
    assert client.get("/auth/me").status_code == 401


def test_me_with_invalid_token_returns_401(client):
    assert client.get("/auth/me", headers=auth_header("garbage")).status_code == 401


def test_update_profile_enables_sms(client):
    token = signup_token(client)
    response = client.patch(
        "/auth/me",
        headers=auth_header(token),
        json={"phone": "+905551112233", "sms_opt_in": True},
    )
    assert response.status_code == 200
    assert response.json()["sms_opt_in"] is True
    assert response.json()["phone"] == "+905551112233"


def test_update_profile_without_token_returns_401(client):
    assert client.patch("/auth/me", json={"name": "Mehmet"}).status_code == 401


def test_update_profile_sms_without_phone_returns_400_and_keeps_sms_off(client):
    headers = auth_header(signup_token(client))
    response = client.patch("/auth/me", headers=headers, json={"sms_opt_in": True})
    assert response.status_code == 400
    assert client.get("/auth/me", headers=headers).json()["sms_opt_in"] is False


def test_update_profile_name_too_long_returns_422_and_keeps_name(client):
    headers = auth_header(signup_token(client))
    response = client.patch("/auth/me", headers=headers, json={"name": "x" * 101})
    assert response.status_code == 422
    assert client.get("/auth/me", headers=headers).json()["name"] == SIGNUP["name"]


def test_delete_account_then_token_no_longer_works(client):
    token = signup_token(client)
    assert client.delete("/auth/me", headers=auth_header(token)).status_code == 204
    assert client.get("/auth/me", headers=auth_header(token)).status_code == 401


def test_delete_account_without_token_returns_401(client):
    assert client.delete("/auth/me").status_code == 401


# ---------------- Known defects ----------------


def test_signup_after_five_failed_logins_for_that_email_returns_201(client):
    # BUG-01: someone tries to log in 5 times with an email that has no account yet...
    wrong = {"email": SIGNUP["email"], "password": "wrong123"}
    for _ in range(5):
        client.post("/auth/login", json=wrong)
    # ...then the real owner signs up and gets a working token.
    response = client.post("/auth/signup", json=SIGNUP)
    assert response.status_code == 201
    token = response.json()["access_token"]
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200


def test_signup_password_over_72_bytes_returns_400(client):
    # BUG-04: bcrypt raises ValueError past 72 bytes, so the policy rejects it first.
    response = client.post("/auth/signup", json={**SIGNUP, "password": "a1" * 50})
    assert response.status_code == 400
    assert "at most 72 characters" in response.json()["detail"]


def test_login_with_password_over_72_bytes_returns_401(client):
    client.post("/auth/signup", json=SIGNUP)
    response = client.post("/auth/login", json={"email": SIGNUP["email"], "password": "a1" * 50})
    assert response.status_code == 401


def test_signup_token_works_immediately(client):
    token = signup_token(client)
    assert client.get("/auth/me", headers=auth_header(token)).status_code == 200


def test_deleted_users_token_does_not_open_account_that_reuses_the_id(client):
    # BUG-05: SQLite gives the id of the deleted last user to the next sign-up.
    old = auth_header(signup_token(client))
    old_id = client.get("/auth/me", headers=old).json()["id"]
    assert client.delete("/auth/me", headers=old).status_code == 204

    new = auth_header(client.post("/auth/signup", json=OTHER_SIGNUP).json()["access_token"])
    me = client.get("/auth/me", headers=new)
    assert me.status_code == 200
    assert me.json()["id"] == old_id
    assert me.json()["email"] == OTHER_SIGNUP["email"]

    assert client.get("/auth/me", headers=old).status_code == 401


def test_deleted_users_token_is_rejected_when_id_is_reused_in_the_same_second(client, db):
    # BUG-05: "iat" has whole seconds only, so it cannot tell these accounts apart.
    signup_token(client)
    first = db.query(User).one()
    old_id, old_created_at = first.id, first.created_at.replace(microsecond=0)
    first.created_at = old_created_at
    db.commit()
    old = auth_header(login_token(client, SIGNUP))
    assert client.delete("/auth/me", headers=old).status_code == 204

    client.post("/auth/signup", json=OTHER_SIGNUP)
    second = db.query(User).one()
    second.created_at = old_created_at + timedelta(microseconds=1)
    db.commit()
    assert second.id == old_id

    assert client.get("/auth/me", headers=old).status_code == 401
    new = auth_header(login_token(client, OTHER_SIGNUP))
    assert client.get("/auth/me", headers=new).status_code == 200


def test_failed_logins_before_signup_do_not_lock_the_new_account(client):
    # Issue #4: anyone can enter wrong passwords for an email without an account.
    body = {"email": SIGNUP["email"], "password": "wrong1234"}
    codes = [client.post("/auth/login", json=body).status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]

    signup_token(client)
    body = {"email": SIGNUP["email"], "password": SIGNUP["password"]}
    assert client.post("/auth/login", json=body).status_code == 200


@pytest.mark.parametrize("name", ["", "   "])
def test_name_cannot_be_blank(client, name):
    assert client.post("/auth/signup", json={**SIGNUP, "name": name}).status_code == 422
    headers = auth_header(signup_token(client))
    assert client.patch("/auth/me", json={"name": name}, headers=headers).status_code == 422


def test_deleting_an_account_deletes_its_login_attempts(client, db):
    headers = auth_header(signup_token(client))
    client.post("/auth/login", json={"email": SIGNUP["email"], "password": "wrong123"})
    assert db.query(AuthAttempt).count() == 1

    client.delete("/auth/me", headers=headers)

    assert db.query(AuthAttempt).count() == 0
