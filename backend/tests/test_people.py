from __future__ import annotations

from sqlalchemy import select, text

from stayclose.models import AnalyticsEvent, CatchUp, TrackedContact

from .conftest import add_person, make_client, sign_in


def test_add_person_with_private_details_encrypted_at_rest(client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    person = add_person(client, "Alex", layer=5, reach_kind="whatsapp", reach_handle="+65 9123 4567",
                        notes="Ask about the marathon", last_caught_up="recently")
    assert person["cadence_days"] == 7 and person["layer_label"] == "Inner circle"
    assert person["reach"]["handle"] == "+6591234567"
    assert person["reach"]["actions"][0] == {"medium": "voice_note", "label": "Voice note",
                                             "url": "https://wa.me/6591234567"}
    detail = client.get(f"/api/people/{person['id']}").json()
    assert detail["notes"] == "Ask about the marathon"

    with sf() as db:
        raw = db.execute(text("SELECT reach_handle_enc, private_notes_enc FROM tracked_contact")).one()
        assert b"91234567" not in raw[0] and b"marathon" not in raw[1]


def test_validation_messages_are_friendly(client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    bad_phone = client.post("/api/people", json={"display_name": "Alex", "layer": 5,
                                                 "reach_kind": "whatsapp", "reach_handle": "9123 4567"})
    assert bad_phone.status_code == 422
    assert "international" in bad_phone.json()["error"]["message"]
    bad_layer = client.post("/api/people", json={"display_name": "Alex", "layer": 12})
    assert bad_layer.json()["error"]["code"] == "bad_layer"


def test_circle_is_capped_at_fifteen(client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    for i in range(15):
        add_person(client, f"Friend {i}", layer=15)
    response = client.post("/api/people", json={"display_name": "One more", "layer": 15})
    assert response.status_code == 409 and response.json()["error"]["code"] == "circle_full"


def test_people_are_private_to_their_owner(app, client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    person = add_person(client, "Alex")
    other = make_client(app)
    sign_in(other, sf, "eve@example.com", "Eve")
    assert other.get(f"/api/people/{person['id']}").status_code == 404
    assert other.delete(f"/api/people/{person['id']}").status_code == 404
    assert other.get("/api/people").json()["people"] == []


def test_today_shows_at_most_three_most_overdue(client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    add_person(client, "Weekly overdue", layer=5, last_caught_up="this_month")
    add_person(client, "Yearly", layer=150, last_caught_up="few_months")  # not due yet
    for name in ("Never A", "Never B", "Never C"):
        add_person(client, name, layer=15, last_caught_up="long_ago")
    today = client.get("/api/today").json()
    assert len(today["due"]) == 3
    assert today["due"][0]["display_name"] == "Weekly overdue"  # most overdue for its rhythm
    assert today["more_due"] == 1
    assert [p["display_name"] for p in today["upcoming"]] == ["Yearly"]


def test_reach_out_then_confirm_catch_up(client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    person = add_person(client, "Alex", layer=5, last_caught_up="long_ago")
    tap = client.post(f"/api/people/{person['id']}/reach-out", json={"medium": "voice_note"}).json()

    today = client.get("/api/today").json()
    assert today["due"] == []  # waiting for confirmation instead
    assert today["confirmations"][0]["name"] == "Alex"

    after = client.post(f"/api/catch-ups/{tap['catch_up_id']}/confirm").json()
    assert after["confirmations"] == []
    assert after["caught_up_this_month"] == 1
    detail = client.get(f"/api/people/{person['id']}").json()
    assert detail["state"] == "later" and detail["last_catch_up_on"] == "2026-03-02"
    assert detail["history"][0]["medium"] == "voice_note"

    with sf() as db:
        names = [e.name for e in db.scalars(select(AnalyticsEvent).order_by(AnalyticsEvent.id))]
    assert "reach_out_tap" in names and "catch_up_confirmed" in names


def test_not_yet_discards_a_tap_without_counting_it(client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    person = add_person(client, "Alex", layer=5, last_caught_up="long_ago")
    tap = client.post(f"/api/people/{person['id']}/reach-out", json={"medium": "call"}).json()
    client.post(f"/api/catch-ups/{tap['catch_up_id']}/dismiss")
    with sf() as db:
        assert db.scalars(select(CatchUp)).all() == []
    assert client.get("/api/today").json()["due"][0]["display_name"] == "Alex"


def test_there_is_one_question_per_person(client, sf, clock):
    sign_in(client, sf, "sam@example.com", "Sam")
    person = f"/api/people/{add_person(client, 'Alex', last_caught_up='long_ago')['id']}"
    client.post(f"{person}/reach-out", json={"medium": "text"})
    clock.advance(days=1)
    client.post(f"{person}/reach-out", json={"medium": "call"})
    [question] = client.get("/api/today").json()["confirmations"]
    assert (question["medium"], question["occurred_on"]) == ("call", "2026-03-03")

    assert client.post(f"/api/catch-ups/{question['id']}/confirm").json()["confirmations"] == []
    assert client.post(f"/api/catch-ups/{question['id']}/confirm").status_code == 404  # from another tab
    assert [h["medium"] for h in client.get(person).json()["history"]] == ["call"]


def test_logging_a_catch_up_answers_the_question_about_it(client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    person = f"/api/people/{add_person(client, 'Alex', last_caught_up='long_ago')['id']}"
    client.post(f"{person}/reach-out", json={"medium": "call"})
    client.post(f"{person}/catch-ups", json={"occurred_on": "2026-02-01", "medium": "in_person"})
    assert len(client.get("/api/today").json()["confirmations"]) == 1  # that was about another day
    client.post(f"{person}/catch-ups", json={})
    assert client.get("/api/today").json()["confirmations"] == []
    assert [h["medium"] for h in client.get(person).json()["history"]] == ["call", "in_person"]


def test_names_and_updates_stay_on_one_line(client, sf):
    me = sign_in(client, sf, "sam@example.com", "Sam\r\n  Lee\x00")
    assert me["display_name"] == "Sam Lee"
    assert add_person(client, "Alex\n Tan\x07")["display_name"] == "Alex Tan"
    status = client.put("/api/me/status", json={"availability": "open", "life_update": "New job\nsame me"})
    assert status.json()["life_update"] == "New job same me"
    blank = client.post("/api/people", json={"display_name": "\n\x00 ", "layer": 5})
    assert blank.json()["error"]["code"] == "name_required"


def test_not_this_week_needs_no_reason(client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    person = add_person(client, "Alex", layer=5, last_caught_up="long_ago")
    detail = client.post(f"/api/people/{person['id']}/not-this-week").json()
    assert detail["state"] == "later" and detail["next_around"] == "2026-03-09"


def test_an_older_catch_up_does_not_undo_not_this_week(client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    person = f"/api/people/{add_person(client, 'Alex', layer=15, last_caught_up='long_ago')['id']}"
    client.post(f"{person}/not-this-week")
    older = client.post(f"{person}/catch-ups", json={"occurred_on": "2026-01-05"}).json()
    assert older["state"] == "later" and older["next_around"] == "2026-03-09"
    assert client.post(f"{person}/catch-ups", json={}).json()["next_around"] == "2026-04-01"


def test_logging_a_past_catch_up_and_rejecting_future_ones(client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    person = add_person(client, "Alex", layer=15)
    ok = client.post(f"/api/people/{person['id']}/catch-ups",
                     json={"occurred_on": "2026-02-20", "medium": "in_person"})
    assert ok.json()["next_around"] == "2026-03-22"
    future = client.post(f"/api/people/{person['id']}/catch-ups", json={"occurred_on": "2026-03-05"})
    assert future.status_code == 422


def test_changing_closeness_resets_the_rhythm(client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    person = add_person(client, "Alex", layer=5)
    updated = client.patch(f"/api/people/{person['id']}", json={"layer": 50}).json()
    assert updated["cadence_days"] == 90
    custom = client.patch(f"/api/people/{person['id']}", json={"cadence_days": 45}).json()
    assert custom["cadence_days"] == 45


def test_delete_removes_everything(client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    person = add_person(client, "Alex", layer=5, last_caught_up="long_ago")
    client.post(f"/api/people/{person['id']}/catch-ups", json={})
    assert client.delete(f"/api/people/{person['id']}").status_code == 204
    with sf() as db:
        assert db.scalars(select(TrackedContact)).all() == []
        assert db.scalars(select(CatchUp)).all() == []


def test_slower_steps_follow_the_rhythms_the_app_offers(client, sf):
    sign_in(client, sf, "sam@example.com", "Sam")
    weekly = add_person(client, "Alex", layer=5)
    step = client.post(f"/api/people/{weekly['id']}/slower", json={"accept": True}).json()
    assert (step["cadence_days"], step["cadence_description"]) == (14, "every two weeks")
    yearly = add_person(client, "Jo", layer=150)
    step = client.post(f"/api/people/{yearly['id']}/slower", json={"accept": True}).json()
    assert (step["cadence_days"], step["cadence_description"]) == (730, "every couple of years")
