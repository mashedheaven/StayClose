from __future__ import annotations

from sqlalchemy import func, select

from stayclose.models import ActionToken, AppUser, UserSession
from stayclose.security import hash_token
from stayclose.services.auth import safe_next_path

from .conftest import ORIGIN, last_link, make_client, outbox, sign_in, token_from_link
from .webauthn_soft import SoftAuthenticator


def test_magic_link_signs_in_and_creates_account(client, sf):
    assert client.post("/api/auth/magic-link", json={"email": "Sam@Example.com "}).status_code == 202
    token = token_from_link(last_link(sf, "sam@example.com"))

    peek = client.get(f"/api/auth/magic-link/{token}").json()
    assert peek == {"valid": True, "email": "sam@example.com", "purpose": "login"}

    response = client.post("/api/auth/magic-link/verify", json={"token": token})
    assert response.status_code == 200
    assert response.json()["is_new"] is True
    assert "sc_session" in response.cookies
    me = client.get("/api/me").json()
    assert me["email"] == "sam@example.com" and me["onboarded"] is False

    # The email address became a verified reminder channel automatically.
    channels = client.get("/api/channels").json()["channels"]
    assert [c["kind"] for c in channels] == ["email"] and channels[0]["primary"]


def test_magic_link_is_single_use_and_expires(client, sf, clock):
    client.post("/api/auth/magic-link", json={"email": "sam@example.com"})
    token = token_from_link(last_link(sf, "sam@example.com"))
    assert client.post("/api/auth/magic-link/verify", json={"token": token}).status_code == 200
    again = client.post("/api/auth/magic-link/verify", json={"token": token})
    assert again.status_code == 400 and again.json()["error"]["code"] == "link_invalid"

    client.post("/api/auth/magic-link", json={"email": "sam@example.com"})
    late = token_from_link(last_link(sf, "sam@example.com"))
    clock.advance(minutes=16)
    assert client.post("/api/auth/magic-link/verify", json={"token": late}).status_code == 400


def test_tokens_are_stored_only_as_hashes(client, sf):
    client.post("/api/auth/magic-link", json={"email": "sam@example.com"})
    token = token_from_link(last_link(sf, "sam@example.com"))
    with sf() as db:
        row = db.scalar(select(ActionToken))
        assert row.token_hash == hash_token(token)
        assert token.encode() not in row.token_hash


def test_requests_are_rate_limited_without_revealing_anything(client, sf):
    for _ in range(8):
        assert client.post("/api/auth/magic-link", json={"email": "sam@example.com"}).status_code == 202
    assert len(outbox(sf, "email")) == 5
    # An address with no account gets the identical response.
    assert client.post("/api/auth/magic-link", json={"email": "nobody@example.com"}).json() == {"ok": True}


def test_cross_site_requests_are_blocked(app, sf):
    from fastapi.testclient import TestClient

    bare = TestClient(app, base_url="http://testserver")
    assert bare.post("/api/auth/magic-link", json={"email": "a@b.co"}).status_code == 403
    evil = TestClient(app, base_url="http://testserver", headers={"Origin": "https://evil.example"})
    assert evil.post("/api/auth/magic-link", json={"email": "a@b.co"}).status_code == 403
    referer = TestClient(app, base_url="http://testserver", headers={"Referer": f"{ORIGIN}/login"})
    assert referer.post("/api/auth/magic-link", json={"email": "a@b.co"}).status_code == 202


def test_logout_revokes_the_session(client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/me").status_code == 401
    with sf() as db:
        assert db.scalar(select(func.count()).select_from(UserSession)) == 0


def test_sessions_slide_with_use_and_lapse_without_it(client, sf, clock):
    sign_in(client, sf, "sam@example.com", "Sam")
    for _ in range(3):  # opened every ~80 days: never signed out
        clock.advance(days=80)
        assert client.get("/api/me").status_code == 200
    clock.advance(days=91)  # untouched for longer than the session lifetime
    assert client.get("/api/me").status_code == 401


def test_next_path_cannot_redirect_off_site():
    assert safe_next_path("/i/abc") == "/i/abc"
    assert safe_next_path("//evil.example") is None
    assert safe_next_path("https://evil.example") is None
    assert safe_next_path("/\\evil") is None
    assert safe_next_path("/\t/evil.example") is None  # browsers drop the tab


def test_passkey_register_and_sign_in(app, client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    authenticator = SoftAuthenticator(rp_id="localhost", origin=ORIGIN)

    options = client.post("/api/auth/passkeys/register/options").json()
    credential = authenticator.register(options["options"])
    registered = client.post("/api/auth/passkeys/register", json={
        "challenge_id": options["challenge_id"], "credential": credential, "name": "Test phone"})
    assert registered.status_code == 200, registered.text
    assert client.get("/api/me").json()["has_passkey"] is True

    # A brand-new browser signs in with the passkey alone.
    fresh = make_client(app)
    login_options = fresh.post("/api/auth/passkeys/login/options").json()
    assertion = authenticator.login(login_options["options"])
    response = fresh.post("/api/auth/passkeys/login", json={
        "challenge_id": login_options["challenge_id"], "credential": assertion})
    assert response.status_code == 200, response.text
    assert fresh.get("/api/me").json()["email"] == "sam@example.com"

    # The challenge is single-use, so a replayed assertion fails.
    replay = fresh.post("/api/auth/passkeys/login", json={
        "challenge_id": login_options["challenge_id"], "credential": assertion})
    assert replay.status_code == 400


def test_passkey_from_wrong_origin_is_rejected(client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    phishing = SoftAuthenticator(rp_id="localhost", origin="https://stayclose-login.example")
    options = client.post("/api/auth/passkeys/register/options").json()
    response = client.post("/api/auth/passkeys/register", json={
        "challenge_id": options["challenge_id"], "credential": phishing.register(options["options"])})
    assert response.status_code == 400


def test_guest_can_add_email_to_keep_account(client, sf, db):
    sign_in(client, sf, "first@example.com", "First")
    with sf() as session:
        user = session.scalar(select(AppUser))
        user.email, user.is_guest = None, True
        session.commit()
    assert client.post("/api/me/email", json={"email": "kept@example.com"}).status_code == 202
    token = token_from_link(last_link(sf, "kept@example.com"))
    assert client.post("/api/auth/magic-link/verify", json={"token": token}).status_code == 200
    me = client.get("/api/me").json()
    assert me["email"] == "kept@example.com" and me["is_guest"] is False
