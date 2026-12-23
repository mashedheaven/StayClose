"""Mutual connections: visibility, safety and the shared catch-up log."""

from __future__ import annotations

import uuid

from sqlalchemy import select

from stayclose.models import CatchUp, Connection, StatusEvent
from stayclose.scheduler import tick

from .conftest import connect_pair


def friend_status(client, person_id):
    return client.get(f"/api/people/{person_id}").json()["friend_status"]


def test_status_changes_reach_friends_only_after_a_random_delay(app, sf, clock):
    alex, jamie, alex_view, jamie_view = connect_pair(app, sf, clock)
    mine = alex.put("/api/me/status", json={"availability": "slow", "life_update": "New baby! 🍼"}).json()
    assert mine["availability"] == "slow"
    assert mine["friends_see"] == {"availability": "open", "life_update": None}
    delay = mine["visible_to_friends_by"]
    assert delay is not None

    # Jamie can't tie the change to the moment it happened...
    assert friend_status(jamie, jamie_view["id"]) == {"availability": "open", "life_update": None}
    # ...but sees it within 24 hours.
    clock.advance(hours=24)
    assert friend_status(jamie, jamie_view["id"]) == {"availability": "slow", "life_update": "New baby! 🍼"}
    result = tick(sf, clock.now())
    assert result.housekeeping["statuses_applied"] == 1


def test_status_can_be_hidden_from_a_connection(app, sf, clock):
    alex, jamie, alex_view, jamie_view = connect_pair(app, sf, clock)
    alex.patch(f"/api/connections/{alex_view['connection_id']}", json={"share_status": False})
    assert friend_status(jamie, jamie_view["id"]) is None


def test_no_last_seen_or_read_receipts_anywhere(app, sf, clock):
    alex, jamie, alex_view, jamie_view = connect_pair(app, sf, clock)
    view = jamie.get(f"/api/people/{jamie_view['id']}").json()
    flat = repr(view).lower()
    for leak in ("last_seen", "last_active", "online", "read_at", "seen_at", "presence"):
        assert leak not in flat


def test_thinking_of_you_is_opt_in_rate_limited_and_silent(app, sf, clock):
    alex, jamie, alex_view, jamie_view = connect_pair(app, sf, clock)
    conn = jamie_view["connection_id"]
    assert jamie_view["connection"]["can_send_nudge"] is False
    off = jamie.post(f"/api/connections/{conn}/thinking-of-you")
    assert off.status_code == 403 and off.json()["error"]["code"] == "nudges_off"

    alex.patch(f"/api/connections/{conn}", json={"allow_nudges": True})  # only the recipient can
    assert jamie.post(f"/api/connections/{conn}/thinking-of-you").status_code == 201
    again = jamie.post(f"/api/connections/{conn}/thinking-of-you")
    assert again.status_code == 429  # once per rhythm period

    nudges = alex.get("/api/today").json()["nudges"]
    assert [n["from"] for n in nudges] == ["Jamie"]
    alex.post(f"/api/nudges/{nudges[0]['id']}/seen")
    assert alex.get("/api/today").json()["nudges"] == []

    clock.advance(days=7)
    assert jamie.post(f"/api/connections/{conn}/thinking-of-you").status_code == 201


def test_both_logging_the_same_catch_up_counts_once(app, sf, clock):
    alex, jamie, alex_view, jamie_view = connect_pair(app, sf, clock)
    clock.advance(days=3)
    alex.post(f"/api/people/{alex_view['id']}/catch-ups", json={"medium": "call"})
    clock.advance(hours=20)
    jamie.post(f"/api/people/{jamie_view['id']}/catch-ups", json={"medium": "call"})

    with sf() as db:
        rows = db.scalars(select(CatchUp).where(CatchUp.status == "confirmed")).all()
    assert len(rows) == 1 and rows[0].confirmed_by is not None
    history = jamie.get(f"/api/people/{jamie_view['id']}").json()["history"]
    assert history == [{"id": str(rows[0].id), "occurred_on": "2026-03-05", "medium": "call",
                        "shared": True, "logged_by_me": False, "both_logged": True}]


def test_answering_late_still_makes_it_one_catch_up(app, sf, clock):
    """Jamie taps on the day they talk. Three days later, both of them say that they did."""
    alex, jamie, alex_view, jamie_view = connect_pair(app, sf, clock)
    clock.advance(days=2)
    tap = jamie.post(f"/api/people/{jamie_view['id']}/reach-out", json={"medium": "call"}).json()
    clock.advance(days=3)
    jamie.post(f"/api/catch-ups/{tap['catch_up_id']}/confirm")
    detail = alex.post(f"/api/people/{alex_view['id']}/catch-ups",
                       json={"occurred_on": "2026-03-04", "medium": "call"}).json()
    [once] = detail["history"]
    assert once["both_logged"] is True


