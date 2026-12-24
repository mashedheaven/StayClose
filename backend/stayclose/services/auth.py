"""Sign-in: email magic links, passkeys (WebAuthn) and cookie sessions.

* Magic links are single-use, expire after 15 minutes, and are redeemed with a POST from the
  page the link opens (email scanners that pre-fetch links can't burn them).
* Requesting a link always "succeeds", so the endpoint can't be used to find out who has an
  account.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    AuthenticatorTransport,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from ..channels.email import magic_link_email, send_email
from ..config import get_settings
from ..errors import AppError, not_found
from ..models import ActionToken, AppUser, PasskeyCredential, UserSession, WebauthnChallenge
from ..security import hash_token, new_token
from .users import add_email_channel, create_user, normalize_email

CHALLENGE_TTL = timedelta(minutes=5)


def safe_next_path(path: str | None) -> str | None:
    """Only same-site relative paths, to rule out open redirects. No white space either: browsers
    drop tabs and line breaks from an address, so "/<tab>/evil.example" is "//evil.example"."""
    if not path or not re.fullmatch(r"/(?!/)[^\\\s]*", path):
        return None
    return path[:300]


# --- Magic links ------------------------------------------------------------------------------


def request_magic_link(
    db: Session, *, email: str, now: datetime, next_path: str | None = None,
    purpose: str = "login", user: AppUser | None = None,
) -> None:
    settings = get_settings()
    email = normalize_email(email)
    recent = db.scalar(
        select(func.count()).select_from(ActionToken).where(
            ActionToken.email == email, ActionToken.created_at > now - timedelta(hours=1)
        )
    )
    if recent and recent >= settings.magic_links_per_hour:
        return  # quietly drop; the response is identical either way

    token = new_token()
    db.add(
        ActionToken(
            purpose=purpose,
            email=email,
            user_id=user.id if user else None,
            token_hash=hash_token(token),
            next_path=safe_next_path(next_path),
            created_at=now,
            expires_at=now + timedelta(minutes=settings.magic_link_minutes),
        )
    )
    link = f"{settings.app_base_url}/auth/verify?token={token}"
    subject, text, html_body = magic_link_email(link, settings.magic_link_minutes, purpose)
    send_email(db, to=email, subject=subject, text=text, html_body=html_body,
               meta={"kind": "magic_link", "link": link})


def _valid_token(db: Session, token: str, now: datetime, *, lock: bool = False) -> ActionToken | None:
    stmt = select(ActionToken).where(
        ActionToken.token_hash == hash_token(token),
        ActionToken.purpose.in_(("login", "verify_email")),
    )
    if lock:
        stmt = stmt.with_for_update()
    row = db.scalar(stmt)
    if row is None or row.consumed_at is not None or row.expires_at <= now:
        return None
    return row


def peek_magic_link(db: Session, token: str, now: datetime) -> ActionToken | None:
    return _valid_token(db, token, now)


def verify_magic_link(db: Session, token: str, now: datetime) -> tuple[AppUser, bool, str | None]:
    """Consume a link. Returns (user, is_new_account, next_path)."""
    row = _valid_token(db, token, now, lock=True)
    if row is None:
        raise AppError(400, "link_invalid",
                       "This sign-in link has expired or was already used. Ask for a new one.")
    row.consumed_at = now
    assert row.email
    # Someone new may open two links at the same moment, and only one of them can create the account.
    db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(f"email:{row.email}", 0))))
    existing = db.scalar(select(AppUser).where(AppUser.email == row.email))

    if row.purpose == "verify_email":
        user = db.get(AppUser, row.user_id)
        if user is None:
            raise AppError(400, "link_invalid", "This link is no longer valid.")
        if existing is not None and existing.id != user.id:
            raise AppError(409, "email_taken", "That email already belongs to another account.")
        user.email = row.email
        user.is_guest = False
        add_email_channel(db, user, now)
        return user, False, row.next_path

    if existing is not None:
        return existing, False, row.next_path
    user = create_user(db, now=now, display_name=row.email.split("@")[0], email=row.email)
    return user, True, row.next_path


# --- Sessions ---------------------------------------------------------------------------------


def guest_session_token(invite_token: str, visit: str) -> str:
    """The session for whoever says yes on one copy of an invite page (`visit` is a random value in
    its form). A guest account has no other way in, so the same copy always leads to the same
    session: a second tap, or trying again after the answer got lost, finds the account the first
    one made. The page doesn't give the session away, because working it out takes our key."""
    if not visit:
        return new_token()
    seed = f"stayclose:guest-session:v1:{invite_token}:{visit}"
    mac = hmac.new(get_settings().master_key_bytes(), seed.encode("utf-8"), hashlib.sha256)
    return base64.urlsafe_b64encode(mac.digest()).decode("ascii").rstrip("=")


