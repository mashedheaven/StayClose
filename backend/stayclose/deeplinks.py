"""One-tap "reach out" links. They open a conversation on the user's own device; StayClose never
sends anything to the friend and never learns whether a conversation happened.

Actions are ordered voice-first (Kumar & Epley 2021: voice builds stronger bonds than text and
is no more awkward than people expect).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import quote

_PHONE_STRIP = re.compile(r"[\s\-().]")
_E164 = re.compile(r"^\+[1-9]\d{6,14}$")
_TG_USER = re.compile(r"^[A-Za-z][A-Za-z0-9_]{4,31}$")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

PHONE_KINDS = {"whatsapp", "signal", "sms", "phone"}


class InvalidHandle(ValueError):
    pass


@dataclass(frozen=True)
class ReachAction:
    medium: str  # voice_note | call | video | text
    label: str
    url: str


def normalize_phone(raw: str) -> str:
    value = _PHONE_STRIP.sub("", raw.strip())
    if value.startswith("00"):
        value = "+" + value[2:]
    if not _E164.match(value):
        raise InvalidHandle("Use the full international number, like +65 9123 4567.")
    return value


def normalize_handle(kind: str, raw: str) -> str:
    raw = raw.strip()
    if kind in PHONE_KINDS:
        return normalize_phone(raw)
    if kind == "telegram":
        value = re.sub(r"^(https?://)?(t\.me/|telegram\.me/)", "", raw).lstrip("@")
        if not _TG_USER.match(value):
            raise InvalidHandle("Telegram links need a username (a phone-only contact can't be "
                                "opened reliably).")
        return value
    if kind == "facetime":
        if _EMAIL.match(raw):
            return raw.lower()
        return normalize_phone(raw)
    if kind == "email":
        if not _EMAIL.match(raw):
            raise InvalidHandle("That doesn't look like an email address.")
        return raw.lower()
    raise InvalidHandle(f"Unknown channel: {kind}")


def reach_actions(kind: str | None, handle: str | None) -> list[ReachAction]:
    if not kind or not handle:
        return []
    digits = handle.lstrip("+")
    if kind == "whatsapp":
        chat = f"https://wa.me/{digits}"
        return [
            ReachAction("voice_note", "Voice note", chat),
            ReachAction("call", "Call", f"tel:{handle}"),
            ReachAction("video", "Video call", chat),  # one tap away, at the top of the chat
            ReachAction("text", "Message on WhatsApp", chat),
        ]
    if kind == "telegram":
        chat = f"https://t.me/{handle}"
        return [
            ReachAction("voice_note", "Voice note", chat),
            ReachAction("text", "Message on Telegram", chat),
        ]
    if kind == "signal":
        chat = f"https://signal.me/#p/{handle}"
        return [
            ReachAction("voice_note", "Voice note", chat),
            ReachAction("text", "Message on Signal", chat),
        ]
    if kind == "sms":
        return [
            ReachAction("call", "Call", f"tel:{handle}"),
            ReachAction("text", "Send a text", f"sms:{handle}"),
        ]
    if kind == "phone":
        return [
            ReachAction("call", "Call", f"tel:{handle}"),
            ReachAction("text", "Send a text", f"sms:{handle}"),
        ]
    if kind == "facetime":
        target = quote(handle, safe="@+.")
        return [
            ReachAction("call", "FaceTime audio", f"facetime-audio:{target}"),
            ReachAction("video", "FaceTime video", f"facetime:{target}"),
        ]
    if kind == "email":
        return [ReachAction("text", "Write an email", f"mailto:{handle}")]
    return []


def web_safe(url: str) -> bool:
    """Telegram inline buttons only accept http(s) links."""
    return url.startswith("https://") or url.startswith("http://")
