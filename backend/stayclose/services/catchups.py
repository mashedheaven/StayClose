"""Catch-ups. StayClose never sees the conversation, so it combines signals honestly:

1. a tap on a reach-out button logs a *pending* catch-up (an intention, not a fact);
2. a later "Did you and Alex catch up? 👍 / Not yet" confirms or discards it. There's one open
   question per person, about the latest tap;
3. in a mutual connection either person's confirmation counts, and two logs within 48 hours are
   merged into one catch-up.

Taps and confirmed catch-ups are reported separately; taps are never counted as catch-ups.

A shared log is both people's confirmed entries, joined by `connection_id`. Each entry sits on the
contact of whoever logged it. When one person leaves, the log must go on looking the same to the
other, so entries keep their `connection_id`, and move across if their own contact is deleted.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

from sqlalchemy import and_, exists, func, or_, select, update
from sqlalchemy.orm import Session, aliased

from ..analytics import track
from ..errors import AppError, not_found
from ..models import MEDIUMS, AppUser, CatchUp, Connection, TrackedContact
from ..relationships import NOT_THIS_WEEK, Relationship, reschedule, reset_engagement

MERGE_WINDOW = timedelta(hours=48)
MERGE_DAYS = timedelta(days=2)


def _check_medium(medium: str | None) -> str | None:
    if medium is not None and medium not in MEDIUMS:
        raise AppError(422, "bad_medium", "Unknown way of catching up.")
    return medium


def log_reach_out(db: Session, user: AppUser, contact: TrackedContact, medium: str | None,
                  now: datetime) -> CatchUp:
    medium = _check_medium(medium)
    today = Relationship(contact).today(now)
    reset_engagement(contact)
    track(db, "reach_out_tap", at=now, user_id=user.id, subject_id=contact.id, medium=medium)

    latest, *older = pending_for_contact(db, contact) or [None]
    for question in older:
        db.delete(question)
    if latest is None:
        latest = CatchUp(id=uuid.uuid4(), tracked_contact_id=contact.id, status="pending",
                         logged_by=user.id)
        db.add(latest)
    elif latest.occurred_on == today:
        medium = medium or latest.medium
    # A tap is private until it's confirmed, so it isn't part of a shared log yet.
    latest.occurred_on, latest.medium, latest.created_at = today, medium, now
    return latest


def _open_question(db: Session, user: AppUser, catch_up_id: uuid.UUID) -> tuple[CatchUp, TrackedContact]:
    from .contacts import get_owned

    mine = (
        select(CatchUp)
        .where(CatchUp.id == catch_up_id, CatchUp.logged_by == user.id, CatchUp.status == "pending")
        .execution_options(populate_existing=True)
    )
    row = db.scalar(mine)
    if row is not None:
        contact = get_owned(db, user, row.tracked_contact_id, lock=True)
        # It may have been answered in another tab while we waited for the lock.
        row = db.scalar(mine)
        if row is not None:
            return row, contact
    raise not_found("That catch-up")


def dismiss_pending(db: Session, user: AppUser, catch_up_id: uuid.UUID) -> None:
    row, contact = _open_question(db, user, catch_up_id)
    for question in pending_for_contact(db, contact):
        if question.occurred_on <= row.occurred_on:
            db.delete(question)


def confirm_pending(db: Session, user: AppUser, catch_up_id: uuid.UUID, now: datetime) -> CatchUp:
    row, contact = _open_question(db, user, catch_up_id)
    # Someone who has flown west since they tapped can have a question dated tomorrow.
    occurred_on = min(row.occurred_on, Relationship(contact).today(now))
    return record_catch_up(db, user, contact, occurred_on=occurred_on, medium=row.medium, now=now)


def record_catch_up(db: Session, user: AppUser, contact: TrackedContact, *, occurred_on: date | None,
                    medium: str | None, now: datetime) -> CatchUp:
    """Log a catch-up. The contact must be locked (`get_owned(..., lock=True)`)."""
    medium = _check_medium(medium)
    today = Relationship(contact).today(now)
    occurred_on = occurred_on or today
    if occurred_on > today:
        raise AppError(422, "future_date", "Catch-ups can't be in the future.")
    if occurred_on < today - timedelta(days=366):
        raise AppError(422, "too_old", "That's more than a year ago.")

    # This answers "Did you and Alex catch up?", unless they tapped again after the day it's about.
    answered = [question for question in pending_for_contact(db, contact)
                if occurred_on == today or question.occurred_on <= occurred_on]
    if medium is None and answered:
        medium = answered[0].medium

    rel = Relationship(contact)
    conn = rel.connection if rel.taking_part else None
    row = _logged_already(db, user, contact, conn, occurred_on, medium, now)
    if row is not None:
        row.medium = row.medium or medium
        for question in answered:
            db.delete(question)
        return row

    affected = [contact]
    shared_now = conn is not None and conn.state == "active"  # for the funnel, not for the user
    theirs = None
    if conn is not None:
        affected = list(db.scalars(
            select(TrackedContact).where(TrackedContact.connection_id == conn.id)))
        if shared_now and not db.scalar(
            select(exists().where(CatchUp.connection_id == conn.id, CatchUp.status == "confirmed"))
        ):
            track(db, "first_shared_catch_up", at=now, user_id=user.id, subject_id=conn.id)
        theirs = _their_entry(db, user, conn, occurred_on, now)

    if theirs is not None:
        row = theirs
        row.confirmed_by = user.id
    else:
        row = answered.pop(0) if answered else CatchUp(
            id=uuid.uuid4(), tracked_contact_id=contact.id, logged_by=user.id, created_at=now)
        row.connection_id = conn.id if conn else None
        row.occurred_on, row.medium, row.status = occurred_on, medium, "confirmed"
        db.add(row)
    row.confirmed_at = now
    for question in answered:
        db.delete(question)

    for c in affected:
        if c.last_catch_up_on is None or c.last_catch_up_on < occurred_on:
            c.last_catch_up_on = occurred_on
        # Catching up ends "Not this week", but only if it happened since.
        if c.snoozed_until is not None and occurred_on >= c.snoozed_until - NOT_THIS_WEEK:
            c.snoozed_until = None
        reset_engagement(c)
    db.flush()
    for c in affected:
        reschedule(c, now)
    track(db, "catch_up_confirmed", at=now, user_id=user.id, subject_id=contact.id,
          medium=medium, shared=shared_now, merged=theirs is not None)
    return row


def _logged_already(db: Session, user: AppUser, contact: TrackedContact, conn: Connection | None,
                    occurred_on: date, medium: str | None, now: datetime) -> CatchUp | None:
    """The entry this one would repeat: "Caught up" pressed twice (the button stays in the Telegram
    chat), or one tap that Telegram delivered twice."""
    mine = and_(CatchUp.tracked_contact_id == contact.id, CatchUp.logged_by == user.id,
                CatchUp.occurred_on == occurred_on)
    if conn is not None:
        # The first press may have joined the other person's entry, which keeps the day they gave.
        joined = and_(
            CatchUp.connection_id == conn.id, CatchUp.confirmed_by == user.id,
            CatchUp.occurred_on.between(occurred_on - MERGE_DAYS, occurred_on + MERGE_DAYS),
            or_(CatchUp.occurred_on == occurred_on, CatchUp.confirmed_at >= now - timedelta(hours=1)),
        )
        mine = or_(mine, joined)
    stmt = select(CatchUp).where(mine, CatchUp.status == "confirmed")
    if medium is not None:
        stmt = stmt.where(or_(CatchUp.medium.is_(None), CatchUp.medium == medium))
    return db.scalar(stmt.order_by(CatchUp.confirmed_at.desc()).limit(1))


def _their_entry(db: Session, user: AppUser, conn: Connection, occurred_on: date,
                 now: datetime) -> CatchUp | None:
    """The same catch-up, if the other person has just logged it."""
    return db.scalar(
        select(CatchUp)
        .where(
            CatchUp.connection_id == conn.id, CatchUp.status == "confirmed",
            CatchUp.logged_by != user.id, CatchUp.confirmed_by.is_(None),
            CatchUp.occurred_on.between(occurred_on - MERGE_DAYS, occurred_on + MERGE_DAYS),
            # Not `created_at`: an entry that began as a tap was created days before it was logged.
            CatchUp.confirmed_at >= now - MERGE_WINDOW,
        )
        .order_by(func.abs(CatchUp.occurred_on - occurred_on), CatchUp.confirmed_at.desc())
        .limit(1)
    )


# --- Reading ----------------------------------------------------------------------------------


def in_shared_log(contact: TrackedContact, row: CatchUp) -> bool:
    """Whether the contact's owner still shares this entry. After they leave, their entries stay in
    the log the other person sees, but anything that happens to them there is no longer theirs."""
    return row.connection_id is not None and row.connection_id == contact.connection_id


def history(db: Session, contact: TrackedContact, limit: int | None = 20) -> list[CatchUp]:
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


def pending_for_contact(db: Session, contact: TrackedContact) -> list[CatchUp]:
    """Latest first. Only taps from before there was one question per person can add up to more."""
    return list(
        db.scalars(
            select(CatchUp)
            .where(CatchUp.tracked_contact_id == contact.id, CatchUp.status == "pending")
            .order_by(CatchUp.created_at.desc())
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


# --- When a shared log ends for someone -------------------------------------------------------


def keep_entries(db: Session, contact: TrackedContact, *, theirs_too: bool = False) -> None:
    """The contact is about to leave its shared log. What its owner logged stays with them as a
    private record, entries both people logged included. What only the other person logged stays
    with that person, unless `theirs_too`."""
    owner_id = contact.owner_id
    for row in db.scalars(select(CatchUp).where(
            CatchUp.connection_id == contact.connection_id, CatchUp.status == "confirmed",
            CatchUp.logged_by != owner_id)).all():
        both = row.confirmed_by == owner_id
        if both or theirs_too:
            db.add(CatchUp(id=uuid.uuid4(), tracked_contact_id=contact.id, status="confirmed",
                           logged_by=owner_id if both else row.logged_by,
                           occurred_on=row.occurred_on, medium=row.medium,
                           created_at=row.created_at, confirmed_at=row.confirmed_at))
        if row.tracked_contact_id == contact.id:  # moved here when the other contact was deleted
            db.delete(row)


def leave_entries_behind(db: Session, contact: TrackedContact) -> None:
    """The contact is about to be deleted, and its catch-ups with it. The ones the other person can
    see move to their side, or they would vanish from that history."""
    theirs = aliased(TrackedContact)
    db.execute(
        update(CatchUp)
        .where(CatchUp.tracked_contact_id == contact.id, CatchUp.status == "confirmed",
               CatchUp.connection_id == theirs.connection_id, theirs.id != contact.id)
        .values(tracked_contact_id=theirs.id),
        execution_options={"synchronize_session": False},
    )
