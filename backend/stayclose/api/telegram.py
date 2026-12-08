from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Body, Depends, Request
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..errors import AppError
from ..security import constant_time_equals
from ..services.telegram_bot import handle_update
from .deps import get_now

router = APIRouter(prefix="/telegram", tags=["telegram"])


@router.post("/webhook")
def webhook(request: Request, update: dict[str, Any] = Body(...), db: Session = Depends(get_db),
            now: datetime = Depends(get_now)) -> dict:
    expected = get_settings().telegram_webhook_secret
    supplied = request.headers.get("x-telegram-bot-api-secret-token", "")
    if not expected or not constant_time_equals(supplied, expected):
        raise AppError(403, "forbidden", "Bad webhook secret.")
    handle_update(db, update, now)
    db.commit()
    return {"ok": True}