def create_session(db: Session, user: AppUser, now: datetime, token: str | None = None) -> str:
    token = token or new_token()
    db.add(
        UserSession(
            user_id=user.id,
            token_hash=hash_token(token),
            created_at=now,
            expires_at=now + timedelta(days=get_settings().session_days),
        )
    )
    return token


def find_session(db: Session, token: str | None, now: datetime) -> UserSession | None:
    if not token:
        return None
    return db.scalar(
        select(UserSession).where(
            UserSession.token_hash == hash_token(token), UserSession.expires_at > now
        )
    )


def resolve_session(db: Session, token: str | None, now: datetime) -> AppUser | None:
    session = find_session(db, token, now)
    return session.user if session else None


def extend_session(session: UserSession, now: datetime) -> bool:
    """Sliding expiry: StayClose is opened a few times a month, so any use pushes the expiry
    out again (at most once a week, to keep writes rare). Returns True if it was extended."""
    days = get_settings().session_days
    if session.expires_at - now < timedelta(days=days - 7):
        session.expires_at = now + timedelta(days=days)
        return True
    return False


def revoke_session(db: Session, token: str | None) -> None:
    if token:
        session = db.scalar(select(UserSession).where(UserSession.token_hash == hash_token(token)))
        if session:
            db.delete(session)


def revoke_all_sessions(db: Session, user: AppUser) -> None:
    for session in db.scalars(select(UserSession).where(UserSession.user_id == user.id)):
        db.delete(session)


# --- Passkeys ---------------------------------------------------------------------------------


def _store_challenge(db: Session, challenge: bytes, purpose: str, user: AppUser | None,
                     now: datetime) -> uuid.UUID:
    row = WebauthnChallenge(challenge=challenge, purpose=purpose,
                            user_id=user.id if user else None, created_at=now,
                            expires_at=now + CHALLENGE_TTL)
    db.add(row)
    db.flush()
    return row.id


def _consume_challenge(db: Session, challenge_id: uuid.UUID, purpose: str, now: datetime,
                       user: AppUser | None = None) -> WebauthnChallenge:
    row = db.scalar(
        select(WebauthnChallenge).where(WebauthnChallenge.id == challenge_id).with_for_update()
    )
    if (
        row is None
        or row.purpose != purpose
        or row.consumed_at is not None
        or row.expires_at <= now
        or (user is not None and row.user_id != user.id)
    ):
        raise AppError(400, "challenge_invalid", "That passkey request expired. Please try again.")
    row.consumed_at = now
    return row


def _transports(values: list[str]) -> list[AuthenticatorTransport]:
    out = []
    for value in values or []:
        try:
            out.append(AuthenticatorTransport(value))
        except ValueError:
            continue
    return out


def passkey_registration_options(db: Session, user: AppUser, now: datetime) -> dict[str, Any]:
    settings = get_settings()
    existing = db.scalars(select(PasskeyCredential).where(PasskeyCredential.user_id == user.id))
    options = generate_registration_options(
        rp_id=settings.rp_id,
        rp_name=settings.webauthn_rp_name,
        user_id=user.id.bytes,
        user_name=user.email or user.display_name,
        user_display_name=user.display_name,
        exclude_credentials=[
            PublicKeyCredentialDescriptor(id=c.credential_id, transports=_transports(c.transports))
            for c in existing
        ],
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.REQUIRED,
            user_verification=UserVerificationRequirement.PREFERRED,
        ),
    )
    challenge_id = _store_challenge(db, options.challenge, "register", user, now)
    return {"challenge_id": str(challenge_id), "options": json.loads(options_to_json(options))}


