"""Export, account deletion and the grace period.

Deleting an account:
* takes effect for shared data at once: every membership is set to `left`, and each friend's
  side falls back to their own private tracked contact (they keep their notes and the catch-ups
  they logged, and lose the ones only the other person did);
* signs the user out everywhere and cancels open invites;
* hard-deletes everything else after a 30-day grace period (the user can restore before then).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session, selectinload

from ..analytics import track
from ..config import get_settings
from ..models import (
    AppUser,
    Block,
    CatchUp,
    Connection,
    ConnectionMember,
    Invite,
    Nudge,
    PasskeyCredential,
    ReminderChannel,
    StatusEvent,
    TrackedContact,
)
from ..relationships import lock_connections_of, mark_left, reschedule
from .auth import revoke_all_sessions
from .catchups import history, in_shared_log, keep_entries, pending_for_contact
from .contacts import decrypt_private
from .invites import revoke_all_open


def _iso(value: Any) -> Any:
    if isinstance(value, datetime) and value.tzinfo is not None:
        return value.astimezone(UTC).isoformat()  # instants in UTC, whatever the database's zone
    return value.isoformat() if hasattr(value, "isoformat") else value


def export_user_data(db: Session, user: AppUser, now: datetime) -> dict[str, Any]:
    contacts = db.scalars(select(TrackedContact).where(TrackedContact.owner_id == user.id)).all()
    contact_rows = []
    for c in contacts:
        handle, notes = decrypt_private(user, c)
        # What the app shows them, not the rows on their own contact: those also change when the
        # other person in a connection leaves.
        catch_ups = sorted([*history(db, c, limit=None), *pending_for_contact(db, c)],
                           key=lambda cu: cu.occurred_on)
        contact_rows.append({
            "id": str(c.id),
            "display_name": c.display_name,
            "layer": c.layer,
            "rhythm_days": c.cadence_days,
            "reach_kind": c.reach_kind,
            "reach_handle": handle,
            "private_notes": notes,
            "last_catch_up_on": _iso(c.last_catch_up_on),
            "shared_connection_id": str(c.connection_id) if c.connection_id else None,
            "created_at": _iso(c.created_at),
            "catch_ups": [
                {"occurred_on": _iso(cu.occurred_on), "medium": cu.medium, "status": cu.status,
                 "shared": in_shared_log(c, cu), "logged_by_me": cu.logged_by == user.id}
                for cu in catch_ups
            ],
        })
    memberships = db.scalars(select(ConnectionMember).where(ConnectionMember.user_id == user.id)).all()
    channels = db.scalars(select(ReminderChannel).where(ReminderChannel.user_id == user.id)).all()
    events = db.scalars(select(StatusEvent).where(StatusEvent.user_id == user.id)
                        .order_by(StatusEvent.at)).all()
    invites = db.scalars(select(Invite).where(Invite.inviter_id == user.id)).all()
    passkeys = db.scalars(select(PasskeyCredential).where(PasskeyCredential.user_id == user.id)).all()
    blocks = db.scalars(select(Block).where(Block.blocker_id == user.id)).all()
    return {
        "exported_at": _iso(now),
        "format": "stayclose-export-v1",
        "account": {
            "id": str(user.id),
            "display_name": user.display_name,
            "email": user.email,
            "timezone": user.timezone,
            "availability": user.availability,
            "life_update": user.life_update,
            "mode": user.presence,
            "digest": {"time": _iso(user.digest_time), "frequency": user.digest_frequency,
                       "weekday": user.digest_weekday},
            "quiet_hours": {"start": _iso(user.quiet_start), "end": _iso(user.quiet_end)},
            "created_at": _iso(user.created_at),
        },
        "people": contact_rows,
        "connections": [
            {"connection_id": str(m.connection_id), "my_rhythm_days": m.preferred_cadence_days,
             "allow_thinking_of_you": m.allow_nudges, "share_status": m.share_status,
             "state": m.state, "paused_until": _iso(m.paused_until)}
            for m in memberships
        ],
        "reminder_channels": [
            {"kind": ch.kind, "label": ch.label, "enabled": ch.enabled, "created_at": _iso(ch.created_at)}
            for ch in channels
        ],
        "invites_sent": [
            {"created_at": _iso(i.created_at), "expires_at": _iso(i.expires_at),
             "accepted": i.consumed_at is not None}
            for i in invites
        ],
        "passkeys": [{"name": p.name, "created_at": _iso(p.created_at)} for p in passkeys],
        "blocked_user_ids": [str(b.blocked_id) for b in blocks],
        "status_history": [
            {"field": e.field, "from": e.old_value, "to": e.new_value, "at": _iso(e.at),
             "visible_to_friends_from": _iso(e.effective_at)}
            for e in events
        ],
    }


def request_deletion(db: Session, user: AppUser, now: datetime) -> datetime:
    """Returns when the account will be permanently deleted."""
    lock_connections_of(db, user)
    holding_entries = select(CatchUp.tracked_contact_id).where(CatchUp.logged_by == user.id)
    db.execute(select(TrackedContact.id)
               .where(or_(TrackedContact.owner_id == user.id, TrackedContact.id.in_(holding_entries)))
               .order_by(TrackedContact.id).with_for_update())
    user.deleted_at = now
    fallen_back: list[TrackedContact] = []
    for member in db.scalars(
        select(ConnectionMember).where(ConnectionMember.user_id == user.id)
        .options(selectinload(ConnectionMember.connection))
        .execution_options(populate_existing=True)
    ).all():
        mark_left(member, now)
        # Each side falls back to a private record: the friend's from today, and the user's own in
        # case they come back within the grace period.
        linked = db.scalars(select(TrackedContact)
                            .where(TrackedContact.connection_id == member.connection_id)).all()
        for contact in linked:
            keep_entries(db, contact)
        for contact in linked:
            contact.connection_id = None
        fallen_back.extend(c for c in linked if c.owner_id != user.id)
        db.execute(update(CatchUp).where(CatchUp.connection_id == member.connection_id)
                   .values(connection_id=None, confirmed_by=None),
                   execution_options={"synchronize_session": False})
    # Entries of theirs that friends kept from connections that ended earlier.
    friends_contacts = select(TrackedContact.id).where(TrackedContact.owner_id != user.id)
    db.execute(delete(CatchUp).where(CatchUp.logged_by == user.id,
                                     CatchUp.tracked_contact_id.in_(friends_contacts)),
               execution_options={"synchronize_session": False})
    db.execute(delete(Nudge).where(or_(Nudge.sender_id == user.id, Nudge.recipient_id == user.id)),
               execution_options={"synchronize_session": False})
    revoke_all_open(db, user, now)
    revoke_all_sessions(db, user)
    db.flush()
    own = db.scalars(select(TrackedContact).where(TrackedContact.owner_id == user.id)).all()
    for contact in [*fallen_back, *own]:
        db.refresh(contact)
        reschedule(contact, now)
    track(db, "account_deletion_requested", at=now, user_id=user.id)
    return now + timedelta(days=get_settings().deletion_grace_days)


def restore_account(db: Session, user: AppUser, now: datetime) -> None:
    user.deleted_at = None
    db.flush()
    for contact in db.scalars(select(TrackedContact).where(TrackedContact.owner_id == user.id)
                              .order_by(TrackedContact.id).with_for_update()):
        reschedule(contact, now)
    track(db, "account_restored", at=now, user_id=user.id)


def hard_delete_expired(db: Session, now: datetime) -> int:
    cutoff = now - timedelta(days=get_settings().deletion_grace_days)
    ids = db.scalars(select(AppUser.id).where(AppUser.deleted_at.is_not(None),
                                              AppUser.deleted_at <= cutoff)).all()
    if not ids:
        return 0
    db.execute(delete(AppUser).where(AppUser.id.in_(ids)))  # cascades to everything they own
    # Connections nobody belongs to any more.
    db.execute(
        delete(Connection).where(
            ~Connection.id.in_(select(ConnectionMember.connection_id)),
        )
    )
    return len(ids)
