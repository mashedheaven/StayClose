"""Pure logic: slots, quiet hours, time zones, cycles, rhythms, deep links and encryption."""

from __future__ import annotations

import os
import uuid
from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

import pytest

from stayclose.cadence import describe_cadence, effective_cadence, layer_for_cadence, shared_cadence
from stayclose.channels import Digest, DigestPerson
from stayclose.channels.email import build_message, magic_link_email, render_digest
from stayclose.channels.webpush import digest_payload
from stayclose.config import Settings
from stayclose.crypto import DecryptionError, FieldCrypto, contact_aad
from stayclose.deeplinks import InvalidHandle, normalize_handle, reach_actions
from stayclose.scheduling import (
    DigestPrefs,
    anchor_date,
    due_state,
    first_slot_at_or_after,
    in_quiet_hours,
    next_cycle_date,
    next_slot_after,
    priority_key,
    send_time,
    slot_on_or_after,
)
from stayclose.web.invite_pages import avatar_tone, initials
from stayclose.wording import digest_title

SG = ZoneInfo("Asia/Singapore")
NY = ZoneInfo("America/New_York")


def prefs(**kw) -> DigestPrefs:
    return DigestPrefs(tz=kw.pop("tz", SG), **kw)


class TestQuietHours:
    def test_wrapping_window(self):
        assert in_quiet_hours(time(23, 0), time(22, 0), time(8, 0))
        assert in_quiet_hours(time(7, 59), time(22, 0), time(8, 0))
        assert not in_quiet_hours(time(8, 0), time(22, 0), time(8, 0))
        assert not in_quiet_hours(time(12, 0), time(22, 0), time(8, 0))

    def test_same_day_window_and_none(self):
        assert in_quiet_hours(time(13, 30), time(13, 0), time(14, 0))
        assert not in_quiet_hours(time(14, 0), time(13, 0), time(14, 0))
        assert not in_quiet_hours(time(3, 0), None, None)

    def test_send_time_moves_out_of_quiet_hours(self):
        late = datetime(2026, 3, 2, 23, 30, tzinfo=SG)
        assert send_time(late, prefs()).astimezone(SG) == datetime(2026, 3, 3, 8, 0, tzinfo=SG)
        early = datetime(2026, 3, 2, 6, 0, tzinfo=SG)
        assert send_time(early, prefs()).astimezone(SG) == datetime(2026, 3, 2, 8, 0, tzinfo=SG)
        noon = datetime(2026, 3, 2, 12, 0, tzinfo=SG)
        assert send_time(noon, prefs()) == noon


class TestSlots:
    def test_daily_slot_is_digest_time_local(self):
        slot = slot_on_or_after(date(2026, 3, 2), prefs())
        assert slot.tzinfo == UTC
        assert slot.astimezone(SG) == datetime(2026, 3, 2, 9, 0, tzinfo=SG)

    def test_digest_time_inside_quiet_hours_is_pushed_to_their_end(self):
        slot = slot_on_or_after(date(2026, 3, 2), prefs(digest_time=time(23, 0)))
        assert slot.astimezone(SG) == datetime(2026, 3, 3, 8, 0, tzinfo=SG)

    def test_weekly_slot_lands_on_chosen_weekday(self):
        p = prefs(frequency="weekly", weekday=6)  # Sunday
        slot = slot_on_or_after(date(2026, 3, 2), p)  # a Monday
        assert slot.astimezone(SG) == datetime(2026, 3, 8, 9, 0, tzinfo=SG)

    def test_first_and_next_slot(self):
        before = datetime(2026, 3, 2, 8, 0, tzinfo=SG)
        assert first_slot_at_or_after(before, prefs()).astimezone(SG).date() == date(2026, 3, 2)
        exactly = datetime(2026, 3, 2, 9, 0, tzinfo=SG)
        assert first_slot_at_or_after(exactly, prefs()) == exactly
        assert next_slot_after(exactly, prefs()).astimezone(SG) == datetime(2026, 3, 3, 9, 0, tzinfo=SG)

    def test_slot_spilled_over_from_the_previous_day_is_found(self):
        # Regression: a 23:30 digest inside 22:00-08:00 quiet hours lands at 08:00 the next day.
        # Searching from the instant's own date used to skip it, so no reminder was ever sent.
        p = prefs(tz=NY, digest_time=time(23, 30))
        spilled = datetime(2026, 3, 2, 8, 0, tzinfo=NY)
        assert first_slot_at_or_after(spilled, p) == spilled
        assert next_slot_after(spilled, p).astimezone(NY) == datetime(2026, 3, 3, 8, 0, tzinfo=NY)

    def test_dst_transition_keeps_local_digest_time(self):
        # US clocks spring forward on 8 March 2026.
        p = prefs(tz=NY)
        before = slot_on_or_after(date(2026, 3, 7), p)
        after = slot_on_or_after(date(2026, 3, 9), p)
        assert before.astimezone(NY).hour == 9 and after.astimezone(NY).hour == 9
        assert before.hour == 14 and after.hour == 13  # UTC offset changed from -5 to -4


