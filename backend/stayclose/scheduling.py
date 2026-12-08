"""Pure scheduling math: digest slots, quiet hours, time zones and reminder cycles.

Nothing here touches the database or the real clock, so it can be tested exhaustively.

Vocabulary
----------
anchor      The local date a relationship becomes due: last catch-up + rhythm, or later if the
            user said "not this week".
cycle       Reminders happen at most once per cycle. Cycle k starts on anchor + k * rhythm, so a
            neglected relationship gets one gentle reminder per rhythm period, never a barrage.
slot        The instant a user's digest goes out: their digest time on a given day (or on their
            chosen weekday for weekly digests), moved out of quiet hours.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class DigestPrefs:
    tz: ZoneInfo
    digest_time: time = time(9, 0)
    frequency: str = "daily"  # daily | weekly
    weekday: int = 6  # 0 = Monday ... 6 = Sunday (weekly digests only)
    quiet_start: time | None = time(22, 0)
    quiet_end: time | None = time(8, 0)

    @classmethod
    def for_user(cls, user) -> DigestPrefs:  # AppUser; untyped to keep this module pure
        return cls(
            tz=ZoneInfo(user.timezone),
            digest_time=user.digest_time,
            frequency=user.digest_frequency,
            weekday=user.digest_weekday,
            quiet_start=user.quiet_start,
            quiet_end=user.quiet_end,
        )


def local_date(instant: datetime, tz: ZoneInfo) -> date:
    return instant.astimezone(tz).date()


def in_quiet_hours(t: time, start: time | None, end: time | None) -> bool:
    if start is None or end is None or start == end:
        return False
    if start < end:
        return start <= t < end
    return t >= start or t < end  # wraps past midnight, e.g. 22:00-08:00


def leave_quiet_hours(local: datetime, prefs: DigestPrefs) -> datetime:
    """If `local` (an aware datetime in the user's zone) falls inside quiet hours, move it to
    the moment quiet hours end."""
    start, end = prefs.quiet_start, prefs.quiet_end
    if not in_quiet_hours(local.time(), start, end):
        return local
    assert end is not None
    candidate = datetime.combine(local.date(), end, tzinfo=prefs.tz)
    if candidate <= local:
        candidate = datetime.combine(local.date() + timedelta(days=1), end, tzinfo=prefs.tz)
    return candidate


def slot_on_or_after(day: date, prefs: DigestPrefs) -> datetime:
    """The digest slot for `day` (pushed to the next digest weekday for weekly digests), UTC."""
    if prefs.frequency == "weekly":
        day = day + timedelta(days=(prefs.weekday - day.weekday()) % 7)
    local = datetime.combine(day, prefs.digest_time, tzinfo=prefs.tz)
    return leave_quiet_hours(local, prefs).astimezone(UTC)


def _search_slot(instant: datetime, prefs: DigestPrefs, strictly_after: bool) -> datetime:
    # Start a day early: quiet hours can push a day's slot into the next morning, and that
    # spilled-over slot may be the one we're looking for.
    # Slots increase monotonically with the day they belong to, so stepping one day at a time and
    # returning the first match finds the earliest one (at most ~15 steps for weekly digests).
    day = local_date(instant, prefs.tz) - timedelta(days=1)
    for _ in range(21):
        slot = slot_on_or_after(day, prefs)
        if slot > instant or (not strictly_after and slot == instant):
            return slot
        day += timedelta(days=1)
    raise RuntimeError("no digest slot found")  # unreachable for valid prefs


def first_slot_at_or_after(instant: datetime, prefs: DigestPrefs) -> datetime:
    return _search_slot(instant, prefs, strictly_after=False)


def next_slot_after(instant: datetime, prefs: DigestPrefs) -> datetime:
    return _search_slot(instant, prefs, strictly_after=True)


def send_time(now: datetime, prefs: DigestPrefs) -> datetime:
    """When something planned `now` may go out: now, unless that is inside quiet hours."""
    return leave_quiet_hours(now.astimezone(prefs.tz), prefs).astimezone(UTC)


def anchor_date(
    *,
    last_catch_up_on: date | None,
    cadence_days: int,
    snoozed_until: date | None,
    created_on: date,
) -> date:
    anchor = last_catch_up_on + timedelta(days=cadence_days) if last_catch_up_on else created_on
    if snoozed_until is not None and snoozed_until > anchor:
        anchor = snoozed_until
    return anchor


def next_cycle_date(anchor: date, cadence_days: int, last_reminded_cycle: date | None) -> date:
    """The first cycle start on or after `anchor` that has not had a reminder yet."""
    if last_reminded_cycle is None or last_reminded_cycle < anchor:
        return anchor
    cycles_done = (last_reminded_cycle - anchor).days // cadence_days + 1
    return anchor + timedelta(days=cycles_done * cadence_days)


def overdue_ratio(anchor: date, cadence_days: int, today: date) -> float:
    return (today - anchor).days / cadence_days


def priority_key(anchor: date, cadence_days: int, layer: int, today: date) -> tuple[float, int]:
    """Sort key: most overdue relative to its own rhythm first, then closer layers first."""
    return (-overdue_ratio(anchor, cadence_days, today), layer)


def due_state(anchor: date, today: date, cadence_days: int) -> str:
    """'due' (on or after the anchor), 'soon' (within a few days), or 'later'."""
    if anchor <= today:
        return "due"
    soon_window = min(3, max(1, cadence_days // 7))
    if anchor <= today + timedelta(days=soon_window):
        return "soon"
    return "later"
