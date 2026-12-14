from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core.config import get_settings
from app.core.security import create_access_token
from app.seed import seed_admin
from tests.conftest import PASSWORD


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def test_login_returns_a_token_that_works(client, make_user):
    make_user("reviewer", email="rev@example.test")
    resp = client.post(
        "/api/auth/login", json={"email": " Rev@Example.test ", "password": PASSWORD}
    )
    assert resp.status_code == 200
    me = client.get("/api/auth/me", headers=bearer(resp.json()["access_token"]))
    assert me.json() == {"email": "rev@example.test", "role": "reviewer"}


@pytest.mark.parametrize(
    ("email", "password"),
    [("admin@example.test", "wrong"), ("nobody@example.test", PASSWORD)],
)
def test_login_rejects_bad_credentials(client, make_user, email, password):
    make_user("admin")
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 401
    assert resp.json() == {"detail": "Wrong email or password"}


def test_inactive_user_cannot_log_in_or_use_a_token(client, make_user):
    user = make_user("admin", is_active=False)
    login = client.post("/api/auth/login", json={"email": user.email, "password": PASSWORD})
    assert login.status_code == 401
    me = client.get("/api/auth/me", headers=bearer(create_access_token(user.id)))
    assert me.status_code == 401


def test_missing_expired_and_forged_tokens_are_rejected(client, make_user):
    user = make_user("admin")
    secret = get_settings().jwt_secret.get_secret_value()
    past = datetime.now(UTC) - timedelta(minutes=1)
    expired = jwt.encode({"sub": str(user.id), "exp": past}, secret, algorithm="HS256")
    forged = jwt.encode({"sub": str(user.id), "exp": 9999999999}, "x" * 40, algorithm="HS256")
    no_expiry = jwt.encode({"sub": str(user.id)}, secret, algorithm="HS256")

    assert client.get("/api/auth/me").status_code == 401
    for token in (expired, forged, no_expiry, "garbage"):
        assert client.get("/api/auth/me", headers=bearer(token)).status_code == 401, token


def test_system_endpoints_need_the_admin_role(client, auth_header):
    assert client.post("/api/system/ping").status_code == 401
    assert client.post("/api/system/ping", headers=auth_header("viewer")).status_code == 403


def test_seed_creates_admin_once_and_rejects_weak_passwords(db):
    for weak in (None, "short", "CHANGE_ME_PLEASE"):
        with pytest.raises(SystemExit):
            seed_admin(db, "boss@example.test", weak)
    assert seed_admin(db, "Boss@example.test", "a-long-password-1").startswith("created")
    assert "unchanged" in seed_admin(db, "boss@example.test", "a-different-password")


def test_without_a_login_everyone_is_the_first_admin(client, make_user, monkeypatch):
    assert client.get("/api/auth/me").status_code == 401
    monkeypatch.setattr(get_settings(), "auth_required", False)
    assert client.get("/api/auth/me").status_code == 401  # nobody to act as yet
    make_user("viewer")
    make_user("admin")
    for headers in ({}, bearer("expired.or.garbage")):
        me = client.get("/api/auth/me", headers=headers)
        assert me.json() == {"email": "admin@example.test", "role": "admin"}
