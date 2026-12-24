"""The single place that decides, for one user's tracked contact:

* whether reminders are resting (and until when),
* the effective rhythm (private, or negotiated in a mutual connection),
* the anchor date and the next reminder cursor.

The scheduler and every API mutation go through `Relationship`, so the rules live in one spot.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, select, union
from sqlalchemy.orm import Session

from .cadence import effective_cadence
from .models import AppUser, CatchUp, Connection, ConnectionMember, TrackedContact
from .scheduling import (
    DigestPrefs,
    anchor_date,
    due_state,
    first_slot_at_or_after,
    local_date,
    next_cycle_date,
    slot_on_or_after,
)

# Reasons that describe the owner themself; shown to the owner in plain words.
OWNER_REASONS = {"owner_deleted", "owner_quiet", "owner_away", "paused_by_me"}

NOT_THIS_WEEK = timedelta(days=7)


@dataclass(frozen=True)
class Resting:
    reason: str
    # When the scheduler should look again (None: not until something changes).
    until: datetime | None
    # The owner's own pause end: the only date the owner is ever shown. A friend's pause end
    # would tell them who paused, and for how long.
    own_until: datetime | None = None

    @property
    def by_owner(self) -> bool:
        return self.reason in OWNER_REASONS

    def label_for_owner(self, tz: ZoneInfo) -> str:
        """What the owner sees. Never says who paused or why, unless it was the owner."""
        if self.reason == "owner_quiet":
            return "Quiet mode is on, so reminders are resting"
        if self.reason == "owner_away":
            return "You're away, so reminders are resting"
        if self.reason == "paused_by_me":
            if self.own_until is None:
                return "You paused reminders"
            return f"You paused reminders until {self.own_until.astimezone(tz).strftime('%-d %b')}"
        # A friend's pause, a friend in quiet or away mode, and an ended connection all read the
        # same, with no date: none of them may be told apart.
        return "Reminders resting"


@dataclass(frozen=True)
class _Pause:
    until: datetime | None


def _active_pause(member: ConnectionMember | None, now: datetime) -> _Pause | None:
    """A member's pause that is still running (a pause past its end date is over, even before
    housekeeping tidies the row)."""
    if member is None or member.state != "paused":
        return None
    if member.paused_until is not None and member.paused_until <= now:
        return None
    return _Pause(member.paused_until)


class Relationship:
    def __init__(self, contact: TrackedContact) -> None:
        self.contact = contact
        self.owner: AppUser = contact.owner
        self.connection: Connection | None = contact.connection if contact.connection_id else None
        self.me: ConnectionMember | None = None
        self.other: ConnectionMember | None = None
        if self.connection is not None:
            for member in self.connection.members:
                if member.user_id == self.owner.id:
                    self.me = member
                else:
                    self.other = member

    @property
    def linked(self) -> bool:
        return self.connection is not None

    @property
    def taking_part(self) -> bool:
        """Whether the owner is still in the connection, whatever the other person did. Settings,
        rhythm changes and catch-ups go by this, so they work the same after the other person
        leaves as they would in an endless pause."""
        return self.connection is not None and self.me is not None and self.me.state != "left"

    @property
    def friend_name(self) -> str | None:
        """What the other person calls themself, as far as the owner may know."""
        if self.other is None:
            return None
        return self.other.name_when_left or self.other.user.display_name

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.owner.timezone)

    def today(self, now: datetime) -> date:
        return local_date(now, self.tz)

    def cadence(self) -> int:
        if self.connection is None or self.me is None or self.other is None:
            return self.contact.cadence_days
        return effective_cadence(
            self.me.preferred_cadence_days,
            self.connection.shared_cadence_days,
            # Someone who left reads as having switched signals off, so the rhythm has to agree.
            self.other.allow_nudges and self.connection.state == "active",
        )

    def resting(self, now: datetime) -> Resting | None:
        owner = self.owner
        if owner.deleted_at is not None:
            return Resting("owner_deleted", None)
        if owner.presence == "away":
            return Resting("owner_away", None)
        if owner.presence == "quiet":
            return Resting("owner_quiet", None)
        if self.connection is None:
            return None

        me, other = self.me, self.other
        my_pause = _active_pause(me, now)
        if (
            self.connection.state == "ended"
            or me is None
            or other is None
            or me.state == "left"
            or other.state == "left"
            or other.user.deleted_at is not None
        ):
            # Ending looks like a pause that never ends. The owner's own pause still reads as
            # theirs, exactly as it would if the connection were still going.
            if my_pause is not None and me is not None and me.state != "left":
                return Resting("paused_by_me", my_pause.until, own_until=my_pause.until)
            return Resting("ended", None)

        their_pause = _active_pause(other, now)
        if my_pause is not None or their_pause is not None:
            pauses = [p for p in (my_pause, their_pause) if p is not None]
            # Wake when the last pause ends; an open-ended pause means "until someone resumes".
            until = None if any(p.until is None for p in pauses) else max(p.until for p in pauses if p.until)
            if my_pause is not None:
                return Resting("paused_by_me", until, own_until=my_pause.until)
            return Resting("paused", until)

        # A friend in quiet mode or away: nobody is nudged to contact them.
        if other.user.presence in ("quiet", "away"):
            return Resting("friend_resting", None)
        return None

    def anchor(self, now: datetime) -> date:
        created = self.contact.created_at or now
        return anchor_date(
            last_catch_up_on=self.contact.last_catch_up_on,
            cadence_days=self.cadence(),
            snoozed_until=self.contact.snoozed_until,
            created_on=local_date(created, self.tz),
        )

    def next_cycle(self, now: datetime) -> date:
        return next_cycle_date(self.anchor(now), self.cadence(), self.contact.last_reminded_cycle)

    def prefs(self) -> DigestPrefs:
        return DigestPrefs.for_user(self.owner)

    def compute_next_due_at(self, now: datetime) -> datetime | None:
        """The scheduler cursor: the next digest slot at which a reminder should be planned,
        never earlier than the next upcoming slot (so edits made after today's digest don't
        trigger a second message), or the moment a timed pause ends. None while resting
        indefinitely."""
        resting = self.resting(now)
        if resting is not None:
            return resting.until
        prefs = self.prefs()
        return max(slot_on_or_after(self.next_cycle(now), prefs), first_slot_at_or_after(now, prefs))

    def display_state(self, now: datetime) -> str:
        if self.resting(now) is not None:
            return "resting"
        return due_state(self.anchor(now), self.today(now), self.cadence())


def reschedule(contact: TrackedContact, now: datetime) -> None:
    contact.next_due_at = Relationship(contact).compute_next_due_at(now)


def lock_connections(db: Session, connection_ids: Iterable[uuid.UUID | None]) -> None:
    """Wait for anyone else who is changing these connections.

    A change to a shared relationship reaches both people's contacts. If each request locked its
    own person's contact and then wanted the other's, two friends logging a catch-up at the same
    moment would deadlock. So everything takes its locks in one order: connections (by id), then
    contacts, then what belongs to them (catch-ups, reminders, invites)."""
    ids = {i for i in connection_ids if i is not None}
    if ids:
        db.execute(select(Connection.id).where(Connection.id.in_(ids)).order_by(Connection.id)
                   .with_for_update()).all()


def lock_connections_behind(db: Session, contacts: ColumnElement[bool]) -> set[uuid.UUID | None]:
    """The connections these contacts are in, and any whose shared log holds entries of theirs: when
    someone leaves but keeps the contact, what they logged stays in the log their friend sees.
    Returns what's locked."""
    ids = set(db.scalars(union(
        select(TrackedContact.connection_id).where(contacts),
        select(CatchUp.connection_id).join(
            TrackedContact, TrackedContact.id == CatchUp.tracked_contact_id).where(contacts),
    )))
    lock_connections(db, ids)
    return ids


def lock_connections_of(db: Session, user: AppUser) -> None:
    """Every connection the user is or was in: for changes that reach all their friends."""
    lock_connections(db, db.scalars(
        select(ConnectionMember.connection_id).where(ConnectionMember.user_id == user.id)).all())


def mark_left(member: ConnectionMember, now: datetime) -> None:
    """End one person's part in a connection."""
    if member.state == "left":
        return
    member.state, member.left_at = "left", now
    member.name_when_left = member.user.display_name
    member.connection.state = "ended"
    member.connection.ended_at = member.connection.ended_at or now


def reset_engagement(contact: TrackedContact) -> None:
    """The user responded (caught up, said "not this week", or reached out)."""
    contact.ignored_reminders = 0
    contact.suggest_slower = False
