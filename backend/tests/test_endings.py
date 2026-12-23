"""Leaving, removing, blocking and deleting an account: what the other person can tell (no more than
from a pause that never ends), and which catch-ups each of them keeps."""

from __future__ import annotations

import json
import re

import pytest
from sqlalchemy import select

from stayclose.models import Connection

from .conftest import add_person, connect_pair, last_link, token_from_link

UUID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")

# Ways out of a connection. `p` is the user's contact, `c` the connection.
ENDINGS = {
    "leave": lambda user, p, c: user.post(f"/api/connections/{c}/leave", json={"keep_private": True}),
    "remove": lambda user, p, c: user.delete(f"/api/people/{p}"),
    "block": lambda user, p, c: user.post(f"/api/connections/{c}/block"),
    "reset": lambda user, p, c: user.post("/api/me/reset-connections"),
}
# What the other person might do next.
ACTIONS = {
    "look": lambda user, p, c: user.get("/api/today"),
    "change the rhythm": lambda user, p, c: user.patch(f"/api/people/{p}", json={"cadence_days": 90}),
    "change the closeness": lambda user, p, c: user.patch(f"/api/people/{p}", json={"layer": 50}),
    "ask for a slower rhythm": lambda user, p, c: user.post(f"/api/people/{p}/slower", json={"accept": True}),
    "log a catch-up": lambda user, p, c: user.post(f"/api/people/{p}/catch-ups", json={"medium": "call"}),
    "log an older one": lambda user, p, c: user.post(
        f"/api/people/{p}/catch-ups", json={"medium": "call", "occurred_on": "2026-02-10"}),
    "tap to reach out": lambda user, p, c: user.post(f"/api/people/{p}/reach-out", json={"medium": "text"}),
    "say not this week": lambda user, p, c: user.post(f"/api/people/{p}/not-this-week"),
    "pause": lambda user, p, c: user.post(f"/api/connections/{c}/pause", json={"until": "2026-04-30"}),
    "resume": lambda user, p, c: user.post(f"/api/connections/{c}/resume"),
    "change the settings": lambda user, p, c: user.patch(
        f"/api/connections/{c}", json={"preferred_cadence_days": 14, "allow_nudges": True}),
    "think of them": lambda user, p, c: user.post(f"/api/connections/{c}/thinking-of-you"),
    "invite them": lambda user, p, c: user.post(f"/api/people/{p}/invite"),
}


def everything_seen(client, person_id: str) -> dict:
    """Every screen and the export. Ids are numbered in order of appearance, so that what two
    different people see can be compared."""
    export = client.get("/api/me/export").json()
    seen = {
        "person": client.get(f"/api/people/{person_id}").json(),
        "people": client.get("/api/people").json(),
        "today": client.get("/api/today").json(),
        "export": {key: export[key] for key in ("people", "connections", "invites_sent")},
    }
    numbers: dict[str, str] = {}
    return json.loads(UUID.sub(lambda m: numbers.setdefault(m[0], f"id {len(numbers)}"), json.dumps(seen)))


def rest_for_good(user, p, c):
    """All that an ending may look like."""
    user.patch(f"/api/connections/{c}", json={"allow_nudges": False, "share_status": False})
    return user.post(f"/api/connections/{c}/pause", json={})


def jamies_side(app, sf, clock, tag: str, what_alex_does, action: str) -> tuple:
    """What Jamie is told, and sees, on doing something after Alex has done something."""
    alex, jamie, alex_view, jamie_view = connect_pair(app, sf, clock, inviter_layer=15, invitee_rhythm=7,
                                                      tag=tag)
    conn = alex_view["connection_id"]
    alex.patch(f"/api/connections/{conn}", json={"allow_nudges": True})  # so Jamie's rhythm is their own
    alex.post(f"/api/people/{alex_view['id']}/catch-ups", json={"medium": "video"})
    assert what_alex_does(alex, alex_view["id"], conn).is_success
    answer = ACTIONS[action](jamie, jamie_view["id"], conn)
    return answer.status_code, answer.json().get("error"), everything_seen(jamie, jamie_view["id"])


@pytest.mark.parametrize("action", ACTIONS)
def test_whatever_you_try_an_ending_looks_like_an_endless_pause(app, sf, clock, action):
    resting = jamies_side(app, sf, clock, "1", rest_for_good, action)
    assert jamies_side(app, sf, clock, "2", ENDINGS["leave"], action) == resting
    assert jamies_side(app, sf, clock, "3", ENDINGS["remove"], action) == resting


def test_every_way_out_looks_the_same(app, sf, clock):
    resting = jamies_side(app, sf, clock, "1", rest_for_good, "log a catch-up")
    assert jamies_side(app, sf, clock, "2", ENDINGS["block"], "log a catch-up") == resting
    assert jamies_side(app, sf, clock, "3", ENDINGS["reset"], "log a catch-up") == resting


