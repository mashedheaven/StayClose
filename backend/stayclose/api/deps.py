"""Shared FastAPI dependencies."""

from __future__ import annotations

import random
from datetime import datetime

from fastapi import Depends, Request, Response
from sqlalchemy.orm import Session

from ..clock import Clock
from ..config import get_settings
from ..db import get_db
from ..errors import AppError
from ..models import AppUser
from ..security import SESSION_COOKIE
from ..services.auth import extend_session, find_session


def get_clock(request: Request) -> Clock:
    return request.app.state.clock


def get_rng(request: Request) -> random.Random:
    return request.app.state.rng


def get_now(clock: Clock = Depends(get_clock)) -> datetime:
    return clock.now()


def optional_user(request: Request, response: Response, db: Session = Depends(get_db),
                  now: datetime = Depends(get_now)) -> AppUser | None:
    token = request.cookies.get(SESSION_COOKIE)
    session = find_session(db, token, now)
    if session is None:
        return None
    if extend_session(session, now):
        db.commit()  # nothing else has happened in this request yet
        assert token is not None
        set_session_cookie(response, token)
    return session.user


def current_user_any(user: AppUser | None = Depends(optional_user)) -> AppUser:
    """Signed in, possibly with a pending deletion (used by /me and /me/restore)."""
    if user is None:
        raise AppError(401, "not_signed_in", "Please sign in.")
    return user


def current_user(user: AppUser = Depends(current_user_any)) -> AppUser:
    if user.deleted_at is not None:
        raise AppError(403, "account_deleted",
                       "This account is scheduled for deletion. Restore it to keep using StayClose.")
    return user


def set_session_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=settings.session_days * 86400,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="lax",
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/")
