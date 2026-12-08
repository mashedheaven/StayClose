"""Catch-ups. StayClose never sees the conversation, so it combines signals honestly:

1. a tap on a reach-out button logs a *pending* catch-up (an intention, not a fact);
2. a later "Did you and Alex catch up? 👍 / Not yet" confirms or discards it;
3. in a mutual connection either person's confirmation counts, and two logs within 48 hours are
   merged into one catch-up.

Taps and confirmed catch-ups are reported separately; taps are never counted as catch-ups.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.orm import Session

from ..analytics import track
from ..errors import AppError, not_found
from ..models import MEDIUMS, AppUser, CatchUp, Connection, TrackedContact
from ..relationships import Relationship, reschedule, reset_engagement

MERGE_WINDOW = timedelta(hours=48)


def _check_medium(medium: str | None) -> str | None:
    if medium is not None and medium not in MEDIUMS:
        raise AppError(422, "bad_medium", "Unknown way of catching up.")
    return medium


def _shared_connection(contact: TrackedContact) -> Connection | None:
    conn = contact.connection if contact.connection_id else None
    return conn if conn is not None and conn.state == "active" else None


def log_reach_out(db: Session, user: AppUser, contact: TrackedContact, medium: str | None,
                  now: datetime) -> CatchUp:
    medium = _check_medium(medium)
    today = Relationship(contact).today(now)
    existing = db.scalar(
        select(CatchUp).where(
            CatchUp.tracked_contact_id == contact.id,
            CatchUp.logged_by == user.id,
            CatchUp.status == "pending",
            CatchUp.occurred_on == today,
        )
    )
    reset_engagement(contact)
    track(db, "reach_out_tap", at=now, user_id=user.id, subject_id=contact.id, medium=medium)
    if existing is not None:
        existing.medium = medium or existing.medium
        return existing
    conn = _shared_connection(contact)
    row = CatchUp(
        id=uuid.uuid4(),
        tracked_contact_id=contact.id,
        connection_id=conn.id if conn else None,
        occurred_on=today,
        medium=medium,
        status="pending",
        logged_by=user.id,
        created_at=now,
    )
    db.add(row)
    return row


def get_pending(db: Session, user: AppUser, catch_up_id: uuid.UUID) -> CatchUp:
    row = db.get(CatchUp, catch_up_id)
    if row is None or row.logged_by != user.id or row.status != "pending":
        raise not_found("That catch-up")
    return row


def dismiss_pending(db: Session, user: AppUser, catch_up_id: uuid.UUID) -> None:
    db.delete(get_pending(db, user, catch_up_id))


def confirm_pending(db: Session, user: AppUser, catch_up_id: uuid.UUID, now: datetime) -> CatchUp:
    from .contacts import get_owned

    row = get_pending(db, user, catch_up_id)
    contact = get_owned(db, user, row.tracked_contact_id, lock=True)
    return record_catch_up(db, user, contact, occurred_on=row.occurred_on, medium=row.medium,
                           now=now, pending=row)


def record_catch_up(db: Session, user: AppUser, contact: TrackedContact, *, occurred_on: date | None,
                    medium: str | None, now: datetime, pending: CatchUp | None = None) -> CatchUp:
    medium = _check_medium(medium)
    today = Relationship(contact).today(now)
    occurred_on = occurred_on or today
    if occurred_on > today:
        raise AppError(422, "future_date", "Catch-ups can't be in the future.")
    if occurred_on < today - timedelta(days=366):
        raise AppError(422, "too_old", "That's more than a year ago.")

    conn = _shared_connection(contact)
    affected: list[TrackedContact] = [contact]
    merged = False

    if conn is not None:
        # The other person may already have logged this same catch-up.
        other_row = db.scalar(
            select(CatchUp)
            .where(
                CatchUp.connection_id == conn.id,
                CatchUp.status == "confirmed",
                CatchUp.logged_by != user.id,
                CatchUp.confirmed_by.is_(None),
                CatchUp.occurred_on.between(occurred_on - timedelta(days=2),
                                            occurred_on + timedelta(days=2)),
                CatchUp.created_at >= now - MERGE_WINDOW,
            )
            .order_by(CatchUp.created_at.desc())
            .limit(1)
            .with_for_update()
        )
        first_shared = not db.scalar(
            select(exists().where(CatchUp.connection_id == conn.id, CatchUp.status == "confirmed"))
        )
        if other_row is not None:
            other_row.confirmed_by = user.id
            other_row.confirmed_at = now
            if pending is not None:
                db.delete(pending)
            row = other_row
            merged = True
        else:
            row = pending or CatchUp(id=uuid.uuid4(), tracked_contact_id=contact.id,
                                     logged_by=user.id, created_at=now)
            row.connection_id = conn.id
        affected = list(
            db.scalars(select(TrackedContact).where(TrackedContact.connection_id == conn.id))
        )
        if first_shared:
            track(db, "first_shared_catch_up", at=now, user_id=user.id, subject_id=conn.id)
    else:
        row = pending or CatchUp(id=uuid.uuid4(), tracked_contact_id=contact.id,
                                 logged_by=user.id, created_at=now)

    if not merged:
        row.occurred_on = occurred_on
        row.medium = medium
        row.status = "confirmed"
        row.confirmed_at = now
        if row not in db:
            db.add(row)

    for c in affected:
        if c.last_catch_up_on is None or c.last_catch_up_on < occurred_on:
            c.last_catch_up_on = occurred_on
        c.snoozed_until = None
        reset_engagement(c)
    db.flush()
    for c in affected:
        reschedule(c, now)
    track(db, "catch_up_confirmed", at=now, user_id=user.id, subject_id=contact.id,
          medium=medium, shared=conn is not None, merged=merged)
    return row


def history(db: Session, user: AppUser, contact: TrackedContact, limit: int = 20) -> list[CatchUp]:
    clauses = [CatchUp.tracked_contact_id == contact.id]
    if contact.connection_id:
        clauses.append(CatchUp.connection_id == contact.connection_id)
    return list(
        db.scalars(
            select(CatchUp)
            .where(or_(*clauses), CatchUp.status == "confirmed")
            .order_by(CatchUp.occurred_on.desc(), CatchUp.created_at.desc())
            .limit(limit)
        )
    )


def pending_for_user(db: Session, user: AppUser) -> list[CatchUp]:
    return list(
        db.scalars(
            select(CatchUp)
            .where(CatchUp.logged_by == user.id, CatchUp.status == "pending")
            .order_by(CatchUp.created_at)
        )
    )


def caught_up_count(db: Session, user: AppUser, since: date) -> int:
    """How many of the user's people they've caught up with since `since`: confirmed catch-ups
    they logged, plus ones either person logged in a shared connection."""
    return db.scalar(
        select(func.count(func.distinct(TrackedContact.id)))
        .join(CatchUp, or_(
            CatchUp.tracked_contact_id == TrackedContact.id,
            and_(TrackedContact.connection_id.is_not(None),
                 CatchUp.connection_id == TrackedContact.connection_id),
        ))
        .where(TrackedContact.owner_id == user.id, CatchUp.status == "confirmed",
               CatchUp.occurred_on >= since)
    ) or 0