def passkey_register(db: Session, user: AppUser, *, challenge_id: uuid.UUID,
                     credential: dict[str, Any], name: str | None, now: datetime) -> PasskeyCredential:
    settings = get_settings()
    challenge = _consume_challenge(db, challenge_id, "register", now, user)
    try:
        verified = verify_registration_response(
            credential=credential,
            expected_challenge=challenge.challenge,
            expected_rp_id=settings.rp_id,
            expected_origin=settings.app_origin,
        )
    except Exception as exc:
        raise AppError(400, "passkey_failed", "That passkey couldn't be verified.") from exc
    if db.scalar(select(PasskeyCredential).where(
            PasskeyCredential.credential_id == verified.credential_id)):
        raise AppError(409, "passkey_exists", "That passkey is already registered.")
    passkey = PasskeyCredential(
        user_id=user.id,
        credential_id=verified.credential_id,
        public_key=verified.credential_public_key,
        sign_count=verified.sign_count,
        transports=list(credential.get("response", {}).get("transports") or []),
        name=(name or "Passkey").strip()[:60] or "Passkey",
        created_at=now,
    )
    db.add(passkey)
    user.is_guest = False
    return passkey


def passkey_login_options(db: Session, now: datetime) -> dict[str, Any]:
    settings = get_settings()
    options = generate_authentication_options(
        rp_id=settings.rp_id, user_verification=UserVerificationRequirement.PREFERRED
    )
    challenge_id = _store_challenge(db, options.challenge, "login", None, now)
    return {"challenge_id": str(challenge_id), "options": json.loads(options_to_json(options))}


def passkey_login(db: Session, *, challenge_id: uuid.UUID, credential: dict[str, Any],
                  now: datetime) -> AppUser:
    settings = get_settings()
    challenge = _consume_challenge(db, challenge_id, "login", now)
    try:
        raw_id = base64url_to_bytes(credential.get("rawId") or credential["id"])
    except Exception as exc:
        raise AppError(400, "passkey_failed", "That passkey couldn't be verified.") from exc
    passkey = db.scalar(select(PasskeyCredential).where(PasskeyCredential.credential_id == raw_id))
    if passkey is None:
        raise AppError(400, "passkey_unknown", "That passkey isn't registered with StayClose.")
    try:
        verified = verify_authentication_response(
            credential=credential,
            expected_challenge=challenge.challenge,
            expected_rp_id=settings.rp_id,
            expected_origin=settings.app_origin,
            credential_public_key=passkey.public_key,
            credential_current_sign_count=passkey.sign_count,
        )
    except Exception as exc:
        raise AppError(400, "passkey_failed", "That passkey couldn't be verified.") from exc
    user_handle = credential.get("response", {}).get("userHandle")
    if user_handle and base64url_to_bytes(user_handle) != passkey.user_id.bytes:
        raise AppError(400, "passkey_failed", "That passkey couldn't be verified.")
    passkey.sign_count = verified.new_sign_count
    passkey.last_used_at = now
    user = db.get(AppUser, passkey.user_id)
    if user is None:
        raise not_found("Account")
    return user


def list_passkeys(db: Session, user: AppUser) -> list[PasskeyCredential]:
    return list(db.scalars(select(PasskeyCredential).where(PasskeyCredential.user_id == user.id)
                           .order_by(PasskeyCredential.created_at)))


def delete_passkey(db: Session, user: AppUser, passkey_id: uuid.UUID) -> None:
    passkey = db.get(PasskeyCredential, passkey_id)
    if passkey is None or passkey.user_id != user.id:
        raise not_found("Passkey")
    others = db.scalar(select(func.count()).select_from(PasskeyCredential).where(
        PasskeyCredential.user_id == user.id, PasskeyCredential.id != passkey.id)) or 0
    if user.email is None and others == 0:
        raise AppError(409, "last_sign_in_method",
                       "This passkey is the only way back into your account. Add an email or "
                       "another passkey first.")
    db.delete(passkey)