@pytest.mark.parametrize(("frequency", "weekday", "at", "quiet", "arrives"), [
    # The same table as "when reminders arrive" in frontend/src/lib/lib.test.ts.
    ("daily", 0, 9, (22, 8), "at 09:00"),
    ("daily", 0, 23, (22, 8), "at 08:00"),
    ("daily", 0, 8, (22, 8), "at 08:00"),
    ("daily", 0, 23, None, "at 23:00"),
    ("daily", 0, 8, (8, 8), "at 08:00"),
    ("weekly", 4, 9, (22, 8), "Fridays at 09:00"),
    ("weekly", 4, 23, (22, 8), "Saturdays at 08:00"),
    ("weekly", 6, 22, (22, 8), "Mondays at 08:00"),
    ("weekly", 4, 6, (22, 8), "Fridays at 08:00"),
    ("weekly", 4, 13, (12, 14), "Fridays at 14:00"),
])
def test_reminders_arrive_when_settings_says_they_do(frequency, weekday, at, quiet, arrives):
    start, end = (time(quiet[0]), time(quiet[1])) if quiet else (None, None)
    p = prefs(digest_time=time(at), frequency=frequency, weekday=weekday,
              quiet_start=start, quiet_end=end)
    slot = next_slot_after(datetime(2026, 3, 4, 4, tzinfo=UTC), p).astimezone(SG)
    day = f"{slot:%A}s " if frequency == "weekly" else ""
    assert f"{day}at {slot:%H:%M}" == arrives


def test_slot_search_matches_brute_force():
    import random
    from datetime import timedelta

    rng = random.Random(2026)
    zones = [SG, NY, ZoneInfo("Europe/London"), ZoneInfo("Australia/Adelaide"), ZoneInfo("UTC")]
    for _ in range(400):
        p = DigestPrefs(
            tz=rng.choice(zones),
            digest_time=time(rng.randrange(24), rng.choice([0, 15, 30, 45])),
            frequency=rng.choice(["daily", "weekly"]),
            weekday=rng.randrange(7),
            quiet_start=rng.choice([None, time(rng.randrange(24), 0)]),
            quiet_end=time(rng.randrange(24), rng.choice([0, 30])),
        )
        instant = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(minutes=rng.randrange(60 * 24 * 365))
        start = instant.astimezone(p.tz).date()
        candidates = sorted({slot_on_or_after(start + timedelta(days=d), p) for d in range(-2, 20)})
        expected_first = next(s for s in candidates if s >= instant)
        expected_next = next(s for s in candidates if s > instant)
        assert first_slot_at_or_after(instant, p) == expected_first, p
        assert next_slot_after(instant, p) == expected_next, p


