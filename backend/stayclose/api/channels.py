"""Reminder channels: web push subscriptions, Telegram linking, email."""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timedelta
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..channels import email as email_channel
from ..channels import telegram as telegram_channel
from ..channels import webpush as webpush_channel
from ..config import get_settings
from ..db import get_db
from ..errors import AppError, not_found
from ..models import ActionToken, AppUser, ReminderChannel
from ..security import hash_token, new_token
from .deps import current_user, get_now
from .presenters import iso

router = APIRouter(prefix="/api/channels", tags=["channels"])

# Push endpoints are URLs our server will POST to, so only the browsers' own push services are
# accepted (otherwise a subscription could point the server at an internal or arbitrary address).
PUSH_HOSTS = {
    "fcm.googleapis.com",  # Chrome, Edge on Android, Samsung Internet, Opera, Brave
    "android.googleapis.com",  # older Chrome subscriptions
    "updates.push.services.mozilla.com",  # Firefox
    "web.push.apple.com",  # Safari
}
PUSH_HOST_SUFFIXES = (".notify.windows.com", ".push.apple.com", ".push.services.mozilla.com")
PRIMARY = 10
DEFAULT_PRIORITY = {"telegram": 20, "webpush": 30, "email": 50}


class PushKeys(BaseModel):
    p256dh: str = Field(max_length=200)
    auth: str = Field(max_length=100)


class PushSubscriptionIn(BaseModel):
    endpoint: str = Field(max_length=1000)
    keys: PushKeys
    expirationTime: float | None = None  # noqa: N815 (browser field name)


class WebPushIn(BaseModel):
    subscription: PushSubscriptionIn
    label: str | None = Field(default=None, max_length=60)


class ChannelUpdate(BaseModel):
    enabled: bool | None = None
    primary: bool | None = None


def endpoint_hash(endpoint: str) -> str:
    """Lets a browser recognise its own push subscription without the server echoing the
    endpoint (a capability URL) back."""
    return hashlib.sha256(endpoint.encode("utf-8")).hexdigest()[:32]


def _payload(channel: ReminderChannel, first_id: uuid.UUID | None) -> dict:
    endpoint = channel.address.get("endpoint") if channel.kind == "webpush" else None
    return {
        "id": str(channel.id),
        "kind": channel.kind,
        "label": channel.label,
        "enabled": channel.enabled,
        "verified": channel.verified_at is not None,
        "primary": channel.id == first_id,
        "last_error": channel.last_error,
        "created_at": iso(channel.created_at),
        "endpoint_hash": endpoint_hash(endpoint) if endpoint else None,
    }


def _channels(db: Session, user: AppUser) -> list[ReminderChannel]:
    return list(db.scalars(select(ReminderChannel).where(ReminderChannel.user_id == user.id)
                           .order_by(ReminderChannel.priority, ReminderChannel.created_at)))


def _list(db: Session, user: AppUser) -> dict:
    channels = _channels(db, user)
    usable = [c for c in channels if c.enabled and c.verified_at is not None]
    first = usable[0].id if usable else None
    return {"channels": [_payload(c, first) for c in channels]}


def _owned(db: Session, user: AppUser, channel_id: uuid.UUID) -> ReminderChannel:
    channel = db.get(ReminderChannel, channel_id)
    if channel is None or channel.user_id != user.id:
        raise not_found("That channel")
    return channel


def _check_push_endpoint(endpoint: str) -> None:
    try:
        parsed = urlparse(endpoint)
        host, port = (parsed.hostname or "").lower(), parsed.port
    except ValueError:  # not a URL at all
        parsed, host, port = None, "", None
    known = host in PUSH_HOSTS or host.endswith(PUSH_HOST_SUFFIXES)
    if parsed is None or parsed.scheme != "https" or port not in (None, 443) or not known:
        raise AppError(422, "bad_push_endpoint", "That push subscription isn't from a known push service.")


