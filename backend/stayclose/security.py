"""Token helpers. Every bearer secret (session, magic link, invite) is random and stored only
as a SHA-256 hash, so a database leak does not leak usable tokens."""

from __future__ import annotations

import hashlib
import hmac
import secrets

SESSION_COOKIE = "sc_session"


def new_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def new_invite_token() -> str:
    """128 bits, URL-safe (22 characters)."""
    return secrets.token_urlsafe(16)


def hash_token(token: str) -> bytes:
    return hashlib.sha256(token.encode("utf-8")).digest()


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))
