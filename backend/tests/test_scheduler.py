"""Time-travel tests for the reminder engine: the clock is stepped through simulated days and the
real scheduler runs against PostgreSQL after every step."""

from __future__ import annotations

import threading
import uuid
from collections import Counter
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from stayclose.models import AppUser, Reminder, ReminderChannel, TrackedContact
from stayclose.scheduler import TickResult, plan, tick
from stayclose.services.contacts import ContactInput, create_contact
from stayclose.services.users import create_user

from .conftest import add_person, connect_pair, outbox, sign_in

SG = ZoneInfo("Asia/Singapore")


def simulate(sf, clock, *, days: float, step_hours: float = 3) -> list[TickResult]:
    """Advance the clock in steps, running a scheduler tick after each one."""
    results = []
    end = clock.now() + timedelta(days=days)
    while clock.now() < end:
        clock.advance(hours=step_hours)
        results.append(tick(sf, clock.now()))
    return results


def reminders(sf, outcome: str | None = "sent") -> list[Reminder]:
    with sf() as db:
        stmt = select(Reminder).order_by(Reminder.send_at)
        if outcome:
            stmt = stmt.where(Reminder.outcome == outcome)
        return list(db.scalars(stmt))


def digests(sf) -> list:
    return [m for m in outbox(sf, "email") if (m.meta or {}).get("kind") == "digest"]


def test_first_reminder_goes_out_at_the_digest_time(client, sf, clock):
    sign_in(client, sf, "sam@example.com", "Sam")
    add_person(client, "Alex", layer=5, last_caught_up="long_ago")  # due today

    assert tick(sf, clock.now()).planned == 0  # 06:00 in Singapore
    clock.advance(hours=2, minutes=59)
    assert tick(sf, clock.now()).planned == 0  # 08:59
    clock.advance(minutes=1)
    result = tick(sf, clock.now())  # 09:00
    assert (result.planned, result.digests_sent) == (1, 1)

    [sent] = reminders(sf)
    assert sent.send_at.astimezone(SG) == datetime(2026, 3, 2, 9, 0, tzinfo=SG)
    assert sent.channel == "email"
    [message] = digests(sf)
    assert message.subject == "Alex might enjoy hearing from you"
    assert "People appreciate hearing from you more than we tend to think." in message.body
    assert "overdue" not in message.body.lower()


def test_neglected_relationship_gets_one_reminder_per_cycle_for_90_days(client, sf, clock):
    sign_in(client, sf, "sam@example.com", "Sam")
    person = add_person(client, "Alex", layer=5, last_caught_up="long_ago")  # weekly

    simulate(sf, clock, days=15)
    assert client.get("/api/today").json()["slower"] == []
    simulate(sf, clock, days=75)

    sent = reminders(sf)
    local_days = [r.send_at.astimezone(SG).date() for r in sent]
    # Cycles start on days 0, 7, ..., 84: thirteen gentle reminders, never a daily barrage.
    assert len(sent) == 13
    assert local_days == [date(2026, 3, 2) + timedelta(days=7 * k) for k in range(13)]
    assert all(r.send_at.astimezone(SG).hour == 9 for r in sent)
    assert len(digests(sf)) == 13
    # After three ignored reminders, StayClose asks once whether to slow down.
    today = client.get("/api/today").json()
    assert today["slower"] == [{"id": person["id"], "name": "Alex"}]


def test_catching_up_pushes_the_next_reminder_back(client, sf, clock):
    sign_in(client, sf, "sam@example.com", "Sam")
    person = add_person(client, "Alex", layer=5, last_caught_up="long_ago")
    simulate(sf, clock, days=1)  # day-0 reminder sent
    client.post(f"/api/people/{person['id']}/catch-ups", json={"medium": "call"})  # day 1
    simulate(sf, clock, days=13)
    days = [r.send_at.astimezone(SG).date() for r in reminders(sf)]
    assert days == [date(2026, 3, 2), date(2026, 3, 10)]  # caught up on 3 Mar, so due 10 Mar


def test_at_most_three_people_per_digest_and_the_backlog_drains(client, sf, clock):
    sign_in(client, sf, "sam@example.com", "Sam")
    for name in ("A", "B", "C", "D", "E", "F"):
        add_person(client, name, layer=15, last_caught_up="long_ago")

    clock.advance(hours=3)  # 09:00
    first = tick(sf, clock.now())
    assert (first.planned, first.deferred, first.digests_sent) == (3, 3, 1)
    assert "(+3 more in the app)" in digests(sf)[0].body

    simulate(sf, clock, days=1)
    simulate(sf, clock, days=5)
    by_day = Counter(r.send_at.astimezone(SG).date() for r in reminders(sf))
    assert by_day == {date(2026, 3, 2): 3, date(2026, 3, 3): 3}
    assert len(digests(sf)) == 2


