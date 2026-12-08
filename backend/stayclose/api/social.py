"""Today, catch-up confirmations, connections, signals and blocks."""

from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..db import get_db
from ..errors import AppError
from ..models import AppUser
from ..services import catchups as catchup_service
from ..services import connections as connection_service
from .deps import current_user, get_now
from .presenters import iso, today_payload

router = APIRouter(prefix="/api", tags=["social"])
MAX_PAUSE_DAYS = 730


class ConnectionUpdate(BaseModel):
    preferred_cadence_days: int | None = None
    allow_nudges: bool | None = None
    share_status: bool | None = None


class PauseIn(BaseModel):
    # Reminders rest through this local date. Omit to rest until you resume.
    until: date | None = None


class LeaveIn(BaseModel):
    keep_private: bool = True
    goodbye_note: str | None = Field(default=None, max_length=280)


@router.get("/today")
def today(user: AppUser = Depends(current_user), db: Session = Depends(get_db),
          now: datetime = Depends(get_now)) -> dict:
    return today_payload(db, user, now)


@router.post("/catch-ups/{catch_up_id}/confirm")
def confirm(catch_up_id: uuid.UUID, user: AppUser = Depends(current_user),
            db: Session = Depends(get_db), now: datetime = Depends(get_now)) -> dict:
    catchup_service.confirm_pending(db, user, catch_up_id, now)
    db.commit()
    return today_payload(db, user, now)


@router.post("/catch-ups/{catch_up_id}/dismiss")
def dismiss(catch_up_id: uuid.UUID, user: AppUser = Depends(current_user),
            db: Session = Depends(get_db), now: datetime = Depends(get_now)) -> dict:
    catchup_service.dismiss_pending(db, user, catch_up_id)
    db.commit()
    return today_payload(db, user, now)


@router.patch("/connections/{connection_id}")
def update_connection(connection_id: uuid.UUID, body: ConnectionUpdate,
                      user: AppUser = Depends(current_user), db: Session = Depends(get_db),
                      now: datetime = Depends(get_now)) -> dict:
    conn = connection_service.get_connection(db, user, connection_id)
    connection_service.set_my_preferences(db, user, conn, now, **body.model_dump(exclude_unset=True))
    db.commit()
    return {"ok": True}


@router.post("/connections/{connection_id}/pause")
def pause(connection_id: uuid.UUID, body: PauseIn, user: AppUser = Depends(current_user),
          db: Session = Depends(get_db), now: datetime = Depends(get_now)) -> dict:
    conn = connection_service.get_connection(db, user, connection_id)
    until = None
    if body.until is not None:
        tz = ZoneInfo(user.timezone)
        if body.until > now.astimezone(tz).date() + timedelta(days=MAX_PAUSE_DAYS):
            raise AppError(422, "bad_pause",
                           "Pick a date within the next two years, or rest until you resume.")
        until = datetime.combine(body.until + timedelta(days=1), time(0), tzinfo=tz)
    connection_service.pause(db, user, conn, until, now)
    db.commit()
    return {"ok": True, "paused_until": iso(until)}


@router.post("/connections/{connection_id}/resume")
def resume(connection_id: uuid.UUID, user: AppUser = Depends(current_user),
           db: Session = Depends(get_db), now: datetime = Depends(get_now)) -> dict:
    conn = connection_service.get_connection(db, user, connection_id)
    connection_service.resume(db, user, conn, now)
    db.commit()
    return {"ok": True}


@router.post("/connections/{connection_id}/leave")
def leave(connection_id: uuid.UUID, body: LeaveIn, user: AppUser = Depends(current_user),
          db: Session = Depends(get_db), now: datetime = Depends(get_now)) -> dict:
    conn = connection_service.get_connection(db, user, connection_id)
    connection_service.leave_connection(db, user, conn, now, keep_private=body.keep_private,
                                        goodbye_note=body.goodbye_note)
    db.commit()
    return {"ok": True}


@router.post("/connections/{connection_id}/block")
def block(connection_id: uuid.UUID, user: AppUser = Depends(current_user),
          db: Session = Depends(get_db), now: datetime = Depends(get_now)) -> dict:
    conn = connection_service.get_connection(db, user, connection_id)
    connection_service.block(db, user, conn, now)
    db.commit()
    return {"ok": True}


@router.post("/connections/{connection_id}/thinking-of-you", status_code=201)
def thinking_of_you(connection_id: uuid.UUID, user: AppUser = Depends(current_user),
                    db: Session = Depends(get_db), now: datetime = Depends(get_now)) -> dict:
    conn = connection_service.get_connection(db, user, connection_id)
    connection_service.send_nudge(db, user, conn, now)
    db.commit()
    return {"ok": True}


@router.post("/nudges/{nudge_id}/seen")
def nudge_seen(nudge_id: uuid.UUID, user: AppUser = Depends(current_user),
               db: Session = Depends(get_db), now: datetime = Depends(get_now)) -> dict:
    connection_service.mark_nudge_seen(db, user, nudge_id, now)
    db.commit()
    return {"ok": True}


@router.get("/blocks")
def list_blocks(user: AppUser = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    return {"blocked": [
        {"user_id": str(b.blocked_id), "name": u.display_name, "since": iso(b.created_at)}
        for b, u in connection_service.list_blocked(db, user)
    ]}


@router.delete("/blocks/{user_id}", status_code=204)
def unblock(user_id: uuid.UUID, user: AppUser = Depends(current_user),
            db: Session = Depends(get_db)) -> Response:
    connection_service.unblock(db, user, user_id)
    db.commit()
    return Response(status_code=204)
