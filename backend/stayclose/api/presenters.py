"""Turn domain objects into the JSON the SPA consumes. Visibility rules live here too: a friend
sees only what the other person shares, and nobody sees who paused."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..cadence import LAYERS, describe_cadence
from ..config import get_settings
from ..deeplinks import reach_actions
from ..models import AppUser, CatchUp, Invite, PasskeyCredential, TrackedContact
from ..relationships import Relationship
from ..scheduling import local_date, priority_key
from ..services import catchups as catchup_service
from ..services.connections import can_send_nudge, deliverable_nudges, still_shared
from ..services.contacts import decrypt_private, list_owned
from ..services.invites import InviteStatus, invite_status
from ..services.users import chosen_status, visible_status
from ..wording import REASSURANCE, caught_up_line, greeting


def iso(value: Any) -> Any:
    """ISO 8601 for the API. Instants are always given in UTC: the database hands timestamps back
    in its own session time zone, which differs between machines (and made output differ too)."""
    if isinstance(value, datetime) and value.tzinfo is not None:
        return value.astimezone(UTC).isoformat()
    return value.isoformat() if value is not None and hasattr(value, "isoformat") else value


def hhmm(value: Any) -> str | None:
    return value.strftime("%H:%M") if value is not None else None


def me_payload(db: Session, user: AppUser, now: datetime) -> dict[str, Any]:
    settings = get_settings()
    has_passkey = bool(db.scalar(select(func.count()).select_from(PasskeyCredential)
                                 .where(PasskeyCredential.user_id == user.id)))
    delete_after = (user.deleted_at + timedelta(days=settings.deletion_grace_days)
                    if user.deleted_at else None)
    return {
        "id": str(user.id),
        "display_name": user.display_name,
        "email": user.email,
        "is_guest": user.is_guest,
        "timezone": user.timezone,
        "digest": {"time": hhmm(user.digest_time), "frequency": user.digest_frequency,
                   "weekday": user.digest_weekday},
        "quiet_hours": {"start": hhmm(user.quiet_start), "end": hhmm(user.quiet_end)},
        "mode": user.presence,
        "onboarded": user.onboarded_at is not None,
        "has_passkey": has_passkey,
        "deletion_scheduled_for": iso(delete_after),
        "contact_limit": settings.free_tier_contact_limit,
    }


def status_payload(user: AppUser, now: datetime) -> dict[str, Any]:
    availability, life_update = chosen_status(user)
    seen_availability, seen_life = visible_status(user, now)
    pending = user.pending_status_at if user.pending_status_at and user.pending_status_at > now else None
    return {
        "availability": availability,
        "life_update": life_update,
        "friends_see": {"availability": seen_availability, "life_update": seen_life},
        "visible_to_friends_by": iso(pending),
        "mode": user.presence,
    }


def _invite_payload(status: InviteStatus) -> dict[str, Any]:
    return {"state": status.state, "expires_at": iso(status.expires_at),
            "can_invite_after": iso(status.can_invite_after)}


def person_summary(db: Session, user: AppUser, contact: TrackedContact, now: datetime, *,
                   pending: CatchUp | None = None) -> dict[str, Any]:
    rel = Relationship(contact)
    resting = rel.resting(now)
    handle, _ = decrypt_private(user, contact)
    friend_status = None
    friend_name = None
    if rel.linked and rel.other is not None:
        friend_name = rel.other.user.display_name
        if (rel.connection and rel.connection.state == "active" and rel.other.state != "left"
                and rel.other.share_status and rel.other.user.deleted_at is None):
            availability, life = visible_status(rel.other.user, now)
            friend_status = {"availability": availability, "life_update": life}
    cadence = rel.cadence()
    return {
        "id": str(contact.id),
        "display_name": contact.display_name,
        "layer": contact.layer,
        "layer_label": LAYERS[contact.layer].label,
        "cadence_days": cadence,
        "cadence_description": describe_cadence(cadence),
        "private_cadence_days": contact.cadence_days,
        "state": rel.display_state(now),
        "next_around": iso(rel.anchor(now)),
        "last_catch_up_on": iso(contact.last_catch_up_on),
        "resting": None if resting is None else {
            "label": resting.label_for_owner(rel.tz),
            # Only the owner's own pause end is ever sent: a friend's would say who paused.
            "until": iso(resting.own_until) if resting.by_owner else None,
            "by_me": resting.by_owner,
        },
        "reach": None if not contact.reach_kind else {
            "kind": contact.reach_kind,
            "handle": handle,
            "actions": [{"medium": a.medium, "label": a.label, "url": a.url}
                        for a in reach_actions(contact.reach_kind, handle)],
        },
        "shared": rel.linked,
        "connection_id": str(contact.connection_id) if contact.connection_id else None,
        "friend_name": friend_name,
        "friend_status": friend_status,
        "invite": _invite_payload(invite_status(db, contact, now)),
        "pending_catch_up_id": str(pending.id) if pending else None,
        "suggest_slower": contact.suggest_slower and not contact.slower_prompt_answered,
    }


def person_detail(db: Session, user: AppUser, contact: TrackedContact, now: datetime) -> dict[str, Any]:
    from ..services.contacts import pending_catch_up

    data = person_summary(db, user, contact, now, pending=pending_catch_up(db, user, contact))
    _, notes = decrypt_private(user, contact)
    data["notes"] = notes
    data["history"] = [
        {"id": str(c.id), "occurred_on": iso(c.occurred_on), "medium": c.medium,
         "shared": c.connection_id is not None,
         "logged_by_me": c.logged_by == user.id,
         "both_logged": c.confirmed_by is not None}
        for c in catchup_service.history(db, user, contact)
    ]
    rel = Relationship(contact)
    if rel.linked and rel.connection is not None and rel.me is not None:
        conn, me, other = rel.connection, rel.me, rel.other
        # Whether the other person left (or deleted their account) is never revealed: from this
        # side the connection stays theirs to manage, and simply rests, like an endless pause.
        shared_now = still_shared(conn, me, other)
        paused_by_me = me.state == "paused" and (me.paused_until is None or me.paused_until > now)
        data["connection"] = {
            "id": str(conn.id),
            "active": me.state != "left",
            "my_preferred_cadence_days": me.preferred_cadence_days,
            "shared_cadence_days": conn.shared_cadence_days,
            "effective_cadence_days": rel.cadence(),
            "allow_nudges": me.allow_nudges,
            "share_status": me.share_status,
            "paused_by_me": paused_by_me,
            "paused_until": iso(me.paused_until) if paused_by_me else None,
            "can_send_nudge": shared_now and can_send_nudge(conn, me, other, rel.cadence(), now),
            # Looks exactly like the other person switching "Thinking of you" off.
            "nudges_welcome": bool(shared_now and other is not None and other.allow_nudges),
            "goodbye_note": conn.goodbye_note if conn.goodbye_from not in (None, user.id) else None,
        }
    else:
        data["connection"] = None
    return data


def people_payload(db: Session, user: AppUser, now: datetime) -> list[dict[str, Any]]:
    contacts = list_owned(db, user)
    pending = {c.tracked_contact_id: c for c in catchup_service.pending_for_user(db, user)}
    return [person_summary(db, user, c, now, pending=pending.get(c.id)) for c in contacts]


def today_payload(db: Session, user: AppUser, now: datetime) -> dict[str, Any]:
    settings = get_settings()
    contacts = list_owned(db, user)
    pendings = catchup_service.pending_for_user(db, user)
    pending_by_contact = {p.tracked_contact_id: p for p in pendings}
    names = {c.id: c.display_name for c in contacts}

    due, upcoming = [], []
    for contact in contacts:
        rel = Relationship(contact)
        if rel.resting(now) is not None or contact.id in pending_by_contact:
            continue
        state = rel.display_state(now)
        if state == "due":
            due.append((priority_key(rel.anchor(now), rel.cadence(), contact.layer, rel.today(now)),
                        contact))
        else:
            upcoming.append((rel.anchor(now), contact))
    due.sort(key=lambda item: item[0])
    upcoming.sort(key=lambda item: item[0])
    limit = settings.max_people_per_digest

    today = local_date(now, ZoneInfo(user.timezone))
    caught_up = catchup_service.caught_up_count(db, user, today.replace(day=1))

    return {
        "greeting": greeting(user.display_name),
        "mode": user.presence,
        "people_count": len(contacts),
        "due": [person_summary(db, user, c, now) for _, c in due[:limit]],
        "more_due": max(0, len(due) - limit),
        "upcoming": [person_summary(db, user, c, now) for _, c in upcoming[:3]],
        "confirmations": [
            {"id": str(p.id), "contact_id": str(p.tracked_contact_id),
             "name": names.get(p.tracked_contact_id, "them"), "medium": p.medium,
             "occurred_on": iso(p.occurred_on)}
            for p in pendings if p.tracked_contact_id in names
        ],
        "nudges": [
            {"id": str(n.id), "from": label, "at": iso(n.created_at)}
            for n, label in deliverable_nudges(db, user, now)
        ],
        "slower": [{"id": str(c.id), "name": c.display_name} for c in contacts
                   if c.suggest_slower and not c.slower_prompt_answered],
        "caught_up_this_month": caught_up,
        "caught_up_line": caught_up_line(caught_up),
        "reassurance": REASSURANCE,
    }


def invite_created_payload(invite: Invite, url: str, text: str) -> dict[str, Any]:
    return {"id": str(invite.id), "url": url, "share_text": text, "expires_at": iso(invite.expires_at)}


def parse_uuid(value: str) -> uuid.UUID:
    from ..errors import not_found

    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise not_found() from exc
