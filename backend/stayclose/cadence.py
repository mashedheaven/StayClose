"""Closeness layers and rhythms.

People are asked "how close?" rather than "how often?". Defaults follow Dunbar (2025): about
weekly for the closest 5, monthly for the next 15, and yearly for the 150.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta


@dataclass(frozen=True)
class Layer:
    size: int
    label: str
    description: str
    default_cadence_days: int


LAYERS: dict[int, Layer] = {
    5: Layer(5, "Inner circle", "The handful of people you'd call first", 7),
    15: Layer(15, "Close friends", "Friends you want to hear from every month or so", 30),
    50: Layer(50, "Wider circle", "Good friends you catch up with a few times a year", 90),
    150: Layer(150, "Keep in touch", "People you'd love to hear from once a year", 365),
}

# "When did you last catch up?" answers, as days ago. None means "long ago / not sure":
# the person is due straight away.
LAST_CAUGHT_UP_DAYS: dict[str, int | None] = {
    "recently": 2,
    "this_month": 14,
    "few_months": 75,
    "long_ago": None,
}


def default_cadence(layer: int) -> int:
    return LAYERS[layer].default_cadence_days


def layer_for_cadence(days: int) -> int:
    """The closest layer whose default rhythm is at least as slow as `days`."""
    for size in sorted(LAYERS):
        if days <= LAYERS[size].default_cadence_days:
            return size
    return 150


def shared_cadence(preferences: list[int]) -> int:
    """The shared rhythm is the slower one: it respects the person who wants more distance."""
    return max(preferences)


def effective_cadence(my_preference: int, shared: int, other_allows_nudges: bool) -> int:
    """Each person may keep a private rhythm for their side, but no faster than the shared one
    unless the other person has said they'd welcome hearing from them more often."""
    if other_allows_nudges:
        return my_preference
    return max(my_preference, shared)


def last_caught_up_date(answer: str | None, today: date) -> date | None:
    if answer is None:
        return None
    days = LAST_CAUGHT_UP_DAYS[answer]
    return None if days is None else today - timedelta(days=days)


def describe_cadence(days: int) -> str:
    if days <= 7:
        return "about every week"
    if days <= 14:
        return "every two weeks"
    if days <= 31:
        return "about every month"
    if days <= 62:
        return "every two months"
    if days <= 95:
        return "every few months"
    if days <= 190:
        return "a couple of times a year"
    if days <= 400:
        return "about once a year"
    return "every couple of years"
