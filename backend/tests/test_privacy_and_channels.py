"""Export, deletion, Telegram, web push and metrics."""

from __future__ import annotations

import hashlib

import pytest
import requests
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError

from stayclose.channels import webpush as webpush_module
from stayclose.config import get_settings
from stayclose.main import create_app
from stayclose.models import (
    AnalyticsEvent,
    AppUser,
    CatchUp,
    PasskeyCredential,
    ReminderChannel,
    TrackedContact,
    UserSession,
)
from stayclose.scheduler import tick

from .conftest import START, add_person, connect_pair, make_client, outbox, sign_in

WEBHOOK = {"X-Telegram-Bot-Api-Secret-Token": "test-webhook-secret"}
SUB = {"endpoint": "https://fcm.googleapis.com/fcm/send/device-1", "keys": {"p256dh": "k", "auth": "a"}}


def kinds(client) -> list[str]:
    return [c["kind"] for c in client.get("/api/channels").json()["channels"]]


def test_export_contains_everything_decrypted(client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    person = add_person(client, "Alex", reach_kind="telegram", reach_handle="@alex_t", notes="Hates mornings")
    client.post(f"/api/people/{person['id']}/catch-ups", json={"medium": "call"})
    client.put("/api/me/status", json={"availability": "slow"})
    response = client.get("/api/me/export")
    assert response.headers["content-disposition"].startswith("attachment;")
    data = response.json()
    assert data["format"] == "stayclose-export-v1"
    [alex] = data["people"]
    assert alex["reach_handle"] == "alex_t" and alex["private_notes"] == "Hates mornings"
    assert alex["catch_ups"][0]["medium"] == "call"
    assert data["status_history"][0]["to"] == "slow"


def test_deleting_an_account(app, sf, clock):
    alex, jamie, alex_view, jamie_view = connect_pair(app, sf, clock)
    jamie.patch(f"/api/people/{jamie_view['id']}", json={"notes": "Ask about Lisbon"})
    alex.post(f"/api/people/{alex_view['id']}/catch-ups", json={"medium": "call"})

    deleted = alex.delete("/api/me")
    # 30 days later: 1 April, 06:00 in Singapore.
    assert deleted.status_code == 200 and deleted.json()["delete_after"] == "2026-03-31T22:00:00+00:00"
    assert alex.get("/api/people").status_code == 401  # signed out everywhere

    # Jamie keeps their notes as a private record; the shared data is gone.
    view = jamie.get(f"/api/people/{jamie_view['id']}").json()
    assert view["shared"] is False and view["resting"] is None
    assert view["notes"] == "Ask about Lisbon"
    assert view["history"] == []

    clock.advance(days=31)
    result = tick(sf, clock.now())
    assert result.housekeeping["accounts_deleted"] == 1
    with sf() as db:
        assert db.scalar(select(func.count()).select_from(AppUser)) == 1
        assert db.scalar(select(func.count()).select_from(UserSession).join(
            AppUser, AppUser.id == UserSession.user_id).where(AppUser.email == "alex@example.com")) == 0
        assert db.scalar(select(func.count()).select_from(TrackedContact)) == 1  # only Jamie's
        orphaned = db.scalars(select(AnalyticsEvent).where(AnalyticsEvent.name == "invite_sent")).all()
        assert orphaned and all(e.user_id is None for e in orphaned)  # anonymised, not kept


def test_account_can_be_restored_during_the_grace_period(client, sf, clock):
    sign_in(client, sf, "sam@example.com", "Sam")
    add_person(client, "Alex", last_caught_up="long_ago")
    client.delete("/api/me")
    sign_in_again = client.post("/api/auth/magic-link", json={"email": "sam@example.com"})
    assert sign_in_again.status_code == 202
    from .conftest import last_link, token_from_link

    client.post("/api/auth/magic-link/verify",
                json={"token": token_from_link(last_link(sf, "sam@example.com"))})
    me = client.get("/api/me").json()
    assert me["deletion_scheduled_for"] is not None
    assert client.get("/api/people").json()["error"]["code"] == "account_deleted"
    assert client.post("/api/me/restore").json()["deletion_scheduled_for"] is None
    assert len(client.get("/api/people").json()["people"]) == 1


def test_telegram_linking_and_answering_from_the_reminder(client, sf, clock):
    sign_in(client, sf, "sam@example.com", "Sam")
    person = add_person(client, "Alex", layer=5, last_caught_up="long_ago",
                        reach_kind="whatsapp", reach_handle="+6591234567")
    link = client.post("/api/channels/telegram/link").json()
    start = {"update_id": 1, "message": {"chat": {"id": 4242}, "from": {"username": "sam"},
                                          "text": f"/start {link['start_token']}"}}
    assert client.post("/telegram/webhook", json=start, headers=WEBHOOK).status_code == 200
    channels = client.get("/api/channels").json()["channels"]
    assert channels[0]["kind"] == "telegram" and channels[0]["primary"]

    clock.advance(hours=3)
    tick(sf, clock.now())
    digest = outbox(sf, "telegram")[-1]
    assert "Alex" in digest.body and "might enjoy hearing from you this week" in digest.body
    buttons = [b for row in digest.meta["keyboard"] for b in row]
    assert buttons[0] == {"text": "🎙 Voice note · Alex", "url": "https://wa.me/6591234567"}
    assert {"text": "👍 Caught up with Alex", "callback_data": f"cu:{person['id']}"} in buttons

    tap = {"update_id": 2, "callback_query": {"id": "cb1", "data": f"cu:{person['id']}",
                                              "message": {"chat": {"id": 4242}}}}
    client.post("/telegram/webhook", json=tap, headers=WEBHOOK)
    with sf() as db:
        assert db.scalar(select(CatchUp)).status == "confirmed"

    stop = {"update_id": 3, "message": {"chat": {"id": 4242}, "text": "/stop"}}
    client.post("/telegram/webhook", json=stop, headers=WEBHOOK)
    with sf() as db:
        assert db.scalar(select(ReminderChannel).where(ReminderChannel.kind == "telegram")).enabled is False


def link_telegram(client, *, update_id: int = 1, chat_id: int = 4242, username: str = "sam"):
    link = client.post("/api/channels/telegram/link").json()
    start = {"update_id": update_id, "message": {"chat": {"id": chat_id}, "from": {"username": username},
                                                 "text": f"/start {link['start_token']}"}}
    assert client.post("/telegram/webhook", json=start, headers=WEBHOOK).status_code == 200


def test_pressing_caught_up_twice_counts_once(app, sf, clock):
    """The button stays in the chat. The first press joins what Alex logged for the day before."""
    alex, jamie, alex_view, jamie_view = connect_pair(app, sf, clock)
    link_telegram(jamie)
    clock.advance(days=5)
    alex.post(f"/api/people/{alex_view['id']}/catch-ups", json={"occurred_on": "2026-03-06"})
    for update_id in (2, 3):
        press = {"update_id": update_id, "callback_query": {
            "id": "cb", "data": f"cu:{jamie_view['id']}", "message": {"chat": {"id": 4242}}}}
        assert jamie.post("/telegram/webhook", json=press, headers=WEBHOOK).status_code == 200
    [once] = jamie.get(f"/api/people/{jamie_view['id']}").json()["history"]
    assert once["both_logged"] is True and once["occurred_on"] == "2026-03-06"


def test_linking_telegram_again_updates_its_name(client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    link_telegram(client, update_id=1, chat_id=1, username="old_name")
    link_telegram(client, update_id=2, chat_id=2, username="new_name")
    labels = [c["label"] for c in client.get("/api/channels").json()["channels"] if c["kind"] == "telegram"]
    assert labels == ["@new_name"]


def test_telegram_webhook_needs_the_secret(client):
    assert client.post("/telegram/webhook", json={"update_id": 1}).status_code == 403
    assert client.post("/telegram/webhook", json={"update_id": 1},
                       headers={"X-Telegram-Bot-Api-Secret-Token": "nope"}).status_code == 403


def test_webpush_only_accepts_real_push_services(client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    internal = client.post("/api/channels/webpush", json={"subscription": {
        "endpoint": "http://169.254.169.254/latest/meta-data", "keys": {"p256dh": "k", "auth": "a"}}})
    assert internal.status_code == 422
    lookalike = client.post("/api/channels/webpush", json={"subscription": {
        "endpoint": "https://fcm.googleapis.com.evil.example/x", "keys": {"p256dh": "k", "auth": "a"}}})
    assert lookalike.status_code == 422
    ok = client.post("/api/channels/webpush", json={"subscription": {
        "endpoint": "https://web.push.apple.com/QGx", "keys": {"p256dh": "k", "auth": "a"}},
        "label": "iPhone"})
    assert ok.status_code == 201
    push = next(c for c in ok.json()["channels"] if c["kind"] == "webpush")
    assert push["primary"]  # push goes ahead of email by default

    test = client.post(f"/api/channels/{push['id']}/test")
    assert test.status_code == 200
    payload = outbox(sf, "webpush")[-1].meta
    assert payload["web_push"] == 8030  # Declarative Web Push format
    assert payload["notification"]["navigate"] == "http://localhost:5173/today"


def test_choosing_a_primary_channel(client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    client.post("/api/channels/webpush", json={"subscription": {
        "endpoint": "https://fcm.googleapis.com/fcm/send/abc", "keys": {"p256dh": "k", "auth": "a"}}})
    email = next(c for c in client.get("/api/channels").json()["channels"] if c["kind"] == "email")
    channels = client.patch(f"/api/channels/{email['id']}", json={"primary": True}).json()["channels"]
    assert next(c for c in channels if c["primary"])["kind"] == "email"


def test_metrics_report_the_funnel_and_north_star(app, sf, clock):
    alex, jamie, alex_view, _ = connect_pair(app, sf, clock)
    alex.post(f"/api/people/{alex_view['id']}/reach-out", json={"medium": "voice_note"})
    alex.post(f"/api/people/{alex_view['id']}/catch-ups", json={})
    anon = make_client(app)
    assert anon.get("/tasks/metrics").status_code == 401
    data = anon.get("/tasks/metrics", headers={"Authorization": "Bearer test-tasks-token"}).json()
    funnel = data["invite_funnel"]
    assert (funnel["sent"], funnel["accepted"], funnel["first_shared_catch_up"]) == (1, 1, 1)
    assert funnel["acceptance_rate"] == 1.0 and funnel["meets_acceptance_target"] is True
    assert data["north_star"] == {"active_relationships": 2, "caught_up_within_rhythm": 2, "share": 1.0}
    assert data["engagement"]["reach_out_taps"] == 1


def test_tick_endpoint_needs_the_task_token(client):
    assert client.post("/tasks/tick").status_code == 401
    ok = client.post("/tasks/tick", headers={"Authorization": "Bearer test-tasks-token"})
    assert ok.status_code == 200 and "planned" in ok.json()


def test_signing_out_stops_push_on_this_device(client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    channels = client.post("/api/channels/webpush", json={"subscription": SUB}).json()["channels"]
    push = next(c for c in channels if c["kind"] == "webpush")
    # The browser recognises its own subscription without the endpoint being echoed back.
    assert push["endpoint_hash"] == hashlib.sha256(SUB["endpoint"].encode()).hexdigest()[:32]
    assert client.post("/api/auth/logout", json={"push_endpoint": SUB["endpoint"]}).status_code == 200
    with sf() as db:
        assert db.scalar(select(func.count()).select_from(ReminderChannel)
                         .where(ReminderChannel.kind == "webpush")) == 0


def test_a_shared_browser_gets_only_the_latest_accounts_reminders(app, sf):
    sam, robin = make_client(app), make_client(app)
    sign_in(sam, sf, "sam@example.com", "Sam")
    assert sam.post("/api/channels/webpush", json={"subscription": SUB}).status_code == 201
    sign_in(robin, sf, "robin@example.com", "Robin")
    assert robin.post("/api/channels/webpush", json={"subscription": SUB}).status_code == 201
    assert kinds(sam) == ["email"]
    assert "webpush" in kinds(robin)


def test_push_endpoints_must_belong_to_a_browsers_push_service(client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    for endpoint in ("https://storage.googleapis.com/bucket/x", "https://fcm.googleapis.com:8443/send/x",
                     "https://fcm.googleapis.com:99999/x", "https://fcm.googleapis.com:abc/x", "https://[::1/x"):
        response = client.post("/api/channels/webpush", json={"subscription": {**SUB, "endpoint": endpoint}})
        assert response.status_code == 422, endpoint
    for endpoint in ("https://updates.push.services.mozilla.com/wpush/v2/x",
                     "https://wns2-par02p.notify.windows.com/w/?token=x"):
        response = client.post("/api/channels/webpush", json={"subscription": {**SUB, "endpoint": endpoint}})
        assert response.status_code == 201, endpoint


@pytest.mark.parametrize("problem", ["unreachable", "malformed keys", "empty keys"])
def test_a_push_that_cannot_be_sent_is_reported(client, sf, monkeypatch, problem):
    sign_in(client, sf, "sam@example.com", "Sam")
    key = {"unreachable": "k", "malformed keys": "k", "empty keys": ""}[problem]
    channels = client.post("/api/channels/webpush", json={"subscription": {
        "endpoint": "https://fcm.googleapis.com/fcm/send/abc", "keys": {"p256dh": key, "auth": key}}}).json()
    push = next(c for c in channels["channels"] if c["kind"] == "webpush")
    monkeypatch.setattr(get_settings(), "vapid_public_key", "set")
    monkeypatch.setattr(get_settings(), "vapid_private_key", "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAE")
    if problem == "unreachable":
        def no_route(**_: object) -> None:
            raise requests.ConnectionError("no route to /fcm/send/abc")

        monkeypatch.setattr(webpush_module, "webpush", no_route)
    test = client.post(f"/api/channels/{push['id']}/test")
    assert test.status_code == 502 and test.json()["error"]["code"] == "send_failed"
    [error] = [c["last_error"] for c in client.get("/api/channels").json()["channels"] if c["last_error"]]
    assert error.startswith("webpush: ") and "abc" not in error  # the endpoint stays on the server


def test_a_telegram_chat_belongs_to_one_account_at_a_time(app, sf):
    sam, robin = make_client(app), make_client(app)
    sign_in(sam, sf, "sam@example.com", "Sam")
    sign_in(robin, sf, "robin@example.com", "Robin")
    for update_id, client in enumerate((sam, robin), start=1):
        link = client.post("/api/channels/telegram/link").json()
        start = {"update_id": update_id, "message": {"chat": {"id": 4242}, "from": {"username": "shared"},
                                                     "text": f"/start {link['start_token']}"}}
        assert client.post("/telegram/webhook", json=start, headers=WEBHOOK).status_code == 200
    assert "telegram" not in kinds(sam)
    assert "telegram" in kinds(robin)


def test_the_only_way_back_into_an_account_cannot_be_removed(app, client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    person = add_person(client, "Alex")
    token = client.post(f"/api/people/{person['id']}/invite").json()["url"].rsplit("/", 1)[1]
    guest = make_client(app)
    guest.post(f"/i/{token}/guest", data={"name": "Alex", "rhythm": "30"}, follow_redirects=False)
    with sf() as db:
        alex = db.scalar(select(AppUser).where(AppUser.display_name == "Alex"))
        db.add(PasskeyCredential(user_id=alex.id, credential_id=b"cred-1", public_key=b"pk", sign_count=0,
                                 transports=[], name="Phone", created_at=START))
        db.commit()
    [passkey] = guest.get("/api/auth/passkeys").json()["passkeys"]
    response = guest.delete(f"/api/auth/passkeys/{passkey['id']}")
    assert response.status_code == 409 and response.json()["error"]["code"] == "last_sign_in_method"


def test_the_built_app_is_served_with_the_right_caching(tmp_path, monkeypatch, clock):
    (tmp_path / "assets").mkdir()
    (tmp_path / "fonts").mkdir()
    (tmp_path / "index.html").write_text("<div id=root></div>")
    (tmp_path / "assets" / "app-abc123.js").write_text("1")
    (tmp_path / "fonts" / "instrument-sans-latin.woff2").write_bytes(b"font")
    monkeypatch.setattr(get_settings(), "frontend_dist", str(tmp_path))
    client = make_client(create_app(clock=clock))
    assert client.get("/assets/app-abc123.js").headers["cache-control"].endswith("immutable")
    font = client.get("/fonts/instrument-sans-latin.woff2")
    assert font.headers["cache-control"] == "public, max-age=2592000"
    page = client.get("/people/anything")
    assert "id=root" in page.text and page.headers["cache-control"] == "no-cache"
    assert "default-src 'self'" in page.headers["content-security-policy"]
    direct = client.get("/index.html")
    assert (direct.headers["cache-control"], direct.headers["content-security-policy"]) == (
        page.headers["cache-control"], page.headers["content-security-policy"])
    assert client.get("/api/config").json()["deletion_grace_days"] == 30

    # A file from another version of the app. The page in its place would be cached as a script.
    assert client.get("/assets/app-older.js").status_code == 404
    for path in ("/%00", "/a%00b", "/" + "a" * 5000, "/..%2f..%2fetc%2fpasswd"):
        assert "id=root" in client.get(path).text, path[:20]


def test_text_the_database_cannot_store_is_refused(client, sf):
    response = client.post("/api/auth/magic-link", json={"email": "sam@example.com", "next": "/a\x00b"})
    assert response.status_code == 422 and response.json()["error"]["code"] == "invalid"


def test_a_database_error_leaves_out_the_values_of_the_statement(db):
    with pytest.raises(DBAPIError) as refused:
        db.execute(text("SELECT no_such_column WHERE :name = ''"), {"name": "Alex"})
    assert "no_such_column" in str(refused.value) and "Alex" not in str(refused.value)
