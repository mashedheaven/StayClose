"""Mutual connections: rhythm negotiation, invisible pausing, leaving, blocking, and the opt-in
"Thinking of you 💛" signal.

Principles from the research doc:
* Pausing works like Facebook's Snooze: the other person's reminders just stop. They see
  "Reminders resting", never who paused.
* Ending looks like a pause that never ends. A goodbye note is sent only if the person ending it
  explicitly writes one.
* Blocking is one tap, silent, and cannot be undone by the blocked person.
* "Thinking of you" is off by default, only the recipient can enable it, it is limited to one per
  rhythm period, and it is delivered silently.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, aliased, selectinload

from ..analytics import track
from ..cadence import shared_cadence
from ..errors import AppError, not_found
from ..models import (
    AppUser,
    Block,
    Connection,
    ConnectionMember,
    Invite,
    Nudge,
    StatusEvent,
    TrackedContact,
)
from ..relationships import (
    Relationship,
    lock_connections_behind,
    lock_connections_of,
    mark_left,
    reschedule,
    reset_engagement,
)
from .catchups import keep_entries, leave_entries_behind
from .invites import revoke_all_open

GOODBYE_MAX = 280


def get_connection(db: Session, user: AppUser, connection_id: uuid.UUID) -> Connection:
    """One of the user's connections, locked, along with the others their contact has entries in."""
    lock_connections_behind(db, and_(TrackedContact.owner_id == user.id,
                                     TrackedContact.connection_id == connection_id))
    conn = db.scalar(
        select(Connection)
        .where(Connection.id == connection_id)
        .options(selectinload(Connection.members))
        .with_for_update(of=Connection)
    )
    if conn is None or not any(m.user_id == user.id for m in conn.members):
        raise not_found("That connection")
    return conn


def sides(conn: Connection, user: AppUser) -> tuple[ConnectionMember, ConnectionMember | None]:
    me = next(m for m in conn.members if m.user_id == user.id)
    other = next((m for m in conn.members if m.user_id != user.id), None)
    return me, other


def linked_contacts(db: Session, conn: Connection) -> list[TrackedContact]:
    return list(db.scalars(select(TrackedContact).where(TrackedContact.connection_id == conn.id)))


def _require_member(me: ConnectionMember) -> None:
    """Only someone who left is refused. If the *other* person left, the connection keeps working
    from this side (settings save, pauses run) so nothing gives their leaving away."""
    if me.state == "left":
        raise AppError(409, "connection_ended", "You're no longer staying close with them.")


def still_shared(conn: Connection, me: ConnectionMember, other: ConnectionMember | None) -> bool:
    return conn.state == "active" and me.state != "left" and other is not None and other.state != "left"


def _reschedule_all(db: Session, conn: Connection, now: datetime) -> None:
    db.flush()
    for contact in linked_contacts(db, conn):
        db.refresh(contact)
        reschedule(contact, now)


def set_my_preferences(
    db: Session, user: AppUser, conn: Connection, now: datetime, *,
    preferred_cadence_days: int | None = None,
    allow_nudges: bool | None = None,
    share_status: bool | None = None,
) -> ConnectionMember:
    me, _ = sides(conn, user)
    _require_member(me)
    if preferred_cadence_days is not None:
        if not 1 <= preferred_cadence_days <= 730:
            raise AppError(422, "bad_cadence", "Pick a rhythm between a day and two years.")
        me.preferred_cadence_days = preferred_cadence_days
        # Every member's last preference counts, including someone who left: the shared rhythm
        # then behaves exactly as it would if they were still here.
        conn.shared_cadence_days = shared_cadence([m.preferred_cadence_days for m in conn.members])
        for contact in linked_contacts(db, conn):
            if contact.owner_id == user.id:
                contact.cadence_days = preferred_cadence_days  # private fallback mirrors it
            reset_engagement(contact)
    if allow_nudges is not None:
        me.allow_nudges = allow_nudges
    if share_status is not None:
        me.share_status = share_status
    _reschedule_all(db, conn, now)
    return me