def test_reaching_out_before_the_digest_only_postpones_the_reminder(client, sf, clock):
    sign_in(client, sf, "sam@example.com", "Sam")
    alex = add_person(client, "Alex", layer=150, last_caught_up="long_ago")
    tap = client.post(f"/api/people/{alex['id']}/reach-out", json={"medium": "text"}).json()
    simulate(sf, clock, days=2)
    assert reminders(sf) == []  # waiting for "Did you catch up?"
    client.post(f"/api/catch-ups/{tap['catch_up_id']}/dismiss")  # not yet
    simulate(sf, clock, days=1)
    assert len(reminders(sf)) == 1  # not a year from now


def test_more_in_the_app_means_people_today_will_show(client, sf, clock):
    sign_in(client, sf, "sam@example.com", "Sam")
    people = [add_person(client, name, last_caught_up="long_ago") for name in "ABCDE"]
    client.post(f"/api/people/{people[0]['id']}/reach-out", json={"medium": "call"})
    clock.advance(hours=3)
    tick(sf, clock.now())
    [digest] = digests(sf)
    assert client.get("/api/today").json()["more_due"] == 1  # A is waiting for "Did you catch up?"
    assert "+1 more in the app" in digest.body and "+1 more in the app" in digest.html


def test_quiet_hours_and_time_zones(client, sf, clock):
    sign_in(client, sf, "sam@example.com", "Sam", timezone="America/New_York")
    client.patch("/api/me", json={"digest_time": "23:30"})  # inside quiet hours (22:00-08:00)
    add_person(client, "Alex", layer=5, last_caught_up="long_ago")
    simulate(sf, clock, days=2, step_hours=0.5)
    ny = ZoneInfo("America/New_York")
    first = reminders(sf)[0].send_at.astimezone(ny)
    assert (first.hour, first.minute) == (8, 0)


def test_weekly_digest_waits_for_the_chosen_day(client, sf, clock):
    sign_in(client, sf, "sam@example.com", "Sam")
    client.patch("/api/me", json={"digest_frequency": "weekly", "digest_weekday": 4})  # Friday
    add_person(client, "Alex", layer=15, last_caught_up="long_ago")  # due Monday
    simulate(sf, clock, days=8)
    [sent] = reminders(sf)
    assert sent.send_at.astimezone(SG) == datetime(2026, 3, 6, 9, 0, tzinfo=SG)


def test_never_two_digests_on_the_same_day(client, sf, clock):
    sign_in(client, sf, "sam@example.com", "Sam")
    add_person(client, "Alex", layer=5, last_caught_up="long_ago")
    clock.advance(hours=3)
    tick(sf, clock.now())  # 09:00 digest
    clock.advance(hours=6)  # 15:00
    bea = add_person(client, "Bea", layer=5, last_caught_up="long_ago")
    assert tick(sf, clock.now()).planned == 0  # waits for tomorrow's slot

    # Even a reminder that somehow lands today is held back by the dispatcher.
    with sf() as db:
        user = db.scalar(select(AppUser))
        db.add(Reminder(id=uuid.uuid4(), user_id=user.id, tracked_contact_id=uuid.UUID(bea["id"]),
                        cycle_due_date=date(2026, 3, 2), send_at=clock.now(), created_at=clock.now()))
        db.commit()
    result = tick(sf, clock.now())
    assert result.postponed == 1 and result.digests_sent == 0
    assert len(digests(sf)) == 1

    simulate(sf, clock, days=1)
    assert len(digests(sf)) == 2
    assert digests(sf)[1].created_at is not None


def test_reminder_is_dropped_if_you_caught_up_before_it_went_out(client, sf, clock):
    sign_in(client, sf, "sam@example.com", "Sam")
    person = add_person(client, "Alex", layer=5, last_caught_up="long_ago")
    with sf() as db:
        user = db.scalar(select(AppUser))
        db.add(Reminder(id=uuid.uuid4(), user_id=user.id, tracked_contact_id=uuid.UUID(person["id"]),
                        cycle_due_date=date(2026, 3, 2), send_at=clock.now(), created_at=clock.now()))
        db.commit()
    client.post(f"/api/people/{person['id']}/catch-ups", json={})
    result = tick(sf, clock.now())
    assert result.reminders_skipped == 1 and result.digests_sent == 0


def test_planning_is_idempotent_and_safe_with_concurrent_workers(sf, clock):
    nine = clock.advance(hours=3)
    with sf() as db:
        for i in range(12):
            user = create_user(db, now=clock.now() - timedelta(hours=3), display_name=f"U{i}",
                               email=f"u{i}@example.com")
            for j in range(5):
                create_contact(db, user, ContactInput(display_name=f"P{j}", layer=15,
                                                      last_caught_up="long_ago"),
                               clock.now() - timedelta(hours=3))
        db.commit()

    barrier = threading.Barrier(4)

    def worker() -> None:
        barrier.wait()
        plan(sf, nine, TickResult())

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    plan(sf, nine, TickResult())  # and once more, for good measure

    with sf() as db:
        per_user = db.execute(select(Reminder.user_id, func.count()).group_by(Reminder.user_id)).all()
        unique = db.scalar(select(func.count(func.distinct(Reminder.tracked_contact_id))))
        total = db.scalar(select(func.count()).select_from(Reminder))
    assert len(per_user) == 12
    assert all(count == 3 for _, count in per_user)  # the per-digest cap held under contention
    assert unique == total == 36


