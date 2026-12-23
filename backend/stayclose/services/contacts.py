"""Tracked contacts: the private, single-player core. A tracked contact never notifies the
person, and nothing about them is shared with anyone."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session, selectinload

from ..analytics import track
from ..cadence import LAYERS, default_cadence, last_caught_up_date
from ..config import get_settings
from ..crypto import contact_aad
from ..deeplinks import InvalidHandle, normalize_handle
from ..errors import AppError, not_found
from ..models import REACH_KINDS, AppUser, Connection, TrackedContact
from ..relationships import (
    NOT_THIS_WEEK,
    Relationship,
    lock_connections,
    reschedule,
    reset_engagement,
)
from ..text import clean_name
from .catchups import leave_entries_behind
from .users import cipher_for

NOTES_MAX = 2000
# "A little slower": one step along the rhythms the app offers.
SLOWER = {7: 14, 14: 30, 30: 60, 60: 90, 90: 180, 180: 365, 365: 730}


@dataclass
class ContactInput:
    display_name: str | None = None
    layer: int | None = None
    cadence_days: int | None = None
    reach_kind: str | None = None
    reach_handle: str | None = None
    notes: str | None = None
    last_caught_up: str | None = None  # recently | this_month | few_months | long_ago


def get_owned(db: Session, user: AppUser, contact_id: uuid.UUID, *, lock: bool = False) -> TrackedContact:
    """One of the user's people. Changes need `lock`, which also covers their connection."""
    mine = and_(TrackedContact.id == contact_id, TrackedContact.owner_id == user.id)
    stmt = (
        select(TrackedContact).where(mine)
        .options(selectinload(TrackedContact.connection).selectinload(Connection.members))
    )
    if lock:
        stmt = stmt.with_for_update(of=TrackedContact).execution_options(populate_existing=True)
    while True:
        connection_id = None
        if lock:
            connection_id = db.scalar(select(TrackedContact.connection_id).where(mine))
            lock_connections(db, [connection_id])
        contact = db.scalar(stmt)
        if contact is None:
            raise not_found("That person")
        if not lock or contact.connection_id == connection_id:
            return contact
        # They connected or parted while we waited. Nothing can change now that the contact is
        # locked, so going round once more settles it.


def list_owned(db: Session, user: AppUser) -> list[TrackedContact]:
    return list(
        db.scalars(
            select(TrackedContact)
            .where(TrackedContact.owner_id == user.id)
            .options(selectinload(TrackedContact.connection).selectinload(Connection.members))
            .order_by(TrackedContact.layer, func.lower(TrackedContact.display_name))
        )
    )


def _check_capacity(db: Session, user: AppUser) -> None:
    limit = get_settings().free_tier_contact_limit
    if not limit:
        return
    count = db.scalar(
        select(func.count()).select_from(TrackedContact).where(TrackedContact.owner_id == user.id)
    )
    if count is not None and count >= limit:
        raise AppError(
            409, "circle_full",
            f"Your circle holds up to {limit} people. That's about the size of the circle "
            "research says we can keep close, so it's a feature, not a bug.",
        )


def _check_name(name: str | None) -> str:
    value = clean_name(name or "")
    if not value:
        raise AppError(422, "name_required", "Add a name so you know who this is.")
    return value


def _apply_reach(user: AppUser, contact: TrackedContact, kind: str | None, handle: str | None) -> None:
    if not kind or not (handle or "").strip():
        contact.reach_kind = None
        contact.reach_handle_enc = None
        return
    if kind not in REACH_KINDS:
        raise AppError(422, "bad_reach_kind", "Pick how you usually reach them.")
    try:
        normalized = normalize_handle(kind, handle or "")
    except InvalidHandle as exc:
        raise AppError(422, "bad_handle", str(exc)) from exc
    contact.reach_kind = kind
    contact.reach_handle_enc = cipher_for(user).encrypt(normalized, contact_aad(contact.id, "reach_handle"))


def _apply_notes(user: AppUser, contact: TrackedContact, notes: str | None) -> None:
    value = (notes or "").strip()
    if len(value) > NOTES_MAX:
        raise AppError(422, "notes_too_long", "Notes are limited to 2,000 characters.")
    contact.private_notes_enc = cipher_for(user).encrypt(value or None, contact_aad(contact.id, "notes"))


def _check_layer(layer: int | None) -> int:
    if layer not in LAYERS:
        raise AppError(422, "bad_layer", "Pick how close you are.")
    return layer


