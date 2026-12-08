"""Reminder delivery. Web push alone isn't enough (iOS only pushes to Home Screen web apps), so a
digest can go out over web push, Telegram or email. Each user's channels are tried in priority
order; the first that succeeds wins."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from ..deeplinks import ReachAction
from ..models import ReminderChannel

log = logging.getLogger(__name__)


@dataclass
class DigestPerson:
    contact_id: str
    name: str
    actions: list[ReachAction] = field(default_factory=list)


@dataclass
class DigestConfirmation:
    catch_up_id: str
    name: str


@dataclass
class Digest:
    greeting: str
    title: str
    people: list[DigestPerson]
    open_url: str
    more_count: int = 0
    confirmations: list[DigestConfirmation] = field(default_factory=list)
    nudges_from: list[str] = field(default_factory=list)
    slower: list[DigestPerson] = field(default_factory=list)
    caught_up_line: str | None = None
    reassurance: str | None = None


@dataclass
class SendResult:
    ok: bool
    error: str | None = None
    permanent: bool = False  # the address is dead (e.g. push subscription gone, bot blocked)


Sender = Callable[[Session, ReminderChannel, Digest], SendResult]


def senders() -> dict[str, Sender]:
    from . import email, telegram, webpush

    return {
        "email": email.send_digest,
        "telegram": telegram.send_digest,
        "webpush": webpush.send_digest,
    }


def deliver(db: Session, channels: list[ReminderChannel], digest: Digest) -> tuple[str | None, str]:
    """Try channels in priority order. Returns (channel kind or None, outcome)."""
    usable = [c for c in channels if c.enabled and c.verified_at is not None]
    if not usable:
        return None, "no_channel"
    table = senders()
    for channel in sorted(usable, key=lambda c: c.priority):
        try:
            result = table[channel.kind](db, channel, digest)
        except Exception as exc:  # a broken provider must not stop other users' digests
            log.exception("channel %s failed", channel.kind)
            result = SendResult(False, error=str(exc)[:300])
        if result.ok:
            channel.last_error = None
            return channel.kind, "sent"
        channel.last_error = result.error
        if result.permanent:
            channel.enabled = False
    return None, "failed"