def test_dead_push_subscription_falls_back_to_email(client, sf, clock, monkeypatch):
    from pywebpush import WebPushException

    from stayclose.channels import webpush as webpush_module
    from stayclose.config import get_settings

    sign_in(client, sf, "sam@example.com", "Sam")
    client.post("/api/channels/webpush", json={"subscription": {
        "endpoint": "https://fcm.googleapis.com/fcm/send/abc", "keys": {"p256dh": "k", "auth": "a"}}})
    add_person(client, "Alex", layer=5, last_caught_up="long_ago")

    class Gone:
        status_code = 410

    def fake_webpush(**_: object) -> None:
        raise WebPushException("gone", response=Gone())

    monkeypatch.setattr(get_settings(), "vapid_private_key", "test-key")
    monkeypatch.setattr(get_settings(), "vapid_public_key", "test-pub")
    monkeypatch.setattr(webpush_module, "webpush", fake_webpush)
    simulate(sf, clock, days=0.5)

    [sent] = reminders(sf)
    assert sent.channel == "email"
    with sf() as db:
        push = db.scalar(select(ReminderChannel).where(ReminderChannel.kind == "webpush"))
        assert push.enabled is False and "410" in push.last_error


def test_quiet_mode_rests_reminders_for_you_and_about_you(app, sf, clock):
    alex, jamie, alex_view, jamie_view = connect_pair(app, sf, clock)
    alex.put("/api/me/mode", json={"mode": "quiet"})

    mine = alex.get(f"/api/people/{alex_view['id']}").json()
    theirs = jamie.get(f"/api/people/{jamie_view['id']}").json()
    assert mine["resting"]["label"] == "Quiet mode is on, so reminders are resting"
    assert theirs["resting"] == {"label": "Reminders resting", "until": None, "by_me": False}

    simulate(sf, clock, days=21)
    assert reminders(sf) == []

    alex.put("/api/me/mode", json={"mode": "active"})
    simulate(sf, clock, days=2)
    assert {r.user_id for r in reminders(sf)} != set()  # both sides are due again


def test_pause_stops_both_sides_invisibly_then_resumes(app, sf, clock):
    alex, jamie, alex_view, jamie_view = connect_pair(app, sf, clock)
    conn = alex_view["connection_id"]
    assert alex.post(f"/api/connections/{conn}/pause", json={"until": "2026-03-31"}).status_code == 200

    mine = alex.get(f"/api/people/{alex_view['id']}").json()
    theirs = jamie.get(f"/api/people/{jamie_view['id']}").json()
    assert mine["resting"]["label"] == "You paused reminders until 1 Apr" and mine["resting"]["by_me"]
    # Jamie sees neither who paused nor for how long: an end date would give both away.
    assert theirs["resting"] == {"label": "Reminders resting", "until": None, "by_me": False}

    simulate(sf, clock, days=28)  # through 30 March
    assert reminders(sf) == []
    simulate(sf, clock, days=4)
    sent_to = {r.user_id for r in reminders(sf)}
    assert len(sent_to) == 2  # both people are reminded again once the pause ends


def test_block_silently_ends_reminders(app, sf, clock):
    alex, jamie, alex_view, jamie_view = connect_pair(app, sf, clock)
    assert jamie.post(f"/api/connections/{jamie_view['connection_id']}/block").status_code == 200
    theirs = alex.get(f"/api/people/{alex_view['id']}").json()
    assert theirs["resting"]["label"] == "Reminders resting"  # looks like an endless pause
    simulate(sf, clock, days=30)
    with sf() as db:
        alex_id = db.scalar(select(AppUser.id).where(AppUser.email == "alex@example.com"))
        jamie_contact = db.scalar(select(TrackedContact).where(TrackedContact.owner_id != alex_id))
    assert all(r.user_id != alex_id for r in reminders(sf))  # Alex is never nudged about Jamie
    assert jamie_contact.connection_id is None  # Jamie keeps a private record


def test_reminders_that_never_arrive_are_not_counted_as_ignored(sf, clock):
    with sf() as db:  # a guest with no email, push or Telegram yet
        user = create_user(db, now=clock.now(), display_name="Robin", is_guest=True)
        create_contact(db, user, ContactInput(display_name="Alex", layer=5, last_caught_up="long_ago"),
                       clock.now())
        db.commit()
    simulate(sf, clock, days=36)
    outcomes = [r.outcome for r in reminders(sf, outcome=None)]
    assert len(outcomes) == 6 and set(outcomes) == {"no_channel"}
    with sf() as db:
        contact = db.scalar(select(TrackedContact))
    # Nothing reached Robin, so nothing was ignored: no "want a slower rhythm?" prompt.
    assert contact.ignored_reminders == 0 and contact.suggest_slower is False
