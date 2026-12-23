"""Two requests at the same moment. A deadlock would show up as an `OperationalError`, which is what
the test client raises in place of a 500."""

from __future__ import annotations

import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import partial

from sqlalchemy import func, select

from stayclose.models import Connection

from .conftest import add_person, connect_pair, make_client, sign_in


def at_once(*calls: Callable) -> list[int | str]:
    """Each call's status code, or the name of the error it raised."""
    barrier = threading.Barrier(len(calls))

    def run(call: Callable) -> int | str:
        barrier.wait()
        try:
            return call().status_code
        except Exception as exc:
            return type(exc).__name__

    with ThreadPoolExecutor(len(calls)) as pool:
        return list(pool.map(run, calls))


def test_two_friends_logging_the_same_catch_up(app, sf, clock):
    alex, jamie, alex_view, jamie_view = connect_pair(app, sf, clock)
    for n in range(1, 11):
        clock.advance(days=5)
        assert at_once(
            partial(alex.post, f"/api/people/{alex_view['id']}/catch-ups", json={"medium": "in_person"}),
            partial(jamie.post, f"/api/people/{jamie_view['id']}/catch-ups", json={"medium": "in_person"}),
        ) == [200, 200]
        history = alex.get(f"/api/people/{alex_view['id']}").json()["history"]
        assert len(history) == n and history[0]["both_logged"] is True


def test_a_friend_logging_while_you_change_mode(app, sf, clock):
    alex, jamie, alex_view, jamie_view = connect_pair(app, sf, clock)
    for name in ("Maya", "Arjun", "Nadia"):
        add_person(alex, name)
        add_person(jamie, name)
    for n in range(12):
        clock.advance(days=5)
        # Both ways round: whether they can deadlock depends on whose contact has the lower id.
        (logs, view), changes = ((alex, alex_view), jamie) if n % 2 else ((jamie, jamie_view), alex)
        assert at_once(
            partial(logs.post, f"/api/people/{view['id']}/catch-ups", json={"medium": "call"}),
            partial(changes.put, "/api/me/mode", json={"mode": "active" if n % 4 > 1 else "quiet"}),
        ) == [200, 200]


def test_a_friend_logging_while_you_leave(app, sf, clock):
    for n in range(4):
        alex, jamie, alex_view, jamie_view = connect_pair(app, sf, clock, tag=str(n))
        assert at_once(
            partial(alex.post, f"/api/people/{alex_view['id']}/catch-ups", json={"medium": "call"}),
            partial(jamie.post, f"/api/connections/{alex_view['connection_id']}/leave", json={}),
        ) == [200, 200]
        # Whichever came first, it's in Alex's history and never in Jamie's.
        assert len(alex.get(f"/api/people/{alex_view['id']}").json()["history"]) == 1
        assert jamie.get(f"/api/people/{jamie_view['id']}").json()["history"] == []


def test_two_people_accepting_each_others_invites(app, sf, clock):
    alex, jamie = make_client(app), make_client(app)
    sign_in(alex, sf, "alex@example.com", "Alex")
    sign_in(jamie, sf, "jamie@example.com", "Jamie")

    def invite(client, name: str) -> str:
        person = add_person(client, name)
        return client.post(f"/api/people/{person['id']}/invite").json()["url"].rsplit("/", 1)[1]

    for _ in range(5):
        from_alex, from_jamie = invite(alex, "Jamie"), invite(jamie, "Alex")
        accepted = at_once(
            partial(jamie.post, f"/i/{from_alex}/accept", data={"rhythm": "7"}, follow_redirects=False),
            partial(alex.post, f"/i/{from_jamie}/accept", data={"rhythm": "7"}, follow_redirects=False),
        )
        assert sorted(accepted) == [303, 409]
        with sf() as db:
            assert db.scalar(select(func.count()).where(Connection.state == "active")) == 1
        for client in (alex, jamie):
            for person in client.get("/api/people").json()["people"]:
                client.delete(f"/api/people/{person['id']}")
