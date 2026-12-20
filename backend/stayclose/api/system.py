"""Public config, the dev outbox, the scheduler tick endpoint and metrics."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..cadence import LAYERS
from ..clock import Clock
from ..config import get_settings
from ..db import get_db, session_factory
from ..errors import AppError
from ..metrics import compute_metrics
from ..models import OutboxMessage
from ..scheduler import tick
from ..security import constant_time_equals
from .deps import get_clock, get_now
from .presenters import iso

router = APIRouter(tags=["system"])


@router.get("/api/config")
def public_config() -> dict:
    settings = get_settings()
    return {
        "env": settings.env,
        "app_name": settings.app_name,
        "vapid_public_key": settings.vapid_public_key or None,
        "telegram_bot_username": settings.telegram_bot_username or None,
        "contact_limit": settings.free_tier_contact_limit,
        "deletion_grace_days": settings.deletion_grace_days,
        "dpo": {"name": settings.dpo_name, "email": settings.dpo_email},
        "layers": [{"size": layer.size, "label": layer.label, "description": layer.description,
                    "default_cadence_days": layer.default_cadence_days}
                   for layer in LAYERS.values()],
    }


@router.get("/api/dev/outbox")
def dev_outbox(db: Session = Depends(get_db)) -> dict:
    """Messages captured by the console backends. Development only."""
    if get_settings().env != "development":
        raise AppError(404, "not_found", "Not found.")
    rows = db.scalars(select(OutboxMessage).order_by(OutboxMessage.id.desc()).limit(25)).all()
    return {"messages": [
        {"id": m.id, "channel": m.channel, "to": m.recipient, "subject": m.subject, "body": m.body,
         "link": (m.meta or {}).get("link"), "at": iso(m.created_at)}
        for m in rows
    ]}


def _require_tasks_token(request: Request) -> None:
    expected = get_settings().tasks_token
    supplied = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
    if not expected or not constant_time_equals(supplied, expected):
        raise AppError(401, "unauthorized", "Missing or invalid task token.")


@router.post("/tasks/tick")
def run_tick(request: Request, clock: Clock = Depends(get_clock)) -> dict:
    """For a managed cron on serverless hosting. The worker process does the same thing."""
    _require_tasks_token(request)
    return tick(session_factory(), clock.now()).as_dict()


@router.get("/tasks/metrics")
def metrics(request: Request, db: Session = Depends(get_db), now: datetime = Depends(get_now),
            days: int = 30) -> dict:
    _require_tasks_token(request)
    return compute_metrics(db, now, days=days)