class TestCycles:
    def test_anchor(self):
        assert anchor_date(last_catch_up_on=date(2026, 3, 1), cadence_days=7, snoozed_until=None,
                           created_on=date(2026, 2, 1)) == date(2026, 3, 8)
        assert anchor_date(last_catch_up_on=None, cadence_days=7, snoozed_until=None,
                           created_on=date(2026, 2, 1)) == date(2026, 2, 1)
        assert anchor_date(last_catch_up_on=date(2026, 3, 1), cadence_days=7,
                           snoozed_until=date(2026, 3, 20), created_on=date(2026, 2, 1)) == date(2026, 3, 20)

    def test_one_reminder_per_cycle(self):
        anchor = date(2026, 3, 1)
        assert next_cycle_date(anchor, 7, None) == anchor
        assert next_cycle_date(anchor, 7, date(2026, 3, 1)) == date(2026, 3, 8)
        assert next_cycle_date(anchor, 7, date(2026, 3, 9)) == date(2026, 3, 15)
        assert next_cycle_date(anchor, 7, date(2026, 2, 1)) == anchor  # reminded before a catch-up

    def test_due_state_and_priority(self):
        today = date(2026, 3, 10)
        assert due_state(date(2026, 3, 10), today, 7) == "due"
        assert due_state(date(2026, 3, 11), today, 7) == "soon"
        assert due_state(date(2026, 3, 30), today, 30) == "later"
        weekly_overdue = priority_key(date(2026, 3, 3), 7, 5, today)  # one full cycle late
        yearly_overdue = priority_key(date(2026, 3, 3), 365, 150, today)
        assert sorted([yearly_overdue, weekly_overdue])[0] == weekly_overdue


class TestRhythms:
    def test_slower_rhythm_wins_unless_nudges_allowed(self):
        assert shared_cadence([7, 30]) == 30
        assert effective_cadence(7, 30, other_allows_nudges=False) == 30
        assert effective_cadence(7, 30, other_allows_nudges=True) == 7
        assert effective_cadence(30, 30, other_allows_nudges=False) == 30

    def test_layer_for_cadence(self):
        assert layer_for_cadence(7) == 5
        assert layer_for_cadence(20) == 15
        assert layer_for_cadence(90) == 50
        assert layer_for_cadence(400) == 150


class TestDeepLinks:
    def test_phone_normalisation(self):
        assert normalize_handle("whatsapp", "+65 9123-4567") == "+6591234567"
        assert normalize_handle("sms", "0065 9123 4567") == "+6591234567"
        with pytest.raises(InvalidHandle):
            normalize_handle("whatsapp", "9123 4567")  # no country code

    def test_telegram_needs_a_username(self):
        assert normalize_handle("telegram", "@jamie_tan") == "jamie_tan"
        assert normalize_handle("telegram", "https://t.me/jamie_tan") == "jamie_tan"
        with pytest.raises(InvalidHandle):
            normalize_handle("telegram", "+6591234567")

    def test_actions_are_voice_first(self):
        actions = reach_actions("whatsapp", "+6591234567")
        assert [a.medium for a in actions] == ["voice_note", "call", "video", "text"]
        assert actions[0].url == "https://wa.me/6591234567"
        assert reach_actions("signal", "+6591234567")[0].url == "https://signal.me/#p/+6591234567"
        assert reach_actions("facetime", "a@b.co")[0].url.startswith("facetime-audio:")
        assert reach_actions(None, None) == []


class TestCrypto:
    def setup_method(self):
        self.crypto = FieldCrypto(os.urandom(32))
        self.cipher = self.crypto.for_key(self.crypto.new_wrapped_data_key())

    def test_round_trip_and_empty(self):
        aad = contact_aad(uuid.uuid4(), "notes")
        blob = self.cipher.encrypt("Ask about the new job", aad)
        assert blob is not None and b"new job" not in blob
        assert self.cipher.decrypt(blob, aad) == "Ask about the new job"
        assert self.cipher.encrypt("", aad) is None and self.cipher.decrypt(None, aad) is None

    def test_ciphertext_is_bound_to_its_row_and_field(self):
        row = uuid.uuid4()
        blob = self.cipher.encrypt("secret", contact_aad(row, "notes"))
        with pytest.raises(DecryptionError):
            self.cipher.decrypt(blob, contact_aad(uuid.uuid4(), "notes"))
        with pytest.raises(DecryptionError):
            self.cipher.decrypt(blob, contact_aad(row, "reach_handle"))

    def test_other_users_key_and_tampering_fail(self):
        aad = contact_aad(uuid.uuid4(), "notes")
        blob = self.cipher.encrypt("secret", aad)
        other = self.crypto.for_key(self.crypto.new_wrapped_data_key())
        with pytest.raises(DecryptionError):
            other.decrypt(blob, aad)
        tampered = blob[:-1] + bytes([blob[-1] ^ 1])
        with pytest.raises(DecryptionError):
            self.cipher.decrypt(tampered, aad)

    def test_wrong_master_key_cannot_unwrap(self):
        wrapped = self.crypto.new_wrapped_data_key()
        with pytest.raises(DecryptionError):
            FieldCrypto(os.urandom(32)).unwrap(wrapped)


