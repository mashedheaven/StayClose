"""The optional mutual upgrade: "Invite Alex to stay close together".

The *user* sends the link from their own messenger; StayClose never contacts anyone who hasn't
signed up (PDPA purpose limits, and Singapore DNC rules for server-sent messages).

Rules: at most N open invites per user; tokens are single-use and expire after 7 days; an invite
that runs out unaccepted blocks re-inviting that contact for 90 days. Cancelling one doesn't, but
only three links per contact fit in any 90 days.

The inviter never learns whether a link was opened, declined or blocked. They hold the link too,
so hiding it in the app isn't enough: whatever they press or open (cancel, invite again, their own
link in a private window) has to answer the same in every case.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, aliased

from ..analytics import is_link_preview_bot, track
from ..cadence import layer_for_cadence
from ..config import get_settings
from ..errors import AppError
from ..models import AppUser, Block, Connection, ConnectionMember, Invite, TrackedContact
from ..relationships import (
    Relationship,
    lock_connections,
    lock_connections_behind,
    mark_left,
    reschedule,
    reset_engagement,
)
from ..security import hash_token, new_invite_token
from .catchups import keep_entries


@dataclass
class InviteStatus:
    state: str  # none | sent | cooldown | connected
    expires_at: datetime | None = None
    can_invite_after: datetime | None = None


def _open_clause(now: datetime):
    return and_(
        Invite.consumed_at.is_(None),
        Invite.revoked_at.is_(None),
        Invite.expires_at > now,
    )


def open_invite(db: Session, contact: TrackedContact, now: datetime) -> Invite | None:
    """The contact's unexpired, unaccepted, unrevoked invite. Includes declined ones, because a
    decline must look exactly like silence to the inviter."""
    return db.scalar(
        select(Invite)
        .where(Invite.tracked_contact_id == contact.id, _open_clause(now))
        .order_by(Invite.created_at.desc())
        .limit(1)
    )


def cooldown_until(db: Session, contact: TrackedContact) -> datetime | None:
    """When this person can be invited again, if anything is in the way.

    Depends only on what the inviter did and on the calendar. If opening, declining or blocking
    changed the answer, cancelling an invite would work as a read receipt.
    """
    settings = get_settings()
    wait = timedelta(days=settings.reinvite_cooldown_days)
    unaccepted = db.scalars(
        select(Invite)
        .where(Invite.tracked_contact_id == contact.id, Invite.consumed_at.is_(None))
        .order_by(Invite.created_at.desc())
    ).all()
    # Ran out, whether it was ignored or declined: counted from expiry either way.
    ends = [invite.expires_at + wait for invite in unaccepted if invite.revoked_at is None]
    # Cancelled: free, so a lost link can be replaced. But only so many links fit in one wait,
    # or cancelling would be a way around it.
    limit = settings.max_links_per_person
    if len(unaccepted) >= limit:
        ends.append(unaccepted[limit - 1].created_at + wait)
    return max(ends, default=None)


def invite_status(db: Session, contact: TrackedContact, now: datetime) -> InviteStatus:
    if contact.connection_id:
        return InviteStatus("connected")
    current = open_invite(db, contact, now)
    if current is not None:
        return InviteStatus("sent", expires_at=current.expires_at)
    until = cooldown_until(db, contact)
    if until is not None and until > now:
        return InviteStatus("cooldown", can_invite_after=until)
    return InviteStatus("none")


def create_invite(db: Session, user: AppUser, contact: TrackedContact, now: datetime) -> tuple[Invite, str]:
    settings = get_settings()
    if contact.connection_id:
        raise AppError(409, "already_connected", f"You're already staying close with {contact.display_name}.")
    if open_invite(db, contact, now) is not None:
        raise AppError(409, "invite_open",
                       f"There's already an open invite for {contact.display_name}. "
                       "Cancel it if you need a fresh link.")
    until = cooldown_until(db, contact)
    if until is not None and until > now:
        local = until.astimezone(ZoneInfo(user.timezone))  # the date as the user's calendar shows it
        raise AppError(409, "invite_cooldown",
                       f"You can invite {contact.display_name} again from {local:%-d %b %Y}.")
    open_count = db.scalar(
        select(func.count()).select_from(Invite).where(Invite.inviter_id == user.id, _open_clause(now))
    )
    if open_count is not None and open_count >= settings.max_open_invites:
        raise AppError(429, "too_many_invites",
                       f"You can have {settings.max_open_invites} open invites at a time.")
    if user.presence == "away":
        raise AppError(409, "away", "Switch off away mode before inviting people.")

    token = new_invite_token()
    invite = Invite(
        id=uuid.uuid4(),
        inviter_id=user.id,
        tracked_contact_id=contact.id,
        token_hash=hash_token(token),
        proposed_cadence_days=Relationship(contact).cadence(),
        created_at=now,
        expires_at=now + timedelta(days=settings.invite_ttl_days),
    )
    db.add(invite)
    track(db, "invite_sent", at=now, user_id=user.id, subject_id=invite.id)
    return invite, token


def revoke_invite(db: Session, user: AppUser, contact: TrackedContact, now: datetime) -> None:
    invite = open_invite(db, contact, now)
    if invite is not None:
        invite.revoked_at = now


def invite_url(token: str) -> str:
    return f"{get_settings().app_base_url}/i/{token}"


def share_text(user: AppUser, contact: TrackedContact, url: str) -> str:
    first_name = contact.display_name.split()[0] if contact.display_name.strip() else "there"
    return (
        f"Hey {first_name}, I'm trying StayClose so we don't drift. "
        f"Want to stay close together? {url}"
    )


# --- Landing page -----------------------------------------------------------------------------


def find_by_token(db: Session, token: str) -> Invite | None:
    if not token or len(token) > 64:
        return None
    return db.scalar(select(Invite).where(Invite.token_hash == hash_token(token)))


def blocked_between(db: Session, a: uuid.UUID, b: uuid.UUID) -> bool:
    return db.scalar(
        select(func.count()).select_from(Block).where(
            or_(and_(Block.blocker_id == a, Block.blocked_id == b),
                and_(Block.blocker_id == b, Block.blocked_id == a))
        )
    ) > 0


def active_connection_between(db: Session, a: uuid.UUID, b: uuid.UUID) -> Connection | None:
    mine = select(ConnectionMember.connection_id).where(ConnectionMember.user_id == a,
                                                        ConnectionMember.state != "left")
    return db.scalar(
        select(Connection)
        .join(ConnectionMember, ConnectionMember.connection_id == Connection.id)
        .where(Connection.state == "active", ConnectionMember.user_id == b,
               ConnectionMember.state != "left", Connection.id.in_(mine))
        .limit(1)
    )


def landing_state(db: Session, invite: Invite | None, viewer: AppUser | None, now: datetime) -> str:
    """valid | invalid | expired | used | unavailable | own | already_connected"""
    if invite is None:
        return "invalid"
    if invite.consumed_at is not None:
        return "used"
    # Not `declined_at`: the inviter can open their own link, so a declined one has to look and
    # work like one nobody has answered.
    if invite.revoked_at is not None or invite.expires_at <= now:
        return "expired"
    inviter = invite.inviter
    if inviter.deleted_at is not None or inviter.presence == "away":
        return "unavailable"
    if viewer is not None:
        if viewer.id == inviter.id:
            return "own"
        if blocked_between(db, viewer.id, inviter.id):
            return "unavailable"
        if active_connection_between(db, viewer.id, inviter.id) is not None:
            return "already_connected"
    return "valid"


def mark_opened(db: Session, invite: Invite, user_agent: str | None, now: datetime) -> None:
    if invite.opened_at is None and not is_link_preview_bot(user_agent):
        invite.opened_at = now
        track(db, "invite_opened", at=now, subject_id=invite.id)


def accept_invite(db: Session, token: str, viewer: AppUser, now: datetime, *,
                  preferred_cadence_days: int | None = None,
                  link_contact_id: uuid.UUID | None = None) -> tuple[Connection, TrackedContact]:
    """Returns the new connection and the viewer's own tracked contact for the inviter."""
    invite = find_by_token(db, token)
    my_contact = previous = inviter_contact = None
    if invite is not None:
        # Every lock comes before the first check, in the usual order (see `lock_connections`).
        _one_at_a_time(db, invite.inviter_id, viewer.id)
        lock_connections_behind(db, or_(TrackedContact.id == invite.tracked_contact_id, and_(
            TrackedContact.id == link_contact_id, TrackedContact.owner_id == viewer.id)))
        if link_contact_id is not None:
            my_contact = db.scalar(
                select(TrackedContact).where(TrackedContact.id == link_contact_id,
                                             TrackedContact.owner_id == viewer.id).with_for_update()
            )
        else:
            previous = contact_from_ended_connection(db, viewer, invite.inviter_id, lock=True)
        inviter_contact = db.scalar(
            select(TrackedContact).where(TrackedContact.id == invite.tracked_contact_id)
            .with_for_update().execution_options(populate_existing=True)
        )
        invite = db.scalar(select(Invite).where(Invite.id == invite.id)
                           .with_for_update().execution_options(populate_existing=True))
    state = landing_state(db, invite, viewer, now)
    if state != "valid" or invite is None:
        raise AppError(409, f"invite_{state}", "This invite isn't available any more.")
    if inviter_contact is None or inviter_contact.connection_id is not None:
        raise AppError(409, "invite_used", "This invite isn't available any more.")

    inviter_pref = Relationship(inviter_contact).cadence()
    my_pref = preferred_cadence_days or inviter_pref
    if not 1 <= my_pref <= 730:
        raise AppError(422, "bad_cadence", "Pick a rhythm between a day and two years.")

    if link_contact_id is not None:
        if my_contact is None or my_contact.connection_id is not None:
            raise AppError(422, "bad_link_contact", "Pick someone who isn't already connected.")
        my_contact.cadence_days = my_pref
    elif previous is not None:
        # Staying close again after an earlier connection ended: keep the notes and history the
        # viewer already has rather than adding the same person twice.
        my_contact, old_member = previous
        keep_entries(db, my_contact, theirs_too=True)
        mark_left(old_member, now)
        my_contact.cadence_days = my_pref
    else:
        from .contacts import _check_capacity

        _check_capacity(db, viewer)
        my_contact = TrackedContact(
            id=uuid.uuid4(),
            owner_id=viewer.id,
            display_name=invite.inviter.display_name,
            layer=layer_for_cadence(my_pref),
            cadence_days=my_pref,
            created_at=now,
            updated_at=now,
        )
        my_contact.owner = viewer
        db.add(my_contact)

    connection = Connection(id=uuid.uuid4(), shared_cadence_days=max(inviter_pref, my_pref),
                            state="active", created_at=now)
    db.add(connection)
    db.add_all([
        ConnectionMember(connection_id=connection.id, user_id=invite.inviter_id,
                         preferred_cadence_days=inviter_pref, created_at=now),
        ConnectionMember(connection_id=connection.id, user_id=viewer.id,
                         preferred_cadence_days=my_pref, created_at=now),
    ])
    db.flush()
    inviter_contact.connection_id = connection.id
    my_contact.connection_id = connection.id
    invite.consumed_at = now
    invite.accepted_by = viewer.id
    invite.connection_id = connection.id
    db.flush()
    db.refresh(connection)

    # The invite itself was a personal message, so both schedules start from today.
    for contact in (inviter_contact, my_contact):
        db.refresh(contact)
        today = Relationship(contact).today(now)
        if contact.last_catch_up_on is None or contact.last_catch_up_on < today:
            contact.last_catch_up_on = today
        reset_engagement(contact)
        reschedule(contact, now)
    track(db, "invite_accepted", at=now, user_id=viewer.id, subject_id=invite.id,
          guest=viewer.is_guest)
    return connection, my_contact