def pause(db: Session, user: AppUser, conn: Connection, until: datetime | None,
          now: datetime) -> None:
    me, _ = sides(conn, user)
    _require_member(me)
    if until is not None and until <= now:
        raise AppError(422, "bad_pause", "Pick a date in the future.")
    me.state = "paused"
    me.paused_until = until
    db.add(StatusEvent(user_id=user.id, field="pause", old_value=None,
                       new_value=until.isoformat() if until else "until resumed", at=now,
                       effective_at=now))
    _reschedule_all(db, conn, now)


def resume(db: Session, user: AppUser, conn: Connection, now: datetime) -> None:
    me, _ = sides(conn, user)
    _require_member(me)
    if me.state == "paused":
        me.state = "active"
        me.paused_until = None
        db.add(StatusEvent(user_id=user.id, field="pause", old_value="paused",
                           new_value="resumed", at=now, effective_at=now))
    _reschedule_all(db, conn, now)


def leave_connection(db: Session, user: AppUser, conn: Connection, now: datetime, *,
                     keep_private: bool = True, goodbye_note: str | None = None) -> None:
    """End the connection. The other person sees "Reminders resting" with no end date."""
    me, _ = sides(conn, user)
    if me.state == "left":
        return
    note = (goodbye_note or "").strip()
    if len(note) > GOODBYE_MAX:
        raise AppError(422, "goodbye_too_long", "Keep the note short.")
    # Only the first person to leave can leave a note: the other one has already gone.
    if note and conn.state == "active":
        conn.goodbye_note = note
        conn.goodbye_from = user.id
    mark_left(me, now)

    mine = next((c for c in linked_contacts(db, conn) if c.owner_id == user.id), None)
    if mine is not None:
        for invite in db.scalars(select(Invite).where(Invite.tracked_contact_id == mine.id,
                                                      Invite.consumed_at.is_(None),
                                                      Invite.revoked_at.is_(None))):
            invite.revoked_at = now
        # Either way the shared catch-up log stays exactly as the other person saw it: entries
        # vanishing from their history would give the leaving away.
        if keep_private:
            keep_entries(db, mine)
            mine.connection_id = None
            reschedule(mine, now)
        else:
            leave_entries_behind(db, mine)
            db.delete(mine)
    track(db, "connection_ended", at=now, user_id=user.id, subject_id=conn.id)
    _reschedule_all(db, conn, now)


def block(db: Session, user: AppUser, connection_id: uuid.UUID, now: datetime) -> None:
    lock_connections_of(db, user)  # all of them, before any one (see `lock_connections`)
    conn = get_connection(db, user, connection_id)
    _, other = sides(conn, user)
    if other is not None:
        block_user(db, user, other.user_id, now)
    leave_connection(db, user, conn, now)


def block_user(db: Session, user: AppUser, other_id: uuid.UUID, now: datetime) -> None:
    if other_id == user.id:
        return
    # From an invite left open in another tab, they may be staying close with them by now.
    for conn in _connections(db, user):
        _, other = sides(conn, user)
        if other is not None and other.user_id == other_id:
            leave_connection(db, user, conn, now)
    if db.get(Block, (user.id, other_id)) is None:
        db.add(Block(blocker_id=user.id, blocked_id=other_id, created_at=now))
    # Signals from them disappear.
    for nudge in db.scalars(select(Nudge).where(Nudge.sender_id == other_id,
                                                Nudge.recipient_id == user.id)):
        db.delete(nudge)
    track(db, "blocked", at=now, user_id=user.id)


def unblock(db: Session, user: AppUser, other_id: uuid.UUID) -> None:
    row = db.get(Block, (user.id, other_id))
    if row is not None:
        db.delete(row)


def list_blocked(db: Session, user: AppUser) -> list[tuple[Block, AppUser]]:
    rows = db.execute(
        select(Block, AppUser).join(AppUser, AppUser.id == Block.blocked_id)
        .where(Block.blocker_id == user.id).order_by(Block.created_at.desc())
    ).all()
    return [(b, u) for b, u in rows]


