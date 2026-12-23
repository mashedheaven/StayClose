from __future__ import annotations

import json
import random
from datetime import datetime, time
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from ..db import get_db
from ..errors import AppError
from ..models import AppUser
from ..scheduling import local_date
from ..services import auth as auth_service
from ..services import connections as connection_service
from ..services import privacy as privacy_service
from ..services import users as user_service
from ..text import clean_name
from .deps import clear_session_cookie, current_user, current_user_any, get_now, get_rng
from .presenters import iso, me_payload, status_payload

router = APIRouter(prefix="/api/me", tags=["me"])


class MeUpdate(BaseModel):
    display_name: str | None = Field(default=None, max_length=80)
    timezone: str | None = None
    digest_time: time | None = None
    digest_frequency: str | None = None
    digest_weekday: int | None = Field(default=None, ge=0, le=6)
    quiet_start: time | None = None
    quiet_end: time | None = None
    onboarded: bool | None = None


class EmailIn(BaseModel):
    email: EmailStr


class StatusIn(BaseModel):
    availability: str
    life_update: str | None = None


class ModeIn(BaseModel):
    mode: str


@router.get("")
def get_me(user: AppUser = Depends(current_user_any), db: Session = Depends(get_db),
           now: datetime = Depends(get_now)) -> dict:
    return me_payload(db, user, now)


@router.patch("")
def update_me(body: MeUpdate, user: AppUser = Depends(current_user), db: Session = Depends(get_db),
              now: datetime = Depends(get_now)) -> dict:
    fields = body.model_fields_set
    if "display_name" in fields and body.display_name is not None:
        name = clean_name(body.display_name)
        if not name:
            raise AppError(422, "name_required", "Add the name your friends know you by.")
        user.display_name = name
    if "timezone" in fields and body.timezone:
        user.timezone = user_service.validate_timezone(body.timezone)
    if "digest_time" in fields and body.digest_time is not None:
        user.digest_time = body.digest_time.replace(second=0, microsecond=0, tzinfo=None)
    if "digest_frequency" in fields and body.digest_frequency is not None:
        if body.digest_frequency not in ("daily", "weekly"):
            raise AppError(422, "bad_frequency", "Choose daily or weekly.")
        user.digest_frequency = body.digest_frequency
    if "digest_weekday" in fields and body.digest_weekday is not None:
        user.digest_weekday = body.digest_weekday
    if "quiet_start" in fields:
        user.quiet_start = body.quiet_start.replace(tzinfo=None) if body.quiet_start else None
    if "quiet_end" in fields:
        user.quiet_end = body.quiet_end.replace(tzinfo=None) if body.quiet_end else None
    if body.onboarded and user.onboarded_at is None:
        user.onboarded_at = now
    db.flush()
    if fields & {"timezone", "digest_time", "digest_frequency", "digest_weekday",
                 "quiet_start", "quiet_end"}:
        user_service.reschedule_user_and_friends(db, user, now)
    db.commit()
    return me_payload(db, user, now)


@router.post("/email", status_code=202)
def add_email(body: EmailIn, user: AppUser = Depends(current_user), db: Session = Depends(get_db),
              now: datetime = Depends(get_now)) -> dict:
    auth_service.request_magic_link(db, email=str(body.email), now=now, next_path="/settings",
                                    purpose="verify_email", user=user)
    db.commit()
    return {"ok": True}


@router.get("/status")
def get_status(user: AppUser = Depends(current_user), now: datetime = Depends(get_now)) -> dict:
    return status_payload(user, now)


@router.put("/status")
def put_status(body: StatusIn, user: AppUser = Depends(current_user), db: Session = Depends(get_db),
               now: datetime = Depends(get_now), rng: random.Random = Depends(get_rng)) -> dict:
    user_service.set_status(db, user, availability=body.availability, life_update=body.life_update,
                            now=now, rng=rng)
    db.commit()
    return status_payload(user, now)


@router.put("/mode")
def put_mode(body: ModeIn, user: AppUser = Depends(current_user), db: Session = Depends(get_db),
             now: datetime = Depends(get_now)) -> dict:
    user_service.set_presence(db, user, body.mode, now)
    db.commit()
    return status_payload(user, now)


@router.get("/status-history")
def get_status_history(user: AppUser = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    return {"events": [
        {"field": e.field, "from": e.old_value, "to": e.new_value, "at": iso(e.at),
         "visible_to_friends_from": iso(e.effective_at)}
        for e in user_service.status_history(db, user)
    ]}


@router.get("/export")
def export(user: AppUser = Depends(current_user), db: Session = Depends(get_db),
           now: datetime = Depends(get_now)) -> Response:
    data = privacy_service.export_user_data(db, user, now)
    today = local_date(now, ZoneInfo(user.timezone))
    return Response(
        content=json.dumps(data, indent=2, ensure_ascii=False),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="stayclose-export-{today:%Y%m%d}.json"',
                 "Cache-Control": "no-store"},
    )


@router.delete("")
def delete_account(response: Response, user: AppUser = Depends(current_user),
                   db: Session = Depends(get_db), now: datetime = Depends(get_now)) -> dict:
    delete_after = privacy_service.request_deletion(db, user, now)
    db.commit()
    clear_session_cookie(response)
    return {"delete_after": iso(delete_after)}


@router.post("/restore")
def restore(user: AppUser = Depends(current_user_any), db: Session = Depends(get_db),
            now: datetime = Depends(get_now)) -> dict:
    privacy_service.restore_account(db, user, now)
    db.commit()
    return me_payload(db, user, now)


@router.post("/reset-connections")
def reset_connections(user: AppUser = Depends(current_user), db: Session = Depends(get_db),
                      now: datetime = Depends(get_now)) -> dict:
    count = connection_service.reset_everything(db, user, now)
    db.commit()
    return {"left": count}
