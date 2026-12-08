"""Product metrics, measured honestly.

* North star: the share of active (non-resting) relationships with at least one *confirmed*
  catch-up within their own rhythm window.
* Reach-out taps are reported separately and never counted as catch-ups.
* The invite funnel (sent -> opened -> accepted -> first shared catch-up) is the cold-start
  experiment. Working targets from the research doc (assumptions, not benchmarks): at least 30%
  of invites accepted and at least 20% of new users inviting someone in their first month.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from .models import AnalyticsEvent, AppUser, CatchUp, Connection, TrackedContact
from .relationships import Relationship
from .scheduling import local_date

ACCEPTANCE_TARGET = 0.30
INVITER_TARGET = 0.20


def _ratio(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 3) if denominator else None


def north_star(db: Session, now: datetime) -> dict:
    contacts = db.scalars(
        select(TrackedContact)
        .join(AppUser, AppUser.id == TrackedContact.owner_id)
        .where(AppUser.deleted_at.is_(None))
        .options(selectinload(TrackedContact.connection).selectinload(Connection.members))
    ).all()
    own_last = dict(db.execute(
        select(CatchUp.tracked_contact_id, func.max(CatchUp.occurred_on))
        .where(CatchUp.status == "confirmed").group_by(CatchUp.tracked_contact_id)
    ).all())
    shared_last = dict(db.execute(
        select(CatchUp.connection_id, func.max(CatchUp.occurred_on))
        .where(CatchUp.status == "confirmed", CatchUp.connection_id.is_not(None))
        .group_by(CatchUp.connection_id)
    ).all())
    active = within = 0
    for contact in contacts:
        rel = Relationship(contact)
        if rel.resting(now) is not None:
            continue
        active += 1
        dates = [d for d in (own_last.get(contact.id), shared_last.get(contact.connection_id)) if d]
        if not dates:
            continue
        today = local_date(now, ZoneInfo(contact.owner.timezone))
        if max(dates) >= today - timedelta(days=rel.cadence()):
            within += 1
    return {"active_relationships": active, "caught_up_within_rhythm": within,
            "share": _ratio(within, active)}


def compute_metrics(db: Session, now: datetime, days: int = 30) -> dict:
    since = now - timedelta(days=days)
    counts = dict(db.execute(
        select(AnalyticsEvent.name, func.count()).where(AnalyticsEvent.at >= since)
        .group_by(AnalyticsEvent.name)
    ).all())
    sent = counts.get("invite_sent", 0)
    opened = counts.get("invite_opened", 0)
    accepted = counts.get("invite_accepted", 0)
    first = counts.get("first_shared_catch_up", 0)

    new_users = db.scalars(select(AppUser.id).where(AppUser.created_at >= since,
                                                    AppUser.is_guest.is_(False))).all()
    inviters = 0
    if new_users:
        inviters = db.scalar(
            select(func.count(func.distinct(AnalyticsEvent.user_id)))
            .where(AnalyticsEvent.name == "invite_sent", AnalyticsEvent.user_id.in_(new_users))
        ) or 0
    acceptance = _ratio(accepted, sent)
    inviter_share = _ratio(inviters, len(new_users))
    return {
        "window_days": days,
        "invite_funnel": {
            "sent": sent, "opened": opened, "accepted": accepted, "first_shared_catch_up": first,
            "open_rate": _ratio(opened, sent), "acceptance_rate": acceptance,
            "acceptance_target": ACCEPTANCE_TARGET,
            "meets_acceptance_target": None if acceptance is None else acceptance >= ACCEPTANCE_TARGET,
        },
        "invite_adoption": {
            "new_users": len(new_users), "sent_at_least_one_invite": inviters,
            "share": inviter_share, "target": INVITER_TARGET,
            "meets_target": None if inviter_share is None else inviter_share >= INVITER_TARGET,
        },
        "north_star": north_star(db, now),
        "engagement": {
            "reach_out_taps": counts.get("reach_out_tap", 0),
            "confirmed_catch_ups": counts.get("catch_up_confirmed", 0),
            "not_this_week": counts.get("not_this_week", 0),
            "note": "Taps are intentions; only confirmed catch-ups count toward the north star.",
        },
    }
