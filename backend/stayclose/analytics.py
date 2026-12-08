"""Funnel instrumentation: invite sent -> opened -> accepted -> first shared catch-up.

Events carry ids only, never names, handles or message text.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from .models import AnalyticsEvent

# Link-preview crawlers fetch invite pages too; they must not count as "opened".
_BOT_UA = re.compile(
    r"whatsapp|facebookexternalhit|facebot|telegrambot|twitterbot|slackbot|discordbot|"
    r"linkedinbot|skypeuripreview|applebot|googlebot|bingbot|embedly|crawler|spider|\bbot\b",
    re.IGNORECASE,
)


def is_link_preview_bot(user_agent: str | None) -> bool:
    return bool(user_agent) and bool(_BOT_UA.search(user_agent or ""))


def track(
    db: Session,
    name: str,
    *,
    at: datetime,
    user_id: uuid.UUID | None = None,
    subject_id: uuid.UUID | None = None,
    **props: Any,
) -> None:
    db.add(AnalyticsEvent(name=name, user_id=user_id, subject_id=subject_id, at=at, props=props))
