"""Handles Telegram updates (from the webhook, or `stayclose telegram-poll` in development)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..channels.telegram import answer_callback, send_message
from ..errors import AppError
from ..models import ActionToken, AppUser, ReminderChannel
from ..security import hash_token
from . import catchups as catchup_service
from . import contacts as contact_service

HELP = ("Hi! I send gentle StayClose reminders, at most once a day. "
        "Connect me from StayClose → Settings → Reminders. Send /stop to pause me here.")


def _channel_for_chat(db: Session, chat_id: int) -> ReminderChannel | None:
    return db.scalar(
        select(ReminderChannel).where(
            ReminderChannel.kind == "telegram",
            ReminderChannel.enabled.is_(True),
            ReminderChannel.address.contains({"chat_id": chat_id}),
        ).limit(1)
    )


def link_chat(db: Session, token: str, chat_id: int, username: str | None, now: datetime) -> bool:
    row = db.scalar(
        select(ActionToken).where(ActionToken.token_hash == hash_token(token),
                                  ActionToken.purpose == "telegram_link").with_for_update()
    )
    if row is None or row.consumed_at is not None or row.expires_at <= now or row.user_id is None:
        send_message(db, chat_id, "That link has expired. Open StayClose → Settings → Reminders "
                                  "and tap “Connect Telegram” again.")
        return False
    row.consumed_at = now
    # One chat, one account: replies from this chat must act on exactly one person's reminders.
    for other in db.scalars(select(ReminderChannel).where(
            ReminderChannel.kind == "telegram", ReminderChannel.user_id != row.user_id,
            ReminderChannel.address.contains({"chat_id": chat_id}))):
        db.delete(other)
    address = {"chat_id": chat_id, "username": username}
    existing = db.scalar(select(ReminderChannel).where(ReminderChannel.user_id == row.user_id,
                                                       ReminderChannel.kind == "telegram"))
    if existing:
        existing.address, existing.enabled, existing.verified_at = address, True, now
        existing.last_error = None
    else:
        db.add(ReminderChannel(user_id=row.user_id, kind="telegram", address=address,
                               label=f"@{username}" if username else "Telegram",
                               verified_at=now, priority=20, created_at=now))
    send_message(db, chat_id, "You're connected 🌱 Reminders will arrive here, at most once a "
                              "day. You can answer them right from this chat.")
    return True


def handle_update(db: Session, update: dict[str, Any], now: datetime) -> None:
    if "message" in update:
        message = update["message"]
        chat_id = message.get("chat", {}).get("id")
        if chat_id is None:
            return
        text = (message.get("text") or "").strip()
        if text.startswith("/start"):
            parts = text.split(maxsplit=1)
            if len(parts) == 2:
                link_chat(db, parts[1], chat_id, message.get("from", {}).get("username"), now)
            else:
                send_message(db, chat_id, HELP)
        elif text.startswith("/stop"):
            for channel in db.scalars(select(ReminderChannel).where(
                    ReminderChannel.kind == "telegram",
                    ReminderChannel.address.contains({"chat_id": chat_id}))):
                channel.enabled = False
            send_message(db, chat_id, "Okay, no more reminders here. You can switch them back on "
                                      "in StayClose whenever you like.")
        else:
            send_message(db, chat_id, HELP)
        return

    callback = update.get("callback_query")
    if not callback:
        return
    callback_id = callback.get("id", "")
    chat_id = callback.get("message", {}).get("chat", {}).get("id") or callback.get("from", {}).get("id")
    channel = _channel_for_chat(db, chat_id) if chat_id is not None else None
    if channel is None:
        answer_callback(callback_id, "This chat isn't connected to StayClose any more.")
        return
    user = db.get(AppUser, channel.user_id)
    if user is None or user.deleted_at is not None:
        answer_callback(callback_id, "This account isn't active.")
        return
    action, _, ident = (callback.get("data") or "").partition(":")
    try:
        target = uuid.UUID(ident)
        if action == "cu":
            contact = contact_service.get_owned(db, user, target, lock=True)
            pending = contact_service.pending_catch_up(db, user, contact)
            catchup_service.record_catch_up(db, user, contact, occurred_on=None,
                                            medium=pending.medium if pending else None,
                                            now=now, pending=pending)
            answer_callback(callback_id, f"Lovely! Logged your catch-up with {contact.display_name} 🌱")
        elif action == "nw":
            contact = contact_service.get_owned(db, user, target, lock=True)
            contact_service.snooze(db, user, contact, now)
            answer_callback(callback_id, "No problem. We'll check back next week.")
        elif action == "cf":
            catchup_service.confirm_pending(db, user, target, now)
            answer_callback(callback_id, "Lovely! Logged 🌱")
        elif action == "nf":
            catchup_service.dismiss_pending(db, user, target)
            answer_callback(callback_id, "Okay, no worries.")
        else:
            answer_callback(callback_id, "Sorry, I didn't understand that.")
    except (ValueError, AppError):
        answer_callback(callback_id, "That reminder is out of date. Open StayClose to see the latest.")