@pytest.mark.parametrize("ending", ["leave", "block"])
def test_nothing_they_do_afterwards_shows(app, sf, clock, ending):
    alex, jamie, alex_view, jamie_view = connect_pair(app, sf, clock)
    person = f"/api/people/{alex_view['id']}"
    alex.post(f"{person}/catch-ups", json={"medium": "video"})
    clock.advance(days=3)
    tap = alex.post(f"{person}/reach-out", json={"medium": "call"}).json()["catch_up_id"]
    assert ENDINGS[ending](alex, alex_view["id"], alex_view["connection_id"]).is_success
    before = everything_seen(jamie, jamie_view["id"])

    for response in (
        alex.post(f"/api/catch-ups/{tap}/confirm"),  # the question was open when they left
        alex.post(f"{person}/catch-ups", json={"medium": "text"}),
        alex.patch("/api/me", json={"display_name": "Alexandra"}),
        alex.put("/api/me/mode", json={"mode": "away"}),
        alex.put("/api/me/mode", json={"mode": "active"}),
        alex.patch(person, json={"cadence_days": 365}),
    ):
        assert response.is_success
    assert everything_seen(jamie, jamie_view["id"]) == before
    assert alex.delete(person).is_success  # the catch-up Jamie can see was logged on this contact
    assert everything_seen(jamie, jamie_view["id"]) == before


# --- What each person keeps -------------------------------------------------------------------


def log_four(alex, jamie, alex_view, jamie_view, clock) -> None:
    """One catch-up that Alex logged, one that Jamie did, and two that both did."""
    a = (alex, alex_view["id"])
    j = (jamie, jamie_view["id"])
    for medium, people in (("text", [a]), ("call", [j]), ("video", [a, j]), ("in_person", [j, a])):
        clock.advance(days=5)
        for client, person in people:
            assert client.post(f"/api/people/{person}/catch-ups", json={"medium": medium}).is_success


def kept(client, person_id: str) -> dict[str, str]:
    """The history, as {medium: who it says logged it}."""
    person = client.get(f"/api/people/{person_id}").json()
    return {
        h["medium"]: ("shared, " if h["shared"] else "")
        + ("both" if h["both_logged"] else "me" if h["logged_by_me"] else "them")
        for h in person["history"]
    }


def test_leaving_keeps_the_catch_ups_you_logged(app, sf, clock):
    alex, jamie, alex_view, jamie_view = connect_pair(app, sf, clock)
    log_four(alex, jamie, alex_view, jamie_view, clock)
    everything = {"text": "shared, them", "call": "shared, me", "video": "shared, both",
                  "in_person": "shared, both"}
    assert kept(jamie, jamie_view["id"]) == everything

    ENDINGS["leave"](alex, alex_view["id"], alex_view["connection_id"])
    assert kept(alex, alex_view["id"]) == {"text": "me", "video": "me", "in_person": "me"}
    assert kept(jamie, jamie_view["id"]) == everything


def come_back(client, sf, email: str) -> None:
    client.post("/api/auth/magic-link", json={"email": email})
    client.post("/api/auth/magic-link/verify", json={"token": token_from_link(last_link(sf, email))})
    assert client.post("/api/me/restore").status_code == 200


@pytest.mark.parametrize("removed_first", [False, True])
def test_a_deleted_account_takes_only_its_own_catch_ups(app, sf, clock, removed_first):
    alex, jamie, alex_view, jamie_view = connect_pair(app, sf, clock)
    log_four(alex, jamie, alex_view, jamie_view, clock)
    if removed_first:
        ENDINGS["remove"](alex, alex_view["id"], alex_view["connection_id"])
        assert len(kept(jamie, jamie_view["id"])) == 4
    alex.delete("/api/me")
    assert kept(jamie, jamie_view["id"]) == {"call": "me", "video": "me", "in_person": "me"}

    if not removed_first:
        come_back(alex, sf, "alex@example.com")
        assert kept(alex, alex_view["id"]) == {"text": "me", "video": "me", "in_person": "me"}


def test_a_restored_account_can_stay_close_with_people_again(app, sf, clock):
    alex, jamie, alex_view, jamie_view = connect_pair(app, sf, clock)
    alex.delete("/api/me")
    come_back(alex, sf, "alex@example.com")
    mine = alex.get(f"/api/people/{alex_view['id']}").json()
    assert mine["shared"] is False and mine["resting"] is None
    assert alex.post(f"/api/people/{alex_view['id']}/invite").status_code == 201


def test_staying_close_again_keeps_the_earlier_catch_ups(app, sf, clock):
    alex, jamie, alex_view, jamie_view = connect_pair(app, sf, clock)
    log_four(alex, jamie, alex_view, jamie_view, clock)
    ENDINGS["leave"](alex, alex_view["id"], alex_view["connection_id"])

    token = alex.post(f"/api/people/{alex_view['id']}/invite").json()["url"].rsplit("/", 1)[1]
    jamie.post(f"/i/{token}/accept", data={"rhythm": "7"}, follow_redirects=False)
    assert jamie.get(f"/api/people/{jamie_view['id']}").json()["resting"] is None
    assert kept(jamie, jamie_view["id"]) == {"text": "them", "call": "me", "video": "me", "in_person": "me"}
    assert kept(alex, alex_view["id"]) == {"text": "me", "video": "me", "in_person": "me"}

    alex.delete("/api/me")
    assert kept(jamie, jamie_view["id"]) == {"call": "me", "video": "me", "in_person": "me"}


def test_blocking_from_an_invite_left_open_in_another_tab(app, sf, clock):
    """Jamie accepts in one tab. The invite, with its Block button, is still open in another."""
    alex, jamie, alex_view, jamie_view = connect_pair(app, sf, clock)
    again = add_person(alex, "Jamie again")
    token = alex.post(f"/api/people/{again['id']}/invite").json()["url"].rsplit("/", 1)[1]
    assert "Done" in jamie.post(f"/i/{token}/block").text
    with sf() as db:
        assert db.scalar(select(Connection.state)) == "ended"
    assert jamie.get(f"/api/people/{jamie_view['id']}").json()["shared"] is False
