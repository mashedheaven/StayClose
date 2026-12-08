"""Telegram bot channel: instant, free, with buttons that let people answer straight from the
reminder ("👍 We caught up", "Not this week")."""

from __future__ import annotations

import html
import json
import logging
from typing import Any

import httpx
from sqlalchemy.orm import Session

from ..config import get_settings
from ..deeplinks import web_safe
from ..models import OutboxMessage, ReminderChannel
from . import Digest, SendResult

log = logging.getLogger(__name__)
API = "https://api.telegram.org"


def call(method: str, payload: dict[str, Any], client: httpx.Client | None = None) -> httpx.Response:
    token = get_settings().telegram_bot_token
    owns = client is None
    client = client or httpx.Client(timeout=10)
    try:
        return client.post(f"{API}/bot{token}/{method}", json=payload)
    finally:
        if owns:
            client.close()


def send_message(db: Session, chat_id: int | str, text: str,
                 keyboard: list[list[dict[str, str]]] | None = None) -> SendResult:
    payload: dict[str, Any] = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "link_preview_options": {"is_disabled": True},
    }
    if keyboard:
        payload["reply_markup"] = {"inline_keyboard": keyboard}

    if not get_settings().telegram_bot_token:
        db.add(OutboxMessage(channel="telegram", recipient=str(chat_id), subject=None, body=text,
                             meta={"keyboard": keyboard or []}))
        log.info("TELEGRAM to=%s\n%s", chat_id, text)
        return SendResult(True)

    try:
        response = call("sendMessage", payload)
    except httpx.HTTPError as exc:
        return SendResult(False, error=f"telegram: {exc}"[:300])
    if response.status_code == 200:
        return SendResult(True)
    # 403: the user blocked the bot. 400 "chat not found": the chat is gone.
    permanent = response.status_code == 403 or "chat not found" in response.text
    return SendResult(False, error=f"telegram {response.status_code}: {response.text[:200]}",
                      permanent=permanent)


def _url_allowed(url: str) -> bool:
    # Telegram rejects localhost URLs in buttons.
    return web_safe(url) and "localhost" not in url and "127.0.0.1" not in url


def digest_keyboard(digest: Digest) -> list[list[dict[str, str]]]:
    rows: list[list[dict[str, str]]] = []
    for person in digest.people:
        first = next((a for a in person.actions if _url_allowed(a.url)), None)
        if first:
            label = "🎙 Voice note" if first.medium == "voice_note" else "💬 Message"
            rows.append([{"text": f"{label} · {person.name}", "url": first.url}])
        rows.append([
            {"text": f"👍 Caught up with {person.name}", "callback_data": f"cu:{person.contact_id}"},
            {"text": "Not this week", "callback_data": f"nw:{person.contact_id}"},
        ])
    for conf in digest.confirmations:
        rows.append([
            {"text": f"👍 Yes, with {conf.name}", "callback_data": f"cf:{conf.catch_up_id}"},
            {"text": "Not yet", "callback_data": f"nf:{conf.catch_up_id}"},
        ])
    if _url_allowed(digest.open_url):
        rows.append([{"text": "Open StayClose", "url": digest.open_url}])
    return rows


def render_digest(digest: Digest) -> str:
    esc = html.escape
    lines = [f"<b>{esc(digest.greeting)}</b>", ""]
    for person in digest.people:
        lines.append(f"• <b>{esc(person.name)}</b> might enjoy hearing from you this week.")
    if digest.more_count:
        lines.append(f"<i>+{digest.more_count} more in the app</i>")
    for conf in digest.confirmations:
        lines.append(f"Did you and {esc(conf.name)} catch up?")
    for name in digest.nudges_from:
        lines.append(f"{esc(name)} is thinking of you 💛")
    for person in digest.slower:
        lines.append(f"Want to make the rhythm with {esc(person.name)} a little slower? "
                     "You can change it in the app.")
    if digest.caught_up_line:
        lines.extend(["", esc(digest.caught_up_line)])
    if digest.reassurance:
        lines.extend(["", f"<i>{esc(digest.reassurance)}</i>"])
    return "\n".join(lines)


def send_digest(db: Session, channel: ReminderChannel, digest: Digest) -> SendResult:
    return send_message(db, channel.address["chat_id"], render_digest(digest),
                        digest_keyboard(digest))


def answer_callback(callback_id: str, text: str) -> None:
    if not get_settings().telegram_bot_token:
        return
    try:
        call("answerCallbackQuery", {"callback_query_id": callback_id, "text": text})
    except httpx.HTTPError:
        log.warning("answerCallbackQuery failed")


def deep_link(start_token: str) -> str | None:
    username = get_settings().telegram_bot_username
    return f"https://t.me/{username}?start={start_token}" if username else None


def debug_payload(digest: Digest) -> str:
    return json.dumps({"text": render_digest(digest), "keyboard": digest_keyboard(digest)})
