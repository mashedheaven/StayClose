"""The mutual upgrade: invites, the server-rendered landing page and acceptance."""

from __future__ import annotations

import re
from datetime import timedelta
from html import unescape

from sqlalchemy import func, select

from stayclose.models import (
    AnalyticsEvent,
    AppUser,
    Connection,
    ConnectionMember,
    Invite,
    TrackedContact,
)
from stayclose.security import hash_token

from .conftest import (
    START,
    add_person,
    connect_pair,
    last_link,
    make_client,
    sign_in,
    token_from_link,
    visit_from_page,
)

BROWSER_UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Mobile Safari"


def invite_for(client, person_id: str) -> tuple[dict, str]:
    response = client.post(f"/api/people/{person_id}/invite")
    assert response.status_code == 201, response.text
    data = response.json()
    return data, data["url"].rsplit("/", 1)[1]


def events(sf) -> list[str]:
    with sf() as db:
        return [e.name for e in db.scalars(select(AnalyticsEvent).order_by(AnalyticsEvent.id))]


def test_invite_token_is_random_single_use_and_stored_hashed(client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    person = add_person(client, "Alex")
    data, token = invite_for(client, person["id"])
    assert data["url"] == f"http://localhost:5173/i/{token}" and len(token) >= 22
    assert token in data["share_text"] and data["share_text"].startswith("Hey Alex, ")
    with sf() as db:
        invite = db.scalar(select(Invite))
        assert invite.token_hash == hash_token(token)
    assert client.get(f"/api/people/{person['id']}").json()["invite"]["state"] == "sent"


def test_landing_page_previews_well_and_ignores_link_preview_bots(app, client, sf):
    sign_in(client, sf, "sam@example.com", "Sam Tan")
    person = add_person(client, "Alex")
    _, token = invite_for(client, person["id"])
    visitor = make_client(app)

    bot = visitor.get(f"/i/{token}", headers={"User-Agent": "WhatsApp/2.24.1 A"})
    assert bot.status_code == 200
    assert '<meta property="og:title" content="Sam Tan would like to stay close with you">' in bot.text
    assert "invite_opened" not in events(sf)

    page = visitor.get(f"/i/{token}", headers={"User-Agent": BROWSER_UA})
    assert "Sam Tan would like to stay close with you" in page.text
    assert "What Sam will see" in page.text and "What stays private" in page.text
    # Regression: "no-referrer" made real browsers send `Origin: null` on the page's own forms.
    assert page.headers["referrer-policy"] == "same-origin"
    policy = page.headers["content-security-policy"]
    assert "script-src 'nonce-" in policy and "font-src 'self'" in policy
    # The policy blocks style attributes, and nothing may load from another site.
    assert " style=" not in page.text
    assert not re.findall(r"(?:src|href|url)[=(]\"https?://(?!localhost:5173)", page.text)
    assert events(sf).count("invite_opened") == 1


def test_forms_posted_with_a_null_origin_are_refused(app, client, sf):
    """Browsers send `Origin: null` from opaque or no-referrer contexts; that is never us."""
    sign_in(client, sf, "sam@example.com", "Sam")
    person = add_person(client, "Alex")
    _, token = invite_for(client, person["id"])
    from fastapi.testclient import TestClient

    opaque = TestClient(app, base_url="http://testserver", headers={"Origin": "null"})
    response = opaque.post(f"/i/{token}/guest", data={"name": "Mallory", "rhythm": "7"})
    assert response.status_code == 403


def test_guest_accepts_with_just_a_name(app, client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    person = add_person(client, "Alex", layer=15)
    _, token = invite_for(client, person["id"])
    guest = make_client(app)
    guest.get(f"/i/{token}", headers={"User-Agent": BROWSER_UA})

    response = guest.post(f"/i/{token}/guest",
                          data={"name": "Alex", "rhythm": "30", "tz": "Asia/Singapore"},
                          follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"].endswith("?welcome=1")
    me = guest.get("/api/me").json()
    assert me["display_name"] == "Alex" and me["is_guest"] is True and me["email"] is None

    [mine] = guest.get("/api/people").json()["people"]
    assert mine["display_name"] == "Sam" and mine["shared"] is True
    theirs = client.get(f"/api/people/{person['id']}").json()
    assert theirs["shared"] is True and theirs["friend_name"] == "Alex"
    assert theirs["friend_status"] == {"availability": "open", "life_update": None}
    assert theirs["invite"]["state"] == "connected"
    funnel = [e for e in events(sf) if e.startswith("invite_")]
    assert funnel == ["invite_sent", "invite_opened", "invite_accepted"]


def test_a_guests_name_stays_on_one_line(app, client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    _, token = invite_for(client, add_person(client, "Alex")["id"])
    guest = make_client(app)
    guest.post(f"/i/{token}/guest", data={"name": " Alex\r\nTan\x00", "rhythm": "30"}, follow_redirects=False)
    assert guest.get("/api/me").json()["display_name"] == "Alex Tan"


def test_the_slower_rhythm_wins_unless_nudges_are_welcome(app, sf, clock):
    alex, jamie, alex_view, jamie_view = connect_pair(app, sf, clock, inviter_layer=5, invitee_rhythm=30)
    assert alex_view["connection"]["shared_cadence_days"] == 30
    assert alex_view["cadence_days"] == 30  # Alex prefers weekly, but Jamie's slower rhythm wins
    assert jamie_view["cadence_days"] == 30

    jamie.patch(f"/api/connections/{jamie_view['connection_id']}", json={"allow_nudges": True})
    assert alex.get(f"/api/people/{alex_view['id']}").json()["cadence_days"] == 7


def test_invite_works_once(app, client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    person = add_person(client, "Alex")
    _, token = invite_for(client, person["id"])
    first = make_client(app)
    first.post(f"/i/{token}/guest", data={"name": "Alex", "rhythm": "7"}, follow_redirects=False)

    # A forwarded link can't be used to hijack the connection.
    second = make_client(app)
    assert "already been used" in second.get(f"/i/{token}").text
    replay = second.post(f"/i/{token}/guest", data={"name": "Mallory", "rhythm": "7"},
                         follow_redirects=False)
    assert replay.status_code == 409
    with sf() as db:
        assert len(db.scalars(select(ConnectionMember)).all()) == 2


def test_a_guest_whose_answer_got_lost_still_gets_in(app, client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    person = add_person(client, "Alex")
    _, token = invite_for(client, person["id"])
    guest = make_client(app)
    form = {"name": "Alex", "rhythm": "7", "visit": visit_from_page(guest.get(f"/i/{token}"))}

    # The first answer never arrives (a weak signal, or a second tap on the button), so neither
    # does its cookie. The page is all the browser has.
    accepted = make_client(app).post(f"/i/{token}/guest", data=form, follow_redirects=False)
    assert guest.get("/api/me").status_code == 401
    again = guest.post(f"/i/{token}/guest", data=form, follow_redirects=False)
    assert again.status_code == 303 and again.headers["location"] == accepted.headers["location"]
    assert guest.get("/api/me").json()["display_name"] == "Alex"
    assert [p["display_name"] for p in client.get("/api/people").json()["people"]] == ["Alex"]
    with sf() as db:
        assert db.scalar(select(func.count()).select_from(AppUser)) == 2

    # Opening the link again leads to Sam as well, until they stop staying close.
    [sam] = guest.get("/api/people").json()["people"]
    reopened = guest.get(f"/i/{token}", follow_redirects=False)
    assert reopened.status_code == 303 and reopened.headers["location"] == f"/people/{sam['id']}"
    guest.post(f"/api/connections/{sam['connection_id']}/leave", json={})
    assert "already been used" in guest.get(f"/i/{token}").text


def test_only_the_page_they_said_yes_on_leads_back_in(app, client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    _, token = invite_for(client, add_person(client, "Alex")["id"])
    guest, onlooker = make_client(app), make_client(app)
    page, other_page = guest.get(f"/i/{token}"), onlooker.get(f"/i/{token}")
    assert "set-cookie" not in page.headers  # looking at an invite leaves nothing behind
    seen = visit_from_page(page)

    # The browser never chooses the session, and the page doesn't give it away.
    planted = "a" * len(seen)
    guest.cookies.set("sc_session", planted)
    accepted = guest.post(f"/i/{token}/guest", data={"name": "Alex", "rhythm": "7", "visit": seen},
                          follow_redirects=False)
    session = accepted.cookies["sc_session"]
    assert session not in (planted, seen) and len(session) == len(planted)
    for guess in (planted, seen):
        assert make_client(app).get("/api/me", headers={"Cookie": f"sc_session={guess}"}).status_code == 401

    for value in (visit_from_page(other_page), "", "a guess"):
        refused = onlooker.post(f"/i/{token}/guest", follow_redirects=False,
                                data={"name": "Mallory", "rhythm": "7", "visit": value})
        assert refused.status_code == 409 and "set-cookie" not in refused.headers

    # Nor does it lead back in once they've signed out.
    make_client(app).post("/api/auth/logout", headers={"Cookie": f"sc_session={session}"})
    late = onlooker.post(f"/i/{token}/guest", data={"name": "Alex", "rhythm": "7", "visit": seen},
                         follow_redirects=False)
    assert late.status_code == 409 and "set-cookie" not in late.headers


def test_saying_yes_twice_leads_to_the_person(app, client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    _, token = invite_for(client, add_person(client, "Alex")["id"])
    alex = make_client(app)
    sign_in(alex, sf, "alex@example.com", "Alex")
    first, second = (alex.post(f"/i/{token}/accept", data={"rhythm": "7"}, follow_redirects=False)
                     for _ in range(2))
    assert (first.status_code, second.status_code) == (303, 303)
    assert first.headers["location"] == second.headers["location"]


def test_expiry_then_a_90_day_cooldown(app, client, sf, clock):
    sign_in(client, sf, "sam@example.com", "Sam")
    person = add_person(client, "Alex")
    _, token = invite_for(client, person["id"])
    clock.advance(days=8)
    visitor = make_client(app)
    assert "This invite has expired" in visitor.get(f"/i/{token}").text

    status = client.get(f"/api/people/{person['id']}").json()["invite"]
    # 90 days from the invite's expiry, always written in UTC whatever the database's time zone.
    assert status["state"] == "cooldown"
    assert status["can_invite_after"] == (START + timedelta(days=7 + 90)).isoformat()
    again = client.post(f"/api/people/{person['id']}/invite")
    assert again.status_code == 409 and again.json()["error"]["code"] == "invite_cooldown"
    # ...and shown to Sam as a date on Sam's own (Singapore) calendar.
    assert again.json()["error"]["message"] == "You can invite Alex again from 7 Jun 2026."
    clock.advance(days=45)
    assert client.post(f"/api/people/{person['id']}/invite").status_code == 409
    clock.advance(days=46)
    assert client.post(f"/api/people/{person['id']}/invite").status_code == 201


REACTIONS = ("ignore", "open", "decline", "block")


def receive(app, sf, reaction: str, token: str) -> None:
    """What the friend does with the link they were sent."""
    if reaction == "ignore":
        return
    friend = make_client(app)
    sign_in(friend, sf, f"{reaction}@example.com", "Alex")
    assert "Stay close as Alex" in friend.get(f"/i/{token}", headers={"User-Agent": BROWSER_UA}).text
    if reaction in ("decline", "block"):
        assert "won't be told" in friend.post(f"/i/{token}/{reaction}").text


def test_a_link_never_shows_how_it_was_received(app, client, sf, clock):
    """The inviter holds the link too, so hiding a decline in the app isn't enough: their own
    link has to look the same as well, signed in or in a private window."""
    sign_in(client, sf, "sam@example.com", "Sam")
    sent = {}
    for reaction in REACTIONS:
        person = add_person(client, "Alex")
        _, token = invite_for(client, person["id"])
        receive(app, sf, reaction, token)
        sent[reaction] = (person["id"], token)

    def seen_by_sam(person_id: str, token: str) -> list:
        answers = [client.get(f"/api/people/{person_id}").json()["invite"]]
        for browser in (client, make_client(app)):
            page = browser.get(f"/i/{token}")
            # Two values are random in every copy of the page.
            same = re.sub(r'(nonce|name="visit" value)="[\w-]+"', r"\1", page.text.replace(token, ""))
            answers += [page.status_code, same]
        return answers

    for days, state, own_page in ((0, "sent", "This is your own invite"),
                                  (8, "cooldown", "This invite has expired")):
        clock.advance(days=days)
        seen = {reaction: seen_by_sam(*link) for reaction, link in sent.items()}
        assert seen["ignore"][0]["state"] == state and own_page in seen["ignore"][2]
        for reaction in REACTIONS:
            assert seen[reaction] == seen["ignore"], f"{reaction} shows after {days} days"


def test_cancelling_never_shows_how_a_link_was_received(app, client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    after = {}
    for reaction in REACTIONS:
        person = add_person(client, "Alex")
        invite = f"/api/people/{person['id']}/invite"
        _, token = invite_for(client, person["id"])
        receive(app, sf, reaction, token)
        assert client.post(invite).json()["error"]["code"] == "invite_open"
        client.delete(invite)
        status = client.get(f"/api/people/{person['id']}").json()["invite"]
        after[reaction] = (status, client.post(invite).status_code)
    assert after == {reaction: ({"state": "none", "expires_at": None, "can_invite_after": None}, 201)
                     for reaction in REACTIONS}


def test_a_declined_link_still_works_after_a_change_of_mind(app, client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    person = add_person(client, "Alex")
    _, token = invite_for(client, person["id"])
    visitor = make_client(app)
    assert "open this link again" in visitor.post(f"/i/{token}/decline").text
    joined = visitor.post(f"/i/{token}/guest", data={"name": "Alex", "rhythm": "30"}, follow_redirects=False)
    assert joined.status_code == 303 and joined.headers["location"].startswith("/people/")
    assert client.get(f"/api/people/{person['id']}").json()["invite"]["state"] == "connected"
    assert "already been used" in make_client(app).get(f"/i/{token}").text  # still only once


def test_open_invites_are_limited(client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    for i in range(10):
        invite_for(client, add_person(client, f"Friend {i}", layer=15)["id"])
    eleventh = add_person(client, "One more", layer=15)
    response = client.post(f"/api/people/{eleventh['id']}/invite")
    assert response.status_code == 429 and response.json()["error"]["code"] == "too_many_invites"


def test_links_to_one_person_are_limited(client, sf, clock):
    """Cancelling replaces a lost link freely, but can't be used to keep asking."""
    sign_in(client, sf, "sam@example.com", "Sam")
    person = add_person(client, "Alex")
    invite = f"/api/people/{person['id']}/invite"
    for _ in range(3):
        invite_for(client, person["id"])
        client.delete(invite)
        clock.advance(days=1)
    status = client.get(f"/api/people/{person['id']}").json()["invite"]
    assert status["state"] == "cooldown"
    assert status["can_invite_after"] == (START + timedelta(days=90)).isoformat()  # from the first link
    assert client.post(invite).json()["error"]["code"] == "invite_cooldown"
    invite_for(client, add_person(client, "Jamie")["id"])  # other people aren't affected

    clock.advance(days=45)
    assert client.post(invite).json()["error"]["code"] == "invite_cooldown"
    clock.advance(days=42)  # 90 days after the first link
    invite_for(client, person["id"])


def test_unavailable_states_reveal_nothing(app, client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    person = add_person(client, "Alex")
    _, token = invite_for(client, person["id"])
    assert "This is your own invite" in client.get(f"/i/{token}").text

    blocked = make_client(app)
    sign_in(blocked, sf, "alex@example.com", "Alex")
    assert "Block Sam" in blocked.get(f"/i/{token}").text
    page = blocked.post(f"/i/{token}/block")
    assert "can't invite you again" in page.text

    person2 = add_person(client, "Alex again")
    _, token2 = invite_for(client, person2["id"])
    assert "This invite isn't available" in unescape(blocked.get(f"/i/{token2}").text)

    client.put("/api/me/mode", json={"mode": "away"})
    stranger = make_client(app)
    assert "This invite isn't available" in unescape(stranger.get(f"/i/{token2}").text)


def test_accepting_can_link_an_existing_private_contact(app, client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    person = add_person(client, "Alex")
    _, token = invite_for(client, person["id"])
    alex = make_client(app)
    sign_in(alex, sf, "alex@example.com", "Alex")
    existing = add_person(alex, "Sammy (uni)", layer=15, notes="Loves bouldering")

    assert "Sammy (uni)" in alex.get(f"/i/{token}").text
    response = alex.post(f"/i/{token}/accept", data={"rhythm": "30", "link_contact_id": existing["id"]},
                         follow_redirects=False)
    assert response.headers["location"].startswith(f"/people/{existing['id']}")
    people = alex.get("/api/people").json()["people"]
    assert len(people) == 1 and people[0]["shared"] and people[0]["display_name"] == "Sammy (uni)"
    assert alex.get(f"/api/people/{existing['id']}").json()["notes"] == "Loves bouldering"


def test_email_sign_in_returns_to_the_invite(app, client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    person = add_person(client, "Alex")
    _, token = invite_for(client, person["id"])
    visitor = make_client(app)
    page = visitor.post(f"/i/{token}/email", data={"email": "alex@example.com"})
    assert "Check your inbox" in page.text
    link_token = token_from_link(last_link(sf, "alex@example.com"))
    verified = visitor.post("/api/auth/magic-link/verify", json={"token": link_token}).json()
    assert verified["next"] == f"/i/{token}"
    assert "Stay close as alex" in visitor.get(f"/i/{token}").text


def test_connection_rows_after_acceptance(app, sf, clock):
    connect_pair(app, sf, clock)
    with sf() as db:
        [conn] = db.scalars(select(Connection)).all()
        members = db.scalars(select(ConnectionMember)).all()
        contacts = db.scalars(select(TrackedContact)).all()
    assert conn.state == "active" and len(members) == 2
    assert all(m.allow_nudges is False and m.share_status is True for m in members)
    assert {c.connection_id for c in contacts} == {conn.id}


def test_staying_close_again_carries_the_earlier_contact_over(app, sf, clock):
    alex, jamie, alex_view, jamie_view = connect_pair(app, sf, clock)
    jamie.patch(f"/api/people/{jamie_view['id']}", json={"notes": "Loves bouldering"})
    alex.post(f"/api/connections/{alex_view['connection_id']}/leave", json={"keep_private": True})

    _, token = invite_for(alex, alex_view["id"])  # Alex changes their mind
    page = jamie.get(f"/i/{token}", headers={"User-Agent": BROWSER_UA})
    assert "is already in your circle" in page.text
    response = jamie.post(f"/i/{token}/accept", data={"rhythm": "7"}, follow_redirects=False)
    assert response.status_code == 303

    assert [p["id"] for p in jamie.get("/api/people").json()["people"]] == [jamie_view["id"]]
    again = jamie.get(f"/api/people/{jamie_view['id']}").json()
    assert again["shared"] is True and again["resting"] is None
    assert again["notes"] == "Loves bouldering"


def test_an_account_awaiting_deletion_counts_as_signed_out_on_invite_pages(app, client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    person = add_person(client, "Alex")
    _, token = invite_for(client, person["id"])
    alex = make_client(app)
    sign_in(alex, sf, "alex@example.com", "Alex")
    assert alex.delete("/api/me").status_code == 200
    alex.post("/api/auth/magic-link", json={"email": "alex@example.com"})
    alex.post("/api/auth/magic-link/verify",
              json={"token": token_from_link(last_link(sf, "alex@example.com"))})
    assert alex.get("/api/me").json()["deletion_scheduled_for"] is not None

    page = alex.get(f"/i/{token}", headers={"User-Agent": BROWSER_UA})
    assert "Stay close as" not in page.text and "just with my name" in page.text
    response = alex.post(f"/i/{token}/accept", data={"rhythm": "30"}, follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == f"/i/{token}"