def _check_cadence(days: int) -> int:
    if not 1 <= days <= 730:
        raise AppError(422, "bad_cadence", "Pick a rhythm between a day and two years.")
    return days


def create_contact(db: Session, user: AppUser, data: ContactInput, now: datetime) -> TrackedContact:
    _check_capacity(db, user)
    layer = _check_layer(data.layer)
    contact = TrackedContact(
        id=uuid.uuid4(),
        owner_id=user.id,
        display_name=_check_name(data.display_name),
        layer=layer,
        cadence_days=_check_cadence(data.cadence_days or default_cadence(layer)),
        created_at=now,
        updated_at=now,
    )
    contact.owner = user
    if data.last_caught_up is not None:
        if data.last_caught_up not in ("recently", "this_month", "few_months", "long_ago"):
            raise AppError(422, "bad_last_caught_up", "Pick when you last caught up.")
        today = Relationship(contact).today(now)
        contact.last_catch_up_on = last_caught_up_date(data.last_caught_up, today)
    _apply_reach(user, contact, data.reach_kind, data.reach_handle)
    _apply_notes(user, contact, data.notes)
    db.add(contact)
    db.flush()
    reschedule(contact, now)
    track(db, "contact_added", at=now, user_id=user.id, subject_id=contact.id, layer=layer)
    return contact


def update_contact(db: Session, user: AppUser, contact: TrackedContact, data: ContactInput,
                   fields: set[str], now: datetime) -> TrackedContact:
    from .connections import set_my_preferences  # local import: connections imports contacts

    if "display_name" in fields:
        contact.display_name = _check_name(data.display_name)
    if "layer" in fields:
        contact.layer = _check_layer(data.layer)
    if "reach_kind" in fields or "reach_handle" in fields:
        _apply_reach(user, contact, data.reach_kind, data.reach_handle)
    if "notes" in fields:
        _apply_notes(user, contact, data.notes)

    new_cadence = None
    if "cadence_days" in fields and data.cadence_days:
        new_cadence = _check_cadence(data.cadence_days)
    elif "layer" in fields and "cadence_days" not in fields:
        new_cadence = default_cadence(contact.layer)
    if new_cadence is not None and new_cadence != contact.cadence_days:
        contact.cadence_days = new_cadence
        reset_engagement(contact)
        rel = Relationship(contact)
        if rel.connection is not None and rel.taking_part:
            set_my_preferences(db, user, rel.connection, now, preferred_cadence_days=new_cadence)
    contact.updated_at = now
    db.flush()
    reschedule(contact, now)
    return contact


def delete_contact(db: Session, user: AppUser, contact: TrackedContact, now: datetime) -> None:
    from .connections import leave_connection

    rel = Relationship(contact)
    if rel.connection is not None and rel.taking_part:
        leave_connection(db, user, rel.connection, now, keep_private=False)
        return  # leave_connection removed the contact
    leave_entries_behind(db, contact)  # from a connection they left earlier, keeping the contact
    db.delete(contact)
    track(db, "contact_removed", at=now, user_id=user.id)


def snooze(db: Session, user: AppUser, contact: TrackedContact, now: datetime) -> TrackedContact:
    """"Not this week": no reason asked."""
    today = Relationship(contact).today(now)
    contact.snoozed_until = today + NOT_THIS_WEEK
    reset_engagement(contact)
    reschedule(contact, now)
    track(db, "not_this_week", at=now, user_id=user.id, subject_id=contact.id)
    return contact


def answer_slower(db: Session, user: AppUser, contact: TrackedContact, accept: bool,
                  now: datetime) -> TrackedContact:
    contact.slower_prompt_answered = True
    contact.suggest_slower = False
    if accept:
        # Step from what the reminders actually follow (in a shared connection that can be the
        # other person's slower rhythm), so "slower" is always slower than today.
        current = max(Relationship(contact).cadence(), contact.cadence_days)
        slower = SLOWER.get(current) or next((d for d in sorted(SLOWER.values()) if d > current), 730)
        update_contact(db, user, contact, ContactInput(cadence_days=slower), {"cadence_days"}, now)
    reschedule(contact, now)
    return contact


def decrypt_private(user: AppUser, contact: TrackedContact) -> tuple[str | None, str | None]:
    cipher = cipher_for(user)
    handle = cipher.decrypt(contact.reach_handle_enc, contact_aad(contact.id, "reach_handle"))
    notes = cipher.decrypt(contact.private_notes_enc, contact_aad(contact.id, "notes"))
    return handle, notes
