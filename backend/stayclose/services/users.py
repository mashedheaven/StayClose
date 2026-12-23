"""Accounts, visible status and private presence."""

from __future__ import annotations

import random
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..analytics import track
from ..config import get_settings
from ..crypto import UserCipher, get_crypto
from ..errors import AppError
from ..models import AppUser, ConnectionMember, ReminderChannel, StatusEvent, TrackedContact
from ..relationships import lock_connections_of, reschedule
from ..text import clean_name, one_line

AVAILABILITY = ("open", "slow")
PRESENCE = ("active", "quiet", "away")
LIFE_UPDATE_MAX = 140


def normalize_email(email: str) -> str:
    return email.strip().lower()


def validate_timezone(name: str) -> str:
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError) as exc:  # OSError: a folder, like "America"
        raise AppError(422, "bad_timezone", "That time zone isn't recognised.") from exc
    return name


def create_user(
    db: Session,
    *,
    now: datetime,
    display_name: str,
    email: str | None = None,
    is_guest: bool = False,
    timezone: str | None = None,
) -> AppUser:
    user = AppUser(
        display_name=clean_name(display_name) or "Friend",
        email=normalize_email(email) if email else None,
        is_guest=is_guest,
        timezone=validate_timezone(timezone) if timezone else "Asia/Singapore",
        data_key_enc=get_crypto().new_wrapped_data_key(),
        created_at=now,
    )
    db.add(user)
    db.flush()
    if user.email:
        add_email_channel(db, user, now)
    track(db, "user_created", at=now, user_id=user.id, guest=is_guest)
    return user


def add_email_channel(db: Session, user: AppUser, now: datetime) -> None:
    assert user.email
    existing = db.scalars(
        select(ReminderChannel).where(
            ReminderChannel.user_id == user.id, ReminderChannel.kind == "email"
        )
    ).all()
    for channel in existing:
        channel.address = {"email": user.email}
        channel.verified_at = now
    if not existing:
        db.add(
            ReminderChannel(
                user_id=user.id,
                kind="email",
                address={"email": user.email},
                label=user.email,
                verified_at=now,
                priority=50,
                created_at=now,
            )
        )


def cipher_for(user: AppUser) -> UserCipher:
    return get_crypto().for_key(user.data_key_enc)


# --- Visible status ---------------------------------------------------------------------------


def visible_status(user: AppUser, now: datetime) -> tuple[str, str | None]:
    """What friends see right now (a pending change becomes visible only once its delay passes)."""
    if user.pending_status_at is not None and user.pending_status_at <= now:
        return user.pending_availability or user.availability, user.pending_life_update
    return user.availability, user.life_update


def chosen_status(user: AppUser) -> tuple[str, str | None]:
    """What the user picked, including a change that friends can't see yet."""
    if user.pending_status_at is not None:
        return user.pending_availability or user.availability, user.pending_life_update
    return user.availability, user.life_update


def apply_pending_status(user: AppUser, now: datetime) -> bool:
    if user.pending_status_at is None or user.pending_status_at > now:
        return False
    user.availability = user.pending_availability or user.availability
    user.life_update = user.pending_life_update
    user.pending_availability = None
    user.pending_life_update = None
    user.pending_status_at = None
    return True


def set_status(
    db: Session,
    user: AppUser,
    *,
    availability: str,
    life_update: str | None,
    now: datetime,
    rng: random.Random,
) -> datetime | None:
    """Schedule a visible status change after a random delay of up to 24 hours.

    Returns when friends will see it, or None if nothing changed.
    """
    if availability not in AVAILABILITY:
        raise AppError(422, "bad_availability", "Status must be 'open' or 'slow'.")
    life_update = one_line(life_update or "") or None
    if life_update and len(life_update) > LIFE_UPDATE_MAX:
        raise AppError(422, "life_update_too_long", "Keep the life update to one short line.")

    apply_pending_status(user, now)
    if (availability, life_update) == (user.availability, user.life_update):
        user.pending_availability = user.pending_life_update = user.pending_status_at = None
        return None

    max_seconds = get_settings().status_delay_max_hours * 3600
    effective = now + timedelta(seconds=rng.uniform(0, max_seconds))
    for field, old, new in (
        ("availability", user.availability, availability),
        ("life_update", user.life_update, life_update),
    ):
        if old != new:
            db.add(
                StatusEvent(
                    user_id=user.id, field=field, old_value=old, new_value=new, at=now,
                    effective_at=effective,
                )
            )
    user.pending_availability = availability
    user.pending_life_update = life_update
    user.pending_status_at = effective
    return effective


# --- Private presence -------------------------------------------------------------------------


def set_presence(db: Session, user: AppUser, presence: str, now: datetime) -> None:
    """active | quiet (no reminders for you, friends aren't nudged about you) |
    away (everything rests; nobody can accept your invites)."""
    if presence not in PRESENCE:
        raise AppError(422, "bad_presence", "Mode must be active, quiet or away.")
    if presence == user.presence:
        return
    db.add(
        StatusEvent(
            user_id=user.id, field="presence", old_value=user.presence, new_value=presence,
            at=now, effective_at=now,
        )
    )
    user.presence = presence
    db.flush()
    reschedule_user_and_friends(db, user, now)


def reschedule_user_and_friends(db: Session, user: AppUser, now: datetime) -> None:
    """Recompute cursors for the user's own contacts and for friends' contacts of the user."""
    lock_connections_of(db, user)
    own = db.scalars(select(TrackedContact).where(TrackedContact.owner_id == user.id)).all()
    friend_contacts = db.scalars(
        select(TrackedContact)
        .join(ConnectionMember, ConnectionMember.connection_id == TrackedContact.connection_id)
        .where(ConnectionMember.user_id == user.id, TrackedContact.owner_id != user.id)
    ).all()
    for contact in [*own, *friend_contacts]:
        reschedule(contact, now)


def status_history(db: Session, user: AppUser, limit: int = 50) -> list[StatusEvent]:
    return list(
        db.scalars(
            select(StatusEvent)
            .where(StatusEvent.user_id == user.id)
            .order_by(StatusEvent.at.desc(), StatusEvent.id.desc())
            .limit(limit)
        )
    )