def test_rhythm_wording():
    # The same words as RHYTHMS in frontend/src/lib/format.ts.
    assert [describe_cadence(days) for days in (7, 14, 30, 60, 90, 180, 365, 730)] == [
        "about every week", "every two weeks", "about every month", "every two months",
        "every few months", "a couple of times a year", "about once a year", "every couple of years"]


def test_reminders_name_the_people_in_them():
    assert digest_title(["Maya"]) == "Maya might enjoy hearing from you"
    assert digest_title(["Maya", "Arjun"]) == "Maya and Arjun might enjoy hearing from you"
    assert digest_title(["Maya", "Arjun", "Nadia"]) == "Maya, Arjun and Nadia might enjoy hearing from you"
    digest = Digest(greeting="Hi Sam", title=digest_title(["Maya", "Arjun"]), open_url="https://x.example/today",
                    people=[DigestPerson("1", "Maya"), DigestPerson("2", "Arjun")],
                    more_count=2, reassurance="They'd love it.")
    notification = digest_payload(digest)["notification"]
    assert notification["title"] == "Maya and Arjun might enjoy hearing from you"
    assert notification["body"] == "They'd love it. (+2 more in the app)"  # names aren't repeated


def test_avatars_match_the_app():
    # The same names and values as "keeps one colour per person" in frontend/src/lib/lib.test.ts.
    names = ["Sam", "Maya Lin", "Arjun Rao", "Nadia Haddad", "Zoë Ångström", "陈伟"]
    assert [avatar_tone(name) for name in names] == [1, 3, 2, 1, 2, 5]
    assert [initials(name) for name in names] == ["S", "ML", "AR", "NH", "ZÅ", "陈"]


def test_email_digest_offers_a_slower_rhythm_and_a_way_to_stop():
    digest = Digest(greeting="Hi Sam 🌱", title="Alex might enjoy hearing from you",
                    people=[DigestPerson("1", "Alex")], open_url="https://stayclose.example/today",
                    slower=[DigestPerson("2", "Jo")])
    subject, text, html_body = render_digest(digest)
    assert "rhythm with Jo a little slower" in text
    assert "https://stayclose.example/settings" in text
    assert 'href="https://stayclose.example/settings"' in html_body
    message = build_message(to="sam@example.com", subject=subject, text=text, html_body=html_body)
    assert message["Date"] and message["Message-ID"] and message["Auto-Submitted"] == "auto-generated"


def test_an_email_subject_is_always_one_line():
    # Python refuses to send one with a line break in it, and a name could have one.
    message = build_message(to="sam@example.com", subject="Maya\r\nLin might enjoy a call", text="Hi")
    assert message["Subject"] == "Maya Lin might enjoy a call"


def test_links_survive_a_trailing_slash_in_the_base_url():
    assert Settings(app_base_url="https://stayclose.example/").app_base_url == "https://stayclose.example"


def test_confirming_an_email_reads_differently_from_signing_in():
    subject, text, _ = magic_link_email("https://x.example/auth/verify?token=t", 15, "verify_email")
    assert subject == "Confirm your email for StayClose"
    assert "didn't ask to add this address" in text
    assert magic_link_email("https://x.example/auth/verify?token=t", 15)[0] == "Your StayClose sign-in link"


def test_production_refuses_to_start_half_configured():
    settings = Settings(env="production", master_key="not base64!", tasks_token="t",
                        app_base_url="https://stayclose.example", email_backend="smtp",
                        telegram_bot_token="123:abc", telegram_webhook_secret="",
                        vapid_public_key="public-only", vapid_private_key="")
    with pytest.raises(RuntimeError) as error:
        settings.validate_for_production()
    message = str(error.value)
    assert "MASTER_KEY must be 32" in message and "WEBHOOK_SECRET" in message and "VAPID" in message