def test_either_persons_log_advances_both_schedules(app, sf, clock):
    alex, jamie, alex_view, jamie_view = connect_pair(app, sf, clock)
    clock.advance(days=6)
    alex.post(f"/api/people/{alex_view['id']}/catch-ups", json={"medium": "in_person"})
    assert jamie.get(f"/api/people/{jamie_view['id']}").json()["last_catch_up_on"] == "2026-03-08"


def test_leaving_looks_like_an_endless_pause_with_an_optional_note(app, sf, clock):
    alex, jamie, alex_view, jamie_view = connect_pair(app, sf, clock)
    alex.post(f"/api/connections/{alex_view['connection_id']}/leave", json={"keep_private": True})
    theirs = jamie.get(f"/api/people/{jamie_view['id']}").json()
    assert theirs["resting"] == {"label": "Reminders resting", "until": None, "by_me": False}
    assert theirs["connection"]["goodbye_note"] is None
    assert theirs["friend_status"] is None
    mine = alex.get(f"/api/people/{alex_view['id']}").json()
    assert mine["shared"] is False and mine["resting"] is None  # Alex keeps a private reminder


def test_goodbye_note_only_when_written(app, sf, clock):
    alex, jamie, alex_view, jamie_view = connect_pair(app, sf, clock)
    alex.post(f"/api/connections/{alex_view['connection_id']}/leave",
              json={"keep_private": False, "goodbye_note": "Taking a step back for a while. Love you."})
    theirs = jamie.get(f"/api/people/{jamie_view['id']}").json()
    assert theirs["connection"]["goodbye_note"] == "Taking a step back for a while. Love you."
    assert alex.get("/api/people").json()["people"] == []


def test_reset_everything_leaves_all_connections(app, sf, clock):
    alex, jamie, alex_view, jamie_view = connect_pair(app, sf, clock)
    assert alex.post("/api/me/reset-connections").json() == {"left": 1}
    assert alex.get(f"/api/people/{alex_view['id']}").json()["shared"] is False
    assert jamie.get(f"/api/people/{jamie_view['id']}").json()["resting"]["label"] == "Reminders resting"


def test_status_history_is_an_owner_only_audit_log(app, sf, clock):
    alex, jamie, alex_view, _ = connect_pair(app, sf, clock)
    alex.put("/api/me/status", json={"availability": "slow"})
    alex.put("/api/me/mode", json={"mode": "quiet"})
    alex.post(f"/api/connections/{alex_view['connection_id']}/pause", json={})
    fields = [e["field"] for e in alex.get("/api/me/status-history").json()["events"]]
    assert set(fields) == {"availability", "presence", "pause"}
    assert jamie.get("/api/me/status-history").json()["events"] == []
    with sf() as db:
        assert db.scalars(select(StatusEvent)).all()


def test_rhythm_changes_keep_the_slower_one_shared(app, sf, clock):
    alex, jamie, alex_view, jamie_view = connect_pair(app, sf, clock, inviter_layer=15)
    conn = alex_view["connection_id"]
    jamie.patch(f"/api/connections/{conn}", json={"preferred_cadence_days": 90})
    assert alex.get(f"/api/people/{alex_view['id']}").json()["cadence_days"] == 90
    jamie.patch(f"/api/connections/{conn}", json={"preferred_cadence_days": 14})
    assert alex.get(f"/api/people/{alex_view['id']}").json()["cadence_days"] == 30
    assert alex.get(f"/api/people/{alex_view['id']}").json()["connection"]["shared_cadence_days"] == 30


def test_leaving_cannot_be_told_apart_from_an_endless_pause(app, sf, clock):
    alex, jamie, alex_view, jamie_view = connect_pair(app, sf, clock)
    conn = jamie_view["connection_id"]
    alex.patch(f"/api/connections/{conn}", json={"allow_nudges": True})
    alex.post(f"/api/people/{alex_view['id']}/catch-ups", json={"medium": "call"})
    before = jamie.get(f"/api/people/{jamie_view['id']}").json()
    assert before["connection"]["nudges_welcome"] is True and len(before["history"]) == 1

    alex.post(f"/api/connections/{conn}/leave", json={"keep_private": True})
    after = jamie.get(f"/api/people/{jamie_view['id']}").json()
    assert after["resting"] == {"label": "Reminders resting", "until": None, "by_me": False}
    assert after["connection"]["active"] is True  # still Jamie's to manage
    assert after["connection"]["nudges_welcome"] is False  # reads as "signals switched off"
    assert after["history"] == before["history"]  # Alex's log doesn't vanish
    nudge = jamie.post(f"/api/connections/{conn}/thinking-of-you")
    assert nudge.status_code == 403 and nudge.json()["error"]["code"] == "nudges_off"

    # Jamie's own controls keep working, so no error gives the leaving away.
    assert jamie.patch(f"/api/connections/{conn}", json={"preferred_cadence_days": 30}).status_code == 200
    assert jamie.get(f"/api/people/{jamie_view['id']}").json()["connection"]["shared_cadence_days"] == 30
    assert jamie.post(f"/api/connections/{conn}/pause", json={"until": "2026-04-30"}).status_code == 200
    paused = jamie.get(f"/api/people/{jamie_view['id']}").json()["resting"]
    assert paused["label"] == "You paused reminders until 1 May" and paused["by_me"] is True
    assert jamie.post(f"/api/connections/{conn}/resume").status_code == 200
    resumed = jamie.get(f"/api/people/{jamie_view['id']}").json()["resting"]
    assert resumed == {"label": "Reminders resting", "until": None, "by_me": False}


