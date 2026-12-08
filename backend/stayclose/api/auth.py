from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import AppUser
from ..security import SESSION_COOKIE
from ..services import auth as auth_service
from .channels import push_channels_for_endpoint
from .deps import clear_session_cookie, current_user, get_now, set_session_cookie
from .presenters import iso, me_payload

router = APIRouter(prefix="/api/auth", tags=["auth"])


class MagicLinkIn(BaseModel):
    email: EmailStr
    next: str | None = None


class TokenIn(BaseModel):
    token: str


class PasskeyRegisterIn(BaseModel):
    challenge_id: uuid.UUID
    credential: dict[str, Any]
    name: str | None = None


class PasskeyLoginIn(BaseModel):
    challenge_id: uuid.UUID
    credential: dict[str, Any]


@router.post("/magic-link", status_code=202)
def request_magic_link(body: MagicLinkIn, db: Session = Depends(get_db),
                       now: datetime = Depends(get_now)) -> dict:
    auth_service.request_magic_link(db, email=str(body.email), now=now, next_path=body.next)
    db.commit()
    return {"ok": True}


@router.get("/magic-link/{token}")
def peek_magic_link(token: str, db: Session = Depends(get_db),
                    now: datetime = Depends(get_now)) -> dict:
    row = auth_service.peek_magic_link(db, token, now)
    if row is None:
        return {"valid": False}
    return {"valid": True, "email": row.email, "purpose": row.purpose}


@router.post("/magic-link/verify")
def verify_magic_link(body: TokenIn, response: Response, db: Session = Depends(get_db),
                      now: datetime = Depends(get_now)) -> dict:
    user, is_new, next_path = auth_service.verify_magic_link(db, body.token, now)
    token = auth_service.create_session(db, user, now)
    db.commit()
    set_session_cookie(response, token)
    return {"user": me_payload(db, user, now), "is_new": is_new, "next": next_path}


class LogoutIn(BaseModel):
    # This browser's push subscription, so a shared device stops receiving your reminders.
    push_endpoint: str | None = Field(default=None, max_length=1000)


@router.post("/logout")
def logout(request: Request, response: Response, body: LogoutIn | None = None,
           db: Session = Depends(get_db), now: datetime = Depends(get_now)) -> dict:
    token = request.cookies.get(SESSION_COOKIE)
    session = auth_service.find_session(db, token, now)
    if session is not None and body is not None and body.push_endpoint:
        for channel in push_channels_for_endpoint(db, body.push_endpoint):
            if channel.user_id == session.user_id:
                db.delete(channel)
    auth_service.revoke_session(db, token)
    db.commit()
    clear_session_cookie(response)
    return {"ok": True}


@router.post("/passkeys/register/options")
def passkey_register_options(user: AppUser = Depends(current_user), db: Session = Depends(get_db),
                             now: datetime = Depends(get_now)) -> dict:
    data = auth_service.passkey_registration_options(db, user, now)
    db.commit()
    return data


@router.post("/passkeys/register")
def passkey_register(body: PasskeyRegisterIn, user: AppUser = Depends(current_user),
                     db: Session = Depends(get_db), now: datetime = Depends(get_now)) -> dict:
    passkey = auth_service.passkey_register(db, user, challenge_id=body.challenge_id,
                                            credential=body.credential, name=body.name, now=now)
    db.commit()
    return {"id": str(passkey.id), "name": passkey.name}


@router.post("/passkeys/login/options")
def passkey_login_options(db: Session = Depends(get_db), now: datetime = Depends(get_now)) -> dict:
    data = auth_service.passkey_login_options(db, now)
    db.commit()
    return data


@router.post("/passkeys/login")
def passkey_login(body: PasskeyLoginIn, response: Response, db: Session = Depends(get_db),
                  now: datetime = Depends(get_now)) -> dict:
    user = auth_service.passkey_login(db, challenge_id=body.challenge_id,
                                      credential=body.credential, now=now)
    token = auth_service.create_session(db, user, now)
    db.commit()
    set_session_cookie(response, token)
    return {"user": me_payload(db, user, now)}


@router.get("/passkeys")
def list_passkeys(user: AppUser = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    return {"passkeys": [
        {"id": str(p.id), "name": p.name, "created_at": iso(p.created_at),
         "last_used_at": iso(p.last_used_at)}
        for p in auth_service.list_passkeys(db, user)
    ]}


@router.delete("/passkeys/{passkey_id}", status_code=204)
def delete_passkey(passkey_id: uuid.UUID, user: AppUser = Depends(current_user),
                   db: Session = Depends(get_db)) -> Response:
    auth_service.delete_passkey(db, user, passkey_id)
    db.commit()
    return Response(status_code=204)
