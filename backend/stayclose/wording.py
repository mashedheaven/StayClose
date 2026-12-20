"""All user-facing reminder copy in one place.

Plain sentences: the app draws its own icons, and messages (email, Telegram) add their own emoji.
Autonomy-supportive, guilt-free wording: no "overdue", no day counts, no streaks, and a single
line of reassurance drawn from Liu, Rim, Min & Min (2022): people underestimate how much others
appreciate being reached out to.
"""

from __future__ import annotations

REASSURANCE = "People appreciate hearing from you more than we tend to think."


def person_line(name: str, weekly: bool = False) -> str:
    return f"{name} might enjoy hearing from you this week."


def digest_title(names: list[str]) -> str:
    return f"{join_names(names)} might enjoy hearing from you"


def join_names(names: list[str]) -> str:
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def caught_up_line(count: int) -> str | None:
    if count <= 0:
        return None
    people = "person" if count == 1 else "people"
    return f"You've caught up with {count} {people} this month"


def confirm_line(name: str) -> str:
    return f"Did you and {name} catch up?"


def nudge_line(name: str) -> str:
    return f"{name} is thinking of you 💛"


def slower_line(name: str) -> str:
    return f"Want to make the rhythm with {name} a little slower?"


def greeting(display_name: str) -> str:
    first = display_name.split()[0] if display_name.strip() else "there"
    return f"Hi {first}"