def can_send_nudge(conn: Connection, me: ConnectionMember, other: ConnectionMember | None,
                   cadence_days: int, now: datetime) -> bool:
    if conn.state != "active" or me.state == "left" or other is None or other.state == "left":
        return False
    if not other.allow_nudges:
        return False
    if me.last_nudge_sent_at is not None:
        return (now - me.last_nudge_sent_at).days >= cadence_days
    return True


def send_nudge(db: Session, user: AppUser, conn: Connection, now: datetime) -> Nudge:
    me, other = sides(conn, user)
    _require_member(me)
    # An ended connection answers exactly like "they've switched signals off".
    if not still_shared(conn, me, other) or other is None or not other.allow_nudges:
        raise AppError(403, "nudges_off", "They haven't turned on 'Thinking of you' signals.")
    my_contact = next((c for c in linked_contacts(db, conn) if c.owner_id == user.id), None)
    cadence = Relationship(my_contact).cadence() if my_contact else conn.shared_cadence_days
    if not can_send_nudge(conn, me, other, cadence, now):
        raise AppError(429, "nudge_rate", "You've already sent one recently. Once per rhythm is plenty.")
    nudge = Nudge(connection_id=conn.id, sender_id=user.id, recipient_id=other.user_id,
                  created_at=now)
    me.last_nudge_sent_at = now
    db.add(nudge)
    track(db, "nudge_sent", at=now, user_id=user.id, subject_id=conn.id)
    return nudge


def deliverable_nudges(db: Session, user: AppUser, now: datetime, *,
                       undelivered_only: bool = False) -> list[tuple[Nudge, str]]:
    """The "Thinking of you" signals the user can see right now, each labelled with the user's own
    name for the sender (never the sender's chosen name).

    A signal waits while the recipient has paused the connection, and never arrives once it has
    ended, whoever ended it."""
    mine = aliased(ConnectionMember)
    theirs = aliased(ConnectionMember)
    my_side_open = or_(mine.state == "active",
                       and_(mine.state == "paused", mine.paused_until.is_not(None),
                            mine.paused_until <= now))
    stmt = (
        select(Nudge, TrackedContact.display_name)
        .join(Connection, Connection.id == Nudge.connection_id)
        .join(mine, and_(mine.connection_id == Nudge.connection_id, mine.user_id == user.id))
        .join(theirs, and_(theirs.connection_id == Nudge.connection_id,
                           theirs.user_id == Nudge.sender_id))
        .join(TrackedContact, and_(TrackedContact.connection_id == Nudge.connection_id,
                                   TrackedContact.owner_id == user.id))
        .where(Nudge.recipient_id == user.id, Nudge.seen_at.is_(None),
               Connection.state == "active", my_side_open, theirs.state != "left")
        .order_by(Nudge.created_at)
    )
    if undelivered_only:
        stmt = stmt.where(Nudge.delivered_at.is_(None))
    return [(nudge, label) for nudge, label in db.execute(stmt).all()]


def mark_nudge_seen(db: Session, user: AppUser, nudge_id: uuid.UUID, now: datetime) -> None:
    nudge = db.get(Nudge, nudge_id)
    if nudge is None or nudge.recipient_id != user.id:
        raise not_found("That signal")
    nudge.seen_at = now


def _connections(db: Session, user: AppUser) -> list[Connection]:
    """Every connection the user hasn't left, locked. Includes those the other person already
    ended: they still read as "resting" here."""
    lock_connections_of(db, user)
    return list(db.scalars(
        select(Connection)
        .join(ConnectionMember, ConnectionMember.connection_id == Connection.id)
        .where(ConnectionMember.user_id == user.id, ConnectionMember.state != "left")
        .options(selectinload(Connection.members))
        .execution_options(populate_existing=True)
    ))


def reset_everything(db: Session, user: AppUser, now: datetime) -> int:
    """Leave every shared connection at once (the breakup-tool logic) and cancel open invites.
    Your own contacts stay, as private reminders."""
    conns = _connections(db, user)
    for conn in conns:
        leave_connection(db, user, conn, now)
    revoke_all_open(db, user, now)
    track(db, "reset_everything", at=now, user_id=user.id, count=len(conns))
    return len(conns)