def test_history_stays_when_the_other_person_removes_them(app, sf, clock):
    alex, jamie, alex_view, jamie_view = connect_pair(app, sf, clock)
    clock.advance(days=2)
    alex.post(f"/api/people/{alex_view['id']}/catch-ups", json={"medium": "voice_note"})
    before = jamie.get(f"/api/people/{jamie_view['id']}").json()["history"]
    assert len(before) == 1 and before[0]["logged_by_me"] is False

    assert alex.delete(f"/api/people/{alex_view['id']}").status_code == 204
    after = jamie.get(f"/api/people/{jamie_view['id']}").json()
    assert after["history"] == before
    assert after["resting"]["label"] == "Reminders resting"


def test_only_the_first_to_leave_can_leave_a_note(app, sf, clock):
    alex, jamie, alex_view, _ = connect_pair(app, sf, clock)
    conn = alex_view["connection_id"]
    alex.post(f"/api/connections/{conn}/leave", json={"keep_private": True, "goodbye_note": "Take care."})
    jamie.post(f"/api/connections/{conn}/leave", json={"keep_private": True, "goodbye_note": "You too."})
    with sf() as db:
        assert db.get(Connection, uuid.UUID(conn)).goodbye_note == "Take care."


def test_a_friends_pause_dates_stay_private(app, sf, clock):
    alex, jamie, alex_view, jamie_view = connect_pair(app, sf, clock)
    conn = alex_view["connection_id"]
    jamie.post(f"/api/connections/{conn}/pause", json={})  # until Jamie resumes
    alex.post(f"/api/connections/{conn}/pause", json={"until": "2026-03-20"})

    # Alex's own date isn't swallowed by Jamie's open-ended pause (that would give it away).
    assert alex.get(f"/api/people/{alex_view['id']}").json()["resting"]["label"] == \
        "You paused reminders until 21 Mar"
    assert jamie.get(f"/api/people/{jamie_view['id']}").json()["resting"] == {
        "label": "You paused reminders", "until": None, "by_me": True}

    clock.advance(days=20)  # Alex's pause is over; Jamie's isn't
    assert alex.get(f"/api/people/{alex_view['id']}").json()["resting"] == {
        "label": "Reminders resting", "until": None, "by_me": False}


def test_thinking_of_you_waits_through_a_pause_and_never_arrives_once_ended(app, sf, clock):
    alex, jamie, alex_view, _ = connect_pair(app, sf, clock)
    conn = alex_view["connection_id"]
    alex.patch(f"/api/connections/{conn}", json={"allow_nudges": True})
    assert jamie.post(f"/api/connections/{conn}/thinking-of-you").status_code == 201

    alex.post(f"/api/connections/{conn}/pause", json={})
    assert alex.get("/api/today").json()["nudges"] == []  # resting means resting
    alex.post(f"/api/connections/{conn}/resume")
    assert [n["from"] for n in alex.get("/api/today").json()["nudges"]] == ["Jamie"]

    jamie.post(f"/api/connections/{conn}/leave", json={"keep_private": True})
    assert alex.get("/api/today").json()["nudges"] == []


def test_reset_everything_also_frees_connections_the_other_person_ended(app, sf, clock):
    alex, jamie, alex_view, jamie_view = connect_pair(app, sf, clock)
    alex.post(f"/api/connections/{alex_view['connection_id']}/leave", json={"keep_private": True})
    assert jamie.post("/api/me/reset-connections").json() == {"left": 1}
    mine = jamie.get(f"/api/people/{jamie_view['id']}").json()
    assert mine["shared"] is False and mine["resting"] is None  # a working private reminder again


def test_caught_up_count_includes_catch_ups_the_friend_logged(app, sf, clock):
    alex, jamie, alex_view, _ = connect_pair(app, sf, clock)
    assert jamie.get("/api/today").json()["caught_up_this_month"] == 0
    clock.advance(days=2)
    alex.post(f"/api/people/{alex_view['id']}/catch-ups", json={"medium": "call"})
    today = jamie.get("/api/today").json()
    assert today["caught_up_this_month"] == 1
    assert today["caught_up_line"] == "You've caught up with 1 person this month"


def test_pauses_more_than_two_years_ahead_are_refused(app, sf, clock):
    alex, _, alex_view, _ = connect_pair(app, sf, clock)
    response = alex.post(f"/api/connections/{alex_view['connection_id']}/pause", json={"until": "9999-12-31"})
    assert response.status_code == 422 and response.json()["error"]["code"] == "bad_pause"
