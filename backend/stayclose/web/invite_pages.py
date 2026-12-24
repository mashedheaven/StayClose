"""The invite landing page, rendered on the server so WhatsApp and Telegram show a proper link
preview, and usable without installing anything: accept with just a name, an email link or a
passkey. Works without JavaScript; a tiny inline script only fills in the time zone."""

from __future__ import annotations

import secrets
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..api.deps import get_now, optional_user, set_session_cookie
from ..cadence import LAYERS, describe_cadence, layer_for_cadence
from ..config import get_settings
from ..db import get_db
from ..errors import AppError
from ..models import AppUser, Invite, TrackedContact
from ..relationships import Relationship
from ..security import SESSION_COOKIE, new_token
from ..services.auth import create_session, guest_session_token, request_magic_link, resolve_session
from ..services.connections import block_user
from ..services.invites import (
    accept_invite,
    contact_from_ended_connection,
    decline_invite,
    find_by_token,
    landing_state,
    mark_opened,
)
from ..services.users import create_user, validate_timezone
from ..text import clean_name

router = APIRouter(tags=["invite-pages"])
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))

NAMED_STATES = {"valid", "expired", "used", "own", "already_connected", "declined", "blocked",
                "email_sent"}


def _render(request: Request, context: dict[str, Any], status: int = 200) -> Response:
    nonce = secrets.token_urlsafe(16)
    context = {**context, "nonce": nonce, "base_url": get_settings().app_base_url}
    response = templates.TemplateResponse(request, "invite.html", context, status_code=status)
    response.headers["Content-Security-Policy"] = (
        f"default-src 'none'; style-src 'nonce-{nonce}'; script-src 'nonce-{nonce}'; "
        "font-src 'self'; img-src 'self' data:; form-action 'self'; base-uri 'none'; "
        "frame-ancestors 'none'"
    )
    # The token is in the URL, so it must never leak to other sites. Not "no-referrer": under that
    # policy browsers send `Origin: null` on the page's own form POSTs, which the CSRF check
    # (rightly) rejects. "same-origin" keeps the token in-house and the Origin header intact.
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Robots-Tag"] = "noindex"
    return response


def _context(db: Session, token: str, invite: Invite | None, viewer: AppUser | None, state: str,
             now: datetime, message: str | None = None) -> dict[str, Any]:
    inviter = invite.inviter.display_name if invite is not None and state in NAMED_STATES else None
    proposed = Relationship(invite.tracked_contact).cadence() if invite is not None else 30
    proposed_layer = layer_for_cadence(proposed)
    options = [
        {"days": layer.default_cadence_days if size != proposed_layer else proposed,
         "label": layer.label,
         "describe": describe_cadence(layer.default_cadence_days if size != proposed_layer else proposed),
         "selected": size == proposed_layer}
        for size, layer in LAYERS.items()
    ]
    link_options: list[TrackedContact] = []
    reconnecting = None
    if viewer is not None and state == "valid" and invite is not None:
        previous = contact_from_ended_connection(db, viewer, invite.inviter_id)
        if previous is not None:
            reconnecting = previous[0].display_name  # accepting carries this contact over
        else:
            link_options = list(db.scalars(
                select(TrackedContact).where(TrackedContact.owner_id == viewer.id,
                                             TrackedContact.connection_id.is_(None))
                .order_by(TrackedContact.display_name)
            ))
    contact_name = invite.tracked_contact.display_name if invite is not None and state == "own" else None
    return {
        "token": token,
        "state": state,
        "inviter": inviter,
        "inviter_first": inviter.split()[0] if inviter and inviter.strip() else inviter,
        "inviter_initials": initials(inviter or ""),
        "inviter_tone": avatar_tone(inviter or ""),
        "viewer": viewer,
        "viewer_initials": initials(viewer.display_name) if viewer else None,
        "viewer_tone": avatar_tone(viewer.display_name) if viewer else None,
        "rhythm": describe_cadence(proposed),
        "layer_label": LAYERS[proposed_layer].label,
        "options": options,
        "link_options": link_options,
        "reconnecting": reconnecting,
        "contact_name": contact_name,
        "visit": new_token(),
        "message": message,
        "og_title": f"{inviter} would like to stay close with you" if inviter and state == "valid"
                    else "An invite to StayClose",
        "og_description": "A gentle way to keep in touch with the people who matter. "
                          "No feeds, no streaks, no pressure.",
    }


