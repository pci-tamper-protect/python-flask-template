"""Tests for the routes behind require_firebase_auth.

Token verification is stubbed: google.auth.jwt.decode returns the claims we
pick, so these tests need no network and no real Firebase token. Everything
after the signature check (project, act-as rules, 401/403) is the real
ptp-shared-lib code.
"""
import time

import pytest
from ptp_shared_lib.auth import firebase_token

PROJECT = "test-project"


@pytest.fixture
def id_token(monkeypatch):
    """Call id_token(**claims) to get a bearer header for a token with those claims."""
    monkeypatch.setenv("FIREBASE_AUTH_PROJECTS", PROJECT)
    monkeypatch.setattr(firebase_token, "_google_certs", lambda want_kid=None: {})
    issued = {}

    def fake_decode(token, **_kwargs):
        if token not in issued:
            raise ValueError("bad signature")
        return issued[token]

    monkeypatch.setattr("google.auth.jwt.decode", fake_decode)

    def make(**claims):
        token = f"token-{len(issued)}"
        issued[token] = {
            "aud": PROJECT,
            "iss": f"https://securetoken.google.com/{PROJECT}",
            "sub": "user-1",
            "email": "user@example.com",
            **claims,
        }
        return {"Authorization": f"Bearer {token}"}

    return make


def act_as(mode):
    return {
        "act_as": True,
        "actor_email": "admin@example.com",
        "act_as_session": "session-1",
        "act_as_mode": mode,
        "act_as_exp": int(time.time()) + 600,
    }


class TestMe:
    def test_missing_token(self, client, id_token):
        response = client.get("/api/me")
        assert response.status_code == 401

    def test_invalid_token(self, client, id_token):
        response = client.get("/api/me", headers={"Authorization": "Bearer forged"})
        assert response.status_code == 401

    def test_other_project(self, client, id_token):
        headers = id_token(aud="other", iss="https://securetoken.google.com/other")
        assert client.get("/api/me", headers=headers).status_code == 401

    def test_valid_token(self, client, id_token):
        response = client.get("/api/me", headers=id_token(account_id="acct-1"))
        assert response.status_code == 200
        assert response.get_json() == {
            "account_id": "acct-1",
            "uid": "user-1",
            "email": "user@example.com",
            "act_as": False,
        }


class TestCreateNote:
    def test_author_is_the_user(self, client, id_token):
        response = client.post("/api/notes", json={"text": "hi"}, headers=id_token())
        assert response.status_code == 201
        assert response.get_json()["created_by"] == "user@example.com"

    def test_act_as_author_names_the_admin(self, client, id_token):
        headers = id_token(**act_as("act"))
        response = client.post("/api/notes", json={"text": "hi"}, headers=headers)
        assert response.status_code == 201
        assert response.get_json()["created_by"] == "admin@example.com (act-as)"

    def test_read_only_act_as_cannot_write(self, client, id_token):
        headers = id_token(**act_as("read_only"))
        response = client.post("/api/notes", json={"text": "hi"}, headers=headers)
        assert response.status_code == 403

    def test_text_required(self, client, id_token):
        response = client.post("/api/notes", json={}, headers=id_token())
        assert response.status_code == 400