def _one_at_a_time(db: Session, a: uuid.UUID, b: uuid.UUID) -> None:
    """Two people can invite each other, and both say yes at the same moment. One of them has to
    find out that they're already connected."""
    pair = ":".join(sorted((str(a), str(b))))
    db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(f"pair:{pair}", 0))))


def contact_from_ended_connection(
    db: Session, viewer: AppUser, inviter_id: uuid.UUID, *, lock: bool = False,
) -> tuple[TrackedContact, ConnectionMember] | None:
    """The viewer's contact still linked to an earlier, since-ended connection with the inviter
    (it reads as "Reminders resting" on their side), with the viewer's membership in it."""
    mine = aliased(ConnectionMember)
    theirs = aliased(ConnectionMember)
    stmt = (
        select(TrackedContact, mine)
        .join(Connection, Connection.id == TrackedContact.connection_id)
        .join(mine, and_(mine.connection_id == Connection.id, mine.user_id == viewer.id))
        .join(theirs, and_(theirs.connection_id == Connection.id, theirs.user_id == inviter_id))
        .where(TrackedContact.owner_id == viewer.id, Connection.state == "ended")
        .order_by(Connection.created_at.desc())
        .limit(1)
    )
    if lock:
        lock_connections(db, db.scalars(stmt.with_only_columns(TrackedContact.connection_id)).all())
        stmt = stmt.with_for_update(of=TrackedContact)
    row = db.execute(stmt).first()
    return (row[0], row[1]) if row is not None else None


def decline_invite(db: Session, token: str, now: datetime) -> None:
    invite = find_by_token(db, token)
    if invite is not None and invite.consumed_at is None and invite.declined_at is None:
        invite.declined_at = now
        track(db, "invite_declined", at=now, subject_id=invite.id)


def revoke_all_open(db: Session, user: AppUser, now: datetime) -> None:
    for invite in db.scalars(select(Invite).where(Invite.inviter_id == user.id, _open_clause(now))):
        invite.revoked_at = now