def _usable(viewer: AppUser | None) -> AppUser | None:
    """An account waiting to be deleted can't accept, decline or block anything until it's
    restored; on invite pages it counts as signed out."""
    return viewer if viewer is not None and viewer.deleted_at is None else None


def initials(name: str) -> str:
    return "".join(word[0].upper() for word in name.split()[:2]) or "?"


def avatar_tone(name: str) -> int:
    """The same colour the app gives this name (`avatarTone` in frontend/src/lib/format.ts)."""
    value = 0
    for ch in name:
        value = (value * 31 + ord(ch)) & 0xFFFFFFFF
    return value % 6


def _rhythm(value: int) -> int:
    if not 1 <= value <= 730:
        raise AppError(422, "bad_cadence", "Pick how close you are.")
    return value


def _their_person(db: Session, invite: Invite | None, viewer: AppUser | None) -> str | None:
    """Where the invite led whoever accepted it, while they're still staying close."""
    if invite is None or viewer is None or invite.accepted_by != viewer.id or invite.connection_id is None:
        return None
    contact_id = db.scalar(select(TrackedContact.id).where(
        TrackedContact.owner_id == viewer.id, TrackedContact.connection_id == invite.connection_id))
    return f"/people/{contact_id}" if contact_id else None


def _already_in(db: Session, token: str, session_token: str | None, now: datetime) -> Response | None:
    """For someone who said yes and didn't hear back, so they tried again: they tapped twice, or
    the answer got lost on the way."""
    viewer = _usable(resolve_session(db, session_token, now))
    person = _their_person(db, find_by_token(db, token), viewer)
    if person is None or session_token is None:
        return None
    response = RedirectResponse(f"{person}?welcome=1", status_code=303)
    set_session_cookie(response, session_token)
    return response


@router.get("/i/{token}")
def invite_page(token: str, request: Request, db: Session = Depends(get_db),
                now: datetime = Depends(get_now),
                viewer: AppUser | None = Depends(optional_user)) -> Response:
    viewer = _usable(viewer)
    invite = find_by_token(db, token)
    if (person := _their_person(db, invite, viewer)) is not None:
        return RedirectResponse(person, status_code=303)
    state = landing_state(db, invite, viewer, now)
    if state == "valid" and invite is not None:
        mark_opened(db, invite, request.headers.get("user-agent"), now)
        db.commit()
    # Unknown and unavailable (inviter away, deleted or blocked) look identical, status included.
    status = 404 if state in ("invalid", "unavailable") else 200
    return _render(request, _context(db, token, invite, viewer, state, now), status)


@router.post("/i/{token}/accept")
def accept(token: str, request: Request, rhythm: int = Form(...), link_contact_id: str = Form(""),
           db: Session = Depends(get_db), now: datetime = Depends(get_now),
           viewer: AppUser | None = Depends(optional_user)) -> Response:
    viewer = _usable(viewer)
    if viewer is None:
        return RedirectResponse(f"/i/{token}", status_code=303)
    try:
        link_id = uuid.UUID(link_contact_id) if link_contact_id else None
        _, my_contact = accept_invite(db, token, viewer, now, preferred_cadence_days=_rhythm(rhythm),
                                      link_contact_id=link_id)
    except (AppError, ValueError) as exc:
        db.rollback()
        if (response := _already_in(db, token, request.cookies.get(SESSION_COOKIE), now)) is not None:
            return response
        invite = find_by_token(db, token)
        state = landing_state(db, invite, viewer, now)
        message = exc.message if isinstance(exc, AppError) else "Something didn't look right."
        return _render(request, _context(db, token, invite, viewer, state, now, message), 409)
    db.commit()
    return RedirectResponse(f"/people/{my_contact.id}?welcome=1", status_code=303)


