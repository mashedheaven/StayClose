"""The reminder engine.

`tick(now)` = plan + dispatch + housekeeping. Run it every minute from the worker process
(`stayclose worker`) or from a managed cron that calls `POST /tasks/tick`. Time is always passed
in, so tests can step through months of simulated days.

Plan
    Owners whose contacts' cursors (`tracked_contact.next_due_at`, partial-indexed) have passed
    are processed one at a time, each in its own short transaction holding a per-user advisory
    lock, so two workers never plan for the same person at once (that would break the per-digest
    cap). Inside it:
      * the owner's due contacts are locked with FOR UPDATE SKIP LOCKED (a row being edited by
        the API right now is simply picked up next tick),
      * each is re-evaluated through `Relationship` (resting? actually due yet?), and anyone the
        user is still being asked about ("Did you catch up?") waits for the next slot,
      * the top N by priority become reminders: INSERT ... ON CONFLICT DO NOTHING on
        (tracked_contact_id, cycle_due_date), so at most one reminder per relationship per cycle
        can ever exist, whichever worker gets there first,
      * planned contacts move their cursor to the next cycle; the rest wait for the next slot.

Dispatch
    Users with unclaimed reminders whose send_at has passed get one digest, under the same lock:
      * at most one digest per local day (or per week for weekly digests),
      * each reminder is re-validated (caught up meanwhile? now resting?) and claimed,
      * the claim commits *before* sending, so delivery is at-most-once: a crash loses a gentle
        nudge rather than sending it twice.

Housekeeping
    Applies delayed status changes, ends expired pauses, drops stale pending catch-ups, marks
    abandoned claims, purges expired tokens and hard-deletes accounts past their grace period.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import and_, delete, func, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, selectinload, sessionmaker

from .channels import Digest, DigestConfirmation, DigestPerson, deliver
from .config import get_settings
from .deeplinks import reach_actions
from .models import (
    ActionToken,
    AppUser,
    CatchUp,
    Connection,
    ConnectionMember,
    Nudge,
    Reminder,
    TrackedContact,
    UserSession,
    WebauthnChallenge,
)
from .relationships import Relationship
from .scheduling import (
    DigestPrefs,
    first_slot_at_or_after,
    local_date,
    next_slot_after,
    priority_key,
    send_time,
    slot_on_or_after,
)
from .services.catchups import caught_up_count, pending_for_user
from .services.connections import deliverable_nudges
from .services.contacts import decrypt_private
from .services.privacy import hard_delete_expired
from .services.users import apply_pending_status
from .wording import REASSURANCE, caught_up_line, digest_title, greeting

log = logging.getLogger(__name__)

IGNORED_BEFORE_ASKING = 3
CLAIM_TIMEOUT = timedelta(minutes=15)
_LOCK = text("SELECT pg_try_advisory_xact_lock(hashtextextended(:key, 0))")


@dataclass
class TickResult:
    planned: int = 0
    deferred: int = 0
    rested: int = 0
    digests_sent: int = 0
    digests_failed: int = 0
    reminders_skipped: int = 0
    postponed: int = 0
    housekeeping: dict[str, int] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return asdict(self)


def _try_lock_user(db: Session, user_id: uuid.UUID) -> bool:
    return bool(db.execute(_LOCK, {"key": f"user:{user_id}"}).scalar())


def _local_day_bounds(instant: datetime, tz: ZoneInfo) -> tuple[datetime, datetime]:
    day = local_date(instant, tz)
    start = datetime.combine(day, time(0), tzinfo=tz).astimezone(UTC)
    end = datetime.combine(day + timedelta(days=1), time(0), tzinfo=tz).astimezone(UTC)
    return start, end


def tick(session_factory: sessionmaker[Session], now: datetime) -> TickResult:
    result = TickResult()
    plan(session_factory, now, result)
    dispatch(session_factory, now, result)
    housekeeping(session_factory, now, result)
    return result


# --- Plan -------------------------------------------------------------------------------------


def plan(session_factory: sessionmaker[Session], now: datetime, result: TickResult) -> None:
    batch = get_settings().scheduler_batch_size
    with session_factory() as db:
        owner_ids = db.scalars(
            select(TrackedContact.owner_id)
            .where(TrackedContact.next_due_at <= now)
            .group_by(TrackedContact.owner_id)
            .order_by(func.min(TrackedContact.next_due_at))
            .limit(batch)
        ).all()
    for owner_id in owner_ids:
        with session_factory() as db, db.begin():
            if _try_lock_user(db, owner_id):
                _plan_for_owner(db, owner_id, now, result)


def _plan_for_owner(db: Session, owner_id: uuid.UUID, now: datetime, result: TickResult) -> None:
    owner = db.get(AppUser, owner_id)
    if owner is None:
        return
    due = db.scalars(
        select(TrackedContact)
        .where(TrackedContact.owner_id == owner_id, TrackedContact.next_due_at <= now)
        .order_by(TrackedContact.next_due_at)
        .with_for_update(skip_locked=True)
        .options(selectinload(TrackedContact.connection).selectinload(Connection.members))
    ).all()
    if not due:
        return
    prefs = DigestPrefs.for_user(owner)
    send_at = send_time(now, prefs)
    asked_about = {p.tracked_contact_id for p in pending_for_user(db, owner)}

    candidates = []
    for contact in due:
        rel = Relationship(contact)
        resting = rel.resting(now)
        if resting is not None:
            contact.next_due_at = resting.until  # wake when a timed pause ends, else sleep
            result.rested += 1
            continue
        cycle = rel.next_cycle(now)
        assert contact.next_due_at is not None
        target = max(slot_on_or_after(cycle, prefs),
                     first_slot_at_or_after(contact.next_due_at, prefs))
        if target > now:
            contact.next_due_at = target  # not a digest slot yet
            continue
        if contact.id in asked_about:
            # Not the reminder's turn yet, but don't spend this cycle on it either: "Not yet" may be
            # the answer.
            contact.next_due_at = next_slot_after(send_at, prefs)
            continue
        key = priority_key(rel.anchor(now), rel.cadence(), contact.layer, rel.today(now))
        candidates.append((key, contact, rel, cycle))
    if not candidates:
        return

    day_start, day_end = _local_day_bounds(send_at, prefs.tz)
    already = db.scalar(
        select(func.count()).select_from(Reminder).where(
            Reminder.user_id == owner_id, Reminder.send_at >= day_start, Reminder.send_at < day_end
        )
    ) or 0
    room = max(0, get_settings().max_people_per_digest - already)

    candidates.sort(key=lambda c: c[0])
    for index, (_, contact, rel, cycle) in enumerate(candidates):
        if index >= room:
            contact.next_due_at = next_slot_after(send_at, prefs)
            result.deferred += 1
            continue
        inserted = db.execute(
            pg_insert(Reminder)
            .values(id=uuid.uuid4(), user_id=owner_id, tracked_contact_id=contact.id,
                    cycle_due_date=cycle, send_at=send_at, created_at=now)
            .on_conflict_do_nothing()
            .returning(Reminder.id)
        ).scalar()
        if inserted is not None:
            result.planned += 1
        contact.last_reminded_cycle = cycle
        contact.next_due_at = rel.compute_next_due_at(now)


# --- Dispatch ---------------------------------------------------------------------------------


def dispatch(session_factory: sessionmaker[Session], now: datetime, result: TickResult) -> None:
    with session_factory() as db:
        user_ids = db.scalars(
            select(Reminder.user_id)
            .where(Reminder.claimed_at.is_(None), Reminder.send_at <= now)
            .group_by(Reminder.user_id)
            .limit(500)
        ).all()
    for user_id in user_ids:
        with session_factory() as db, db.begin():
            if not _try_lock_user(db, user_id):
                continue
            prepared = _claim_and_build(db, user_id, now, result)
        if prepared is None:
            continue
        digest, reminder_ids, contact_ids, nudge_ids = prepared
        with session_factory() as db, db.begin():
            user = db.get(AppUser, user_id)
            if user is None:
                continue
            kind, outcome = deliver(db, list(user.channels), digest)
            if outcome == "sent":
                # Only a reminder that actually arrived can be "ignored". Logging a catch-up,
                # reaching out or saying "not this week" resets the count.
                db.execute(
                    update(TrackedContact)
                    .where(TrackedContact.id.in_(contact_ids))
                    .values(ignored_reminders=func.least(TrackedContact.ignored_reminders + 1, 32000))
                )
                if nudge_ids:
                    db.execute(update(Nudge).where(Nudge.id.in_(nudge_ids)).values(delivered_at=now))
            db.execute(
                update(Reminder)
                .where(Reminder.id.in_(reminder_ids))
                .values(sent_at=now if outcome == "sent" else None, channel=kind, outcome=outcome)
            )
        if outcome == "sent":
            result.digests_sent += 1
        else:
            result.digests_failed += 1
            log.warning("digest for %s not delivered: %s", user_id, outcome)


def _had_digest_recently(user: AppUser, now: datetime, prefs: DigestPrefs) -> bool:
    if user.last_digest_at is None:
        return False
    if prefs.frequency == "weekly":
        return now - user.last_digest_at < timedelta(days=6)
    return local_date(user.last_digest_at, prefs.tz) == local_date(now, prefs.tz)


def _claim_and_build(
    db: Session, user_id: uuid.UUID, now: datetime, result: TickResult,
) -> tuple[Digest, list[uuid.UUID], list[uuid.UUID], list[uuid.UUID]] | None:
    """Returns (digest, reminder ids, contact ids, nudge ids), or None if nothing should go out."""
    user = db.get(AppUser, user_id)
    waiting = and_(Reminder.user_id == user_id, Reminder.claimed_at.is_(None), Reminder.send_at <= now)
    # People before their reminders, in the usual order (see `lock_connections`).
    db.execute(select(TrackedContact.id)
               .where(TrackedContact.id.in_(select(Reminder.tracked_contact_id).where(waiting)))
               .order_by(TrackedContact.id).with_for_update())
    reminders = db.scalars(
        select(Reminder).where(waiting).order_by(Reminder.created_at).with_for_update()
    ).all()
    if user is None or not reminders:
        return None

    if user.deleted_at is not None or user.presence != "active":
        for r in reminders:
            r.claimed_at, r.outcome = now, "skipped"
        result.reminders_skipped += len(reminders)
        return None

    prefs = DigestPrefs.for_user(user)
    if _had_digest_recently(user, now, prefs):
        later = next_slot_after(now, prefs)
        for r in reminders:
            r.send_at = later
        result.postponed += len(reminders)
        return None

    pending_contact_ids = set(
        db.scalars(select(CatchUp.tracked_contact_id).where(
            CatchUp.logged_by == user_id, CatchUp.status == "pending"))
    )
    valid: list[tuple[Reminder, TrackedContact]] = []
    for r in reminders:
        contact = db.scalar(
            select(TrackedContact).where(TrackedContact.id == r.tracked_contact_id)
            .options(selectinload(TrackedContact.connection).selectinload(Connection.members))
        )
        if contact is None:
            r.claimed_at, r.outcome = now, "skipped"
            result.reminders_skipped += 1
            continue
        rel = Relationship(contact)
        still_due = rel.anchor(now) <= rel.today(now)
        if rel.resting(now) is not None or not still_due or contact.id in pending_contact_ids:
            r.claimed_at, r.outcome = now, "skipped"
            result.reminders_skipped += 1
            continue
        valid.append((r, contact))
    if not valid:
        return None

    for r, contact in valid:
        r.claimed_at = now
        if contact.ignored_reminders >= IGNORED_BEFORE_ASKING and not contact.slower_prompt_answered:
            contact.suggest_slower = True  # ask once: "Want to make this rhythm slower?"
    user.last_digest_at = now
    digest, nudge_ids = build_digest(db, user, [c for _, c in valid], now)
    return digest, [r.id for r, _ in valid], [c.id for _, c in valid], nudge_ids


def build_digest(db: Session, user: AppUser, contacts: list[TrackedContact],
                 now: datetime) -> tuple[Digest, list[uuid.UUID]]:
    settings = get_settings()
    tz = ZoneInfo(user.timezone)
    today = local_date(now, tz)
    included = {c.id for c in contacts}

    people = []
    for contact in contacts:
        handle, _ = decrypt_private(user, contact)
        people.append(DigestPerson(str(contact.id), contact.display_name,
                                   reach_actions(contact.reach_kind, handle)))

    all_contacts = db.scalars(
        select(TrackedContact).where(TrackedContact.owner_id == user.id)
        .options(selectinload(TrackedContact.connection).selectinload(Connection.members))
    ).all()
    by_id = {c.id: c for c in all_contacts}
    pending = pending_for_user(db, user)
    asked_about = {p.tracked_contact_id for p in pending}
    more = 0
    slower = []
    for contact in all_contacts:
        if (contact.id not in included and contact.id not in asked_about  # the same as on Today
                and Relationship(contact).display_state(now) == "due"):
            more += 1
        if contact.suggest_slower and not contact.slower_prompt_answered:
            slower.append(DigestPerson(str(contact.id), contact.display_name))

    confirmations = []
    for row in pending:
        contact = by_id.get(row.tracked_contact_id)
        if contact is not None and row.occurred_on < today:
            confirmations.append(DigestConfirmation(str(row.id), contact.display_name))

    nudges = deliverable_nudges(db, user, now, undelivered_only=True)
    caught_up = caught_up_count(db, user, today.replace(day=1))

    names = [p.name for p in people]
    digest = Digest(
        greeting=f"{greeting(user.display_name)} 🌱",
        title=digest_title(names),
        people=people,
        open_url=f"{settings.app_base_url}/today",
        more_count=more,
        confirmations=confirmations,
        nudges_from=[label for _, label in nudges],
        slower=slower,
        caught_up_line=f"{line} 🌱" if (line := caught_up_line(caught_up)) else None,
        reassurance=REASSURANCE,
    )
    return digest, [nudge.id for nudge, _ in nudges]


# --- Housekeeping -----------------------------------------------------------------------------


def housekeeping(session_factory: sessionmaker[Session], now: datetime, result: TickResult) -> None:
    settings = get_settings()
    stats: dict[str, int] = {}
    with session_factory() as db, db.begin():
        users = db.scalars(select(AppUser).where(AppUser.pending_status_at <= now)).all()
        stats["statuses_applied"] = sum(apply_pending_status(u, now) for u in users)

        stats["pauses_ended"] = db.execute(
            update(ConnectionMember)
            .where(ConnectionMember.state == "paused", ConnectionMember.paused_until <= now)
            .values(state="active", paused_until=None)
        ).rowcount

        stats["stale_pending_dropped"] = db.execute(
            delete(CatchUp).where(
                CatchUp.status == "pending",
                CatchUp.created_at < now - timedelta(days=settings.pending_catch_up_days),
            )
        ).rowcount

        stats["claims_abandoned"] = db.execute(
            update(Reminder)
            .where(Reminder.claimed_at < now - CLAIM_TIMEOUT, Reminder.sent_at.is_(None),
                   Reminder.outcome.is_(None))
            .values(outcome="abandoned")
        ).rowcount

        day_ago = now - timedelta(days=1)
        db.execute(delete(ActionToken).where(ActionToken.expires_at < day_ago))
        db.execute(delete(WebauthnChallenge).where(WebauthnChallenge.expires_at < day_ago))
        db.execute(delete(UserSession).where(UserSession.expires_at < now))

        stats["accounts_deleted"] = hard_delete_expired(db, now)
    result.housekeeping = stats