def push_channels_for_endpoint(db: Session, endpoint: str) -> list[ReminderChannel]:
    return list(db.scalars(select(ReminderChannel).where(
        ReminderChannel.kind == "webpush", ReminderChannel.address["endpoint"].astext == endpoint)))


@router.get("")
def list_channels(user: AppUser = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    return _list(db, user)


@router.post("/webpush", status_code=201)
def add_webpush(body: WebPushIn, user: AppUser = Depends(current_user),
                db: Session = Depends(get_db), now: datetime = Depends(get_now)) -> dict:
    _check_push_endpoint(body.subscription.endpoint)
    address = body.subscription.model_dump()
    existing = None
    for channel in push_channels_for_endpoint(db, address["endpoint"]):
        if channel.user_id == user.id:
            existing = channel
        else:
            # One browser, one account: on a shared device, whoever turned notifications on last
            # gets them, and nobody keeps receiving someone else's reminders.
            db.delete(channel)
    if existing:
        existing.address = address
        existing.enabled = True
        existing.verified_at = now
        existing.last_error = None
    else:
        db.add(ReminderChannel(user_id=user.id, kind="webpush", address=address,
                               label=body.label or "This device", verified_at=now,
                               priority=DEFAULT_PRIORITY["webpush"], created_at=now))
    db.commit()
    return _list(db, user)


@router.post("/telegram/link")
def link_telegram(user: AppUser = Depends(current_user), db: Session = Depends(get_db),
                  now: datetime = Depends(get_now)) -> dict:
    token = new_token(24)
    db.add(ActionToken(purpose="telegram_link", user_id=user.id, token_hash=hash_token(token),
                       created_at=now, expires_at=now + timedelta(minutes=30)))
    db.commit()
    return {
        "url": telegram_channel.deep_link(token),
        "start_token": token,
        "bot_username": get_settings().telegram_bot_username or None,
    }


@router.patch("/{channel_id}")
def update_channel(channel_id: uuid.UUID, body: ChannelUpdate, user: AppUser = Depends(current_user),
                   db: Session = Depends(get_db)) -> dict:
    channel = _owned(db, user, channel_id)
    if body.enabled is not None:
        channel.enabled = body.enabled
    if body.primary:
        for other in _channels(db, user):
            if other.id != channel.id and other.priority <= PRIMARY:
                other.priority = DEFAULT_PRIORITY.get(other.kind, 100)
        channel.priority = PRIMARY
        channel.enabled = True
    db.commit()
    return _list(db, user)


@router.delete("/{channel_id}", status_code=204)
def delete_channel(channel_id: uuid.UUID, user: AppUser = Depends(current_user),
                   db: Session = Depends(get_db)) -> Response:
    db.delete(_owned(db, user, channel_id))
    db.commit()
    return Response(status_code=204)


@router.post("/{channel_id}/test")
def test_channel(channel_id: uuid.UUID, user: AppUser = Depends(current_user),
                 db: Session = Depends(get_db)) -> dict:
    channel = _owned(db, user, channel_id)
    title = "StayClose reminders are on 🌱"
    body = "This is how a gentle nudge will look. At most one message a day, never a red badge."
    url = f"{get_settings().app_base_url}/today"
    if channel.kind == "email":
        result = email_channel.send_email(db, to=channel.address["email"], subject=title,
                                          text=f"{body}\n\n{url}", meta={"kind": "test"})
    elif channel.kind == "telegram":
        result = telegram_channel.send_message(db, channel.address["chat_id"], f"<b>{title}</b>\n{body}")
    else:
        result = webpush_channel.push(db, channel, webpush_channel.declarative_payload(title, body, url))
    channel.last_error = None if result.ok else result.error
    if result.permanent:
        channel.enabled = False
    db.commit()
    if not result.ok:
        raise AppError(502, "send_failed", "That didn't go through. The channel may need reconnecting.")
    return {"ok": True}
