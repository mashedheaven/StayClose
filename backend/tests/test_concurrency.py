"""Two requests at the same moment. A deadlock would show up as a 409 where another answer belongs."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import partial

from sqlalchemy import func, select, text

from stayclose.models import CatchUp, Connection, Reminder, ReminderChannel, TrackedContact
from stayclose.scheduler import TickResult, plan

from .conftest import (
    add_person,
    connect_pair,
    last_link,
    make_client,
    sign_in,
    token_from_link,
    visit_from_page,
)


def outcome(call: Callable) -> int | str:
    """The status code, or the name of the error it raised."""
    try:
        return call().status_code
    except Exception as exc:
        return type(exc).__name__


def at_once(*calls: Callable) -> list[int | str]:
    barrier = threading.Barrier(len(calls))

    def run(call: Callable) -> int | str:
        barrier.wait()
        return outcome(call)

    with ThreadPoolExecutor(len(calls)) as pool:
        return list(pool.map(run, calls))


def held_up_at(sf, row, *calls: Callable) -> list[int | str]:
    """Someone else has a lock on `row` until every call is waiting for one, each started once the
    call before it is. Forces the one bad order that `at_once` would only stumble on."""
    waiting = text("SELECT count(*) FROM pg_stat_activity"
                   " WHERE datname = current_database() AND wait_event_type = 'Lock'")
    with ThreadPoolExecutor(len(calls)) as pool, sf() as holder, sf() as watcher:
        holder.execute(select(type(row)).where(type(row).id == row.id).with_for_update())
        running = []
        for n, call in enumerate(calls, 1):
            running.append(pool.submit(outcome, call))
            give_up = time.monotonic() + 5
            while watcher.scalar(waiting) < n and time.monotonic() < give_up:
                watcher.rollback()  # each look needs a fresh snapshot
                time.sleep(0.01)
        holder.rollback()
        return [call.result() for call in running]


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


def someone_they_left(app, sf, clock):
    """Alex logged a catch-up, then left and kept Jamie privately. The entry sits with Alex's contact
    and is still in the log that Jamie sees, so changes from either side reach it."""
    alex, jamie, alex_view, jamie_view = connect_pair(app, sf, clock)
    clock.advance(days=5)
    alex.post(f"/api/people/{alex_view['id']}/catch-ups", json={"medium": "call"})
    alex.post(f"/api/connections/{alex_view['connection_id']}/leave", json={})
    with sf() as db:
        entry = db.scalars(select(CatchUp).where(CatchUp.tracked_contact_id == alex_view["id"],
                                                 CatchUp.status == "confirmed")).one()
    return alex, jamie, alex_view, jamie_view, entry


def test_removing_someone_you_left_while_deleting_your_account(app, sf, clock):
    alex, _, alex_view, _, entry = someone_they_left(app, sf, clock)
    assert held_up_at(
        sf, entry,
        partial(alex.delete, "/api/me"),
        partial(alex.delete, f"/api/people/{alex_view['id']}"),
    ) == [200, 204]


def test_removing_someone_you_left_while_they_log_the_same_catch_up(app, sf, clock):
    alex, jamie, alex_view, jamie_view, entry = someone_they_left(app, sf, clock)
    assert held_up_at(
        sf, entry,
        partial(alex.delete, f"/api/people/{alex_view['id']}"),
        partial(jamie.post, f"/api/people/{jamie_view['id']}/catch-ups", json={"medium": "call"}),
    ) == [204, 200]
    assert len(jamie.get(f"/api/people/{jamie_view['id']}").json()["history"]) == 1


def test_an_old_invite_tab_while_a_friend_logs_a_catch_up(app, sf, clock):
    alex, jamie = make_client(app), make_client(app)
    sign_in(alex, sf, "alex@example.com", "Alex")
    sign_in(jamie, sf, "jamie@example.com", "Jamie")
    person = add_person(alex, "Jamie")
    invite = alex.post(f"/api/people/{person['id']}/invite").json()["url"].rsplit("/", 1)[1]
    accept = partial(jamie.post, f"/i/{invite}/accept", follow_redirects=False)
    accepted = accept(data={"rhythm": "7"}).headers["location"]
    jamies_id = accepted.split("/people/")[1].split("?")[0]
    clock.advance(days=5)
    with sf() as db:
        jamies_contact = db.get(TrackedContact, jamies_id)
    assert held_up_at(
        sf, jamies_contact,
        partial(accept, data={"rhythm": "7", "link_contact_id": jamies_id}),
        partial(alex.post, f"/api/people/{person['id']}/catch-ups", json={"medium": "call"}),
    ) == [303, 200]  # it leads to Alex, as it did the first time


def test_removing_someone_while_their_reminder_goes_out(app, client, sf, clock):
    sign_in(client, sf, "sam@example.com", "Sam")
    person = add_person(client, "Alex", last_caught_up="long_ago")
    clock.advance(hours=3)  # 09:00 in Singapore
    plan(sf, clock.now(), TickResult())
    with sf() as db:
        # Three ignored reminders, so sending this one also marks Alex to ask about a slower rhythm.
        db.get(TrackedContact, person["id"]).ignored_reminders = 3
        db.commit()
        reminder = db.scalars(select(Reminder)).one()
    worker = {"Authorization": "Bearer test-tasks-token"}
    assert held_up_at(
        sf, reminder,
        partial(make_client(app).post, "/tasks/tick", headers=worker),
        partial(client.delete, f"/api/people/{person['id']}"),
    ) == [200, 204]


def test_removing_someone_while_changing_mode(client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    person = add_person(client, "Alex")
    with sf() as db:
        contact = db.get(TrackedContact, person["id"])
    assert held_up_at(
        sf, contact,
        partial(client.delete, f"/api/people/{person['id']}"),
        partial(client.put, "/api/me/mode", json={"mode": "quiet"}),
    ) == [204, 200]


def test_a_clash_asks_to_try_again(client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    with sf() as db:
        channel = db.scalars(select(ReminderChannel)).one()
    turning_off = partial(client.patch, f"/api/channels/{channel.id}", json={"enabled": False})
    assert held_up_at(
        sf, channel, partial(client.delete, f"/api/channels/{channel.id}"), turning_off) == [204, 409]
    assert turning_off().status_code == 404  # the second try finds out why


def test_two_sign_in_links_for_one_new_address(app, client, sf):
    for n in range(5):
        email = f"new{n}@example.com"
        links = []
        for _ in range(2):
            client.post("/api/auth/magic-link", json={"email": email})
            links.append(token_from_link(last_link(sf, email)))
        browsers = [make_client(app), make_client(app)]
        assert at_once(*(partial(browser.post, "/api/auth/magic-link/verify", json={"token": link})
                         for browser, link in zip(browsers, links, strict=True))) == [200, 200]
        first, second = (browser.get("/api/me").json() for browser in browsers)
        assert first["email"] == second["email"] == email and first["id"] == second["id"]


def test_a_guest_tapping_yes_twice(app, client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    for n in range(5):
        person = add_person(client, f"Guest {n}")
        invite = client.post(f"/api/people/{person['id']}/invite").json()["url"].rsplit("/", 1)[1]
        taps = [make_client(app), make_client(app)]
        form = {"name": "Alex", "rhythm": "7", "visit": visit_from_page(taps[0].get(f"/i/{invite}"))}
        assert at_once(*(partial(tap.post, f"/i/{invite}/guest", follow_redirects=False, data=form)
                         for tap in taps)) == [303, 303]
        assert [tap.get("/api/me").status_code for tap in taps] == [200, 200]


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