@router.post("/i/{token}/guest")
def accept_as_guest(token: str, request: Request, name: str = Form(""), rhythm: int = Form(...),
                    tz: str = Form(""), visit: str = Form(""), db: Session = Depends(get_db),
                    now: datetime = Depends(get_now),
                    viewer: AppUser | None = Depends(optional_user)) -> Response:
    viewer = _usable(viewer)
    if viewer is not None:
        return accept(token, request, rhythm, "", db, now, viewer)
    session_token = guest_session_token(token, visit)
    if (response := _already_in(db, token, session_token, now)) is not None:
        return response
    invite = find_by_token(db, token)
    state = landing_state(db, invite, None, now)
    name = clean_name(name)
    if state != "valid":
        return _render(request, _context(db, token, invite, None, state, now), 409)
    if not name:
        return _render(request, _context(db, token, invite, None, state, now,
                                         "Add your name so they know it's you."), 422)
    try:
        timezone = validate_timezone(tz) if tz else None
    except AppError:
        timezone = None
    try:
        user = create_user(db, now=now, display_name=name, is_guest=True, timezone=timezone)
        _, my_contact = accept_invite(db, token, user, now, preferred_cadence_days=_rhythm(rhythm))
        create_session(db, user, now, session_token)
    except AppError as exc:
        db.rollback()
        if (response := _already_in(db, token, session_token, now)) is not None:
            return response
        return _render(request, _context(db, token, find_by_token(db, token), None,
                                         landing_state(db, find_by_token(db, token), None, now),
                                         now, exc.message), 409)
    db.commit()
    response = RedirectResponse(f"/people/{my_contact.id}?welcome=1", status_code=303)
    set_session_cookie(response, session_token)
    return response


@router.post("/i/{token}/email")
def email_link(token: str, request: Request, email: str = Form(""), db: Session = Depends(get_db),
               now: datetime = Depends(get_now)) -> Response:
    invite = find_by_token(db, token)
    state = landing_state(db, invite, None, now)
    if state != "valid":
        return _render(request, _context(db, token, invite, None, state, now), 409)
    try:
        address = validate_email(email, check_deliverability=False).normalized
    except EmailNotValidError:
        return _render(request, _context(db, token, invite, None, state, now,
                                         "That email address doesn't look right."), 422)
    request_magic_link(db, email=address, now=now, next_path=f"/i/{token}")
    db.commit()
    return _render(request, _context(db, token, invite, None, "email_sent", now))


@router.post("/i/{token}/decline")
def decline(token: str, request: Request, db: Session = Depends(get_db),
            now: datetime = Depends(get_now),
            viewer: AppUser | None = Depends(optional_user)) -> Response:
    viewer = _usable(viewer)
    invite = find_by_token(db, token)
    if invite is not None and invite.consumed_at is None:
        decline_invite(db, token, now)
        db.commit()
    return _render(request, _context(db, token, invite, viewer, "declined", now))


@router.post("/i/{token}/block")
def block(token: str, request: Request, db: Session = Depends(get_db),
          now: datetime = Depends(get_now),
          viewer: AppUser | None = Depends(optional_user)) -> Response:
    viewer = _usable(viewer)
    invite = find_by_token(db, token)
    if viewer is None or invite is None:
        return RedirectResponse(f"/i/{token}", status_code=303)
    if invite.inviter_id != viewer.id:
        block_user(db, viewer, invite.inviter_id, now)
        decline_invite(db, token, now)
        db.commit()
    return _render(request, _context(db, token, invite, viewer, "blocked", now))
