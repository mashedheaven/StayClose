"""Web push with VAPID.

The payload uses the Declarative Web Push format (Safari 18.4+ shows it without waking a service
worker). Other browsers deliver it to our service worker, which reads the same JSON.
On iOS this only works for Home Screen web apps; the onboarding coach screen explains that.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from pywebpush import WebPushException, webpush
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import OutboxMessage, ReminderChannel
from ..wording import join_names
from . import Digest, SendResult

log = logging.getLogger(__name__)


def declarative_payload(title: str, body: str, navigate: str) -> dict[str, Any]:
    return {
        "web_push": 8030,
        "notification": {
            "title": title,
            "body": body,
            "navigate": navigate,
            "silent": False,
            "lang": "en",
            "dir": "ltr",
        },
    }


def digest_payload(digest: Digest) -> dict[str, Any]:
    names = [p.name for p in digest.people]
    body = join_names(names) if len(names) > 1 else (digest.reassurance or "")
    if digest.more_count:
        body += f" (+{digest.more_count} more)"
    return declarative_payload(digest.title, body.strip() or digest.title, digest.open_url)


def push(db: Session, channel: ReminderChannel, payload: dict[str, Any]) -> SendResult:
    settings = get_settings()
    if not (settings.vapid_private_key and settings.vapid_public_key):
        db.add(OutboxMessage(channel="webpush", recipient=channel.label or "browser",
                             subject=payload["notification"]["title"],
                             body=payload["notification"]["body"], meta=payload))
        return SendResult(True)
    try:
        webpush(
            subscription_info=channel.address,
            data=json.dumps(payload),
            vapid_private_key=settings.vapid_private_key,
            vapid_claims={"sub": settings.vapid_subject},
            ttl=24 * 3600,
            timeout=10,
        )
    except WebPushException as exc:
        status = exc.response.status_code if exc.response is not None else None
        return SendResult(False, error=f"webpush {status}: {exc}"[:300],
                          permanent=status in (404, 410))
    return SendResult(True)


def send_digest(db: Session, channel: ReminderChannel, digest: Digest) -> SendResult:
    return push(db, channel, digest_payload(digest))
