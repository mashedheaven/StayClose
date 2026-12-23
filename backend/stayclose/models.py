"""Database models.

Design notes (see docs/architecture.md for the long version):

* Every relationship a user has is one `tracked_contact` row they own. It holds their private
  view (name, encrypted handle and notes, closeness layer) *and* their reminder schedule
  (`next_due_at` cursor, cycle bookkeeping). This is true for single-player contacts and for
  mutual connections alike, so the scheduler has exactly one table to scan and one
  idempotency key, `reminder (tracked_contact_id, cycle_due_date)`.
* A mutual relationship adds a `connection` plus one `connection_member` row per person.
  The member row holds what that person has agreed to share (preferred rhythm, status
  sharing, whether "thinking of you" signals are welcome, pause / leave state).
* Private fields are encrypted at the application level with a per-user data key.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, time
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    SmallInteger,
    Text,
    Time,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

LAYERS = (5, 15, 50, 150)
REACH_KINDS = ("whatsapp", "telegram", "signal", "sms", "phone", "facetime", "email")
MEDIUMS = ("voice_note", "call", "video", "text", "in_person", "other")


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(Uuid, primary_key=True, default=uuid.uuid4)


def _created_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class AppUser(Base):
    __tablename__ = "app_user"
    __table_args__ = (
        CheckConstraint("availability IN ('open','slow')", name="availability"),
        CheckConstraint(
            "pending_availability IS NULL OR pending_availability IN ('open','slow')",
            name="pending_availability",
        ),
        CheckConstraint("presence IN ('active','quiet','away')", name="presence"),
        CheckConstraint("digest_frequency IN ('daily','weekly')", name="digest_frequency"),
        CheckConstraint("digest_weekday BETWEEN 0 AND 6", name="digest_weekday"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    display_name: Mapped[str] = mapped_column(Text)
    # Stored lower-cased; unique among non-null values.
    email: Mapped[str | None] = mapped_column(Text, unique=True)
    # Guests accepted an invite with only a name; they can add an email or passkey later.
    is_guest: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)
    timezone: Mapped[str] = mapped_column(Text, server_default="Asia/Singapore", default="Asia/Singapore")

    # Visible to connected friends (when they share status): only "open" or "slow".
    availability: Mapped[str] = mapped_column(Text, server_default="open", default="open")
    life_update: Mapped[str | None] = mapped_column(Text)
    # Changes to the visible status land after a random delay of up to 24 hours,
    # so nobody can tie a status change to an event.
    pending_availability: Mapped[str | None] = mapped_column(Text)
    pending_life_update: Mapped[str | None] = mapped_column(Text)
    pending_status_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Private mode, never shown verbatim: active | quiet | away.
    presence: Mapped[str] = mapped_column(Text, server_default="active", default="active")

    digest_time: Mapped[time] = mapped_column(Time, server_default="09:00", default=time(9, 0))
    digest_frequency: Mapped[str] = mapped_column(Text, server_default="daily", default="daily")
    digest_weekday: Mapped[int] = mapped_column(SmallInteger, server_default="6", default=6)
    quiet_start: Mapped[time | None] = mapped_column(Time, default=time(22, 0))
    quiet_end: Mapped[time | None] = mapped_column(Time, default=time(8, 0))
    last_digest_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # This user's data key, wrapped with the master key (AES-256-GCM).
    data_key_enc: Mapped[bytes] = mapped_column(LargeBinary)

    onboarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()
    # Deletion requested: shared data is removed at once, the rest after a grace period.
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    contacts: Mapped[list[TrackedContact]] = relationship(
        back_populates="owner", passive_deletes=True, foreign_keys="TrackedContact.owner_id"
    )
    channels: Mapped[list[ReminderChannel]] = relationship(
        back_populates="user", passive_deletes=True, order_by="ReminderChannel.priority"
    )


class UserSession(Base):
    __tablename__ = "user_session"

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    created_at: Mapped[datetime] = _created_at()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    user: Mapped[AppUser] = relationship()


class ActionToken(Base):
    """Single-use tokens: magic links, email verification and Telegram linking.

    Only the SHA-256 of the token is stored.
    """

    __tablename__ = "action_token"
    __table_args__ = (
        CheckConstraint("purpose IN ('login','verify_email','telegram_link')", name="purpose"),
        Index("ix_action_token_email_created", "email", "created_at"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    purpose: Mapped[str] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(Text)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"))
    token_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    next_path: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created_at()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PasskeyCredential(Base):
    __tablename__ = "passkey_credential"

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"), index=True)
    credential_id: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    public_key: Mapped[bytes] = mapped_column(LargeBinary)
    sign_count: Mapped[int] = mapped_column(BigInteger, default=0)
    transports: Mapped[list[str]] = mapped_column(JSONB, default=list)
    name: Mapped[str] = mapped_column(Text, default="Passkey")
    created_at: Mapped[datetime] = _created_at()
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WebauthnChallenge(Base):
    __tablename__ = "webauthn_challenge"
    __table_args__ = (CheckConstraint("purpose IN ('register','login')", name="purpose"),)

    id: Mapped[uuid.UUID] = _uuid_pk()
    challenge: Mapped[bytes] = mapped_column(LargeBinary)
    purpose: Mapped[str] = mapped_column(Text)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = _created_at()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ReminderChannel(Base):
    __tablename__ = "reminder_channel"
    __table_args__ = (CheckConstraint("kind IN ('webpush','email','telegram')", name="kind"),)

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(Text)
    # webpush: the PushSubscription JSON; email: {"email"}; telegram: {"chat_id", "username"}
    address: Mapped[dict[str, Any]] = mapped_column(JSONB)
    label: Mapped[str | None] = mapped_column(Text)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    enabled: Mapped[bool] = mapped_column(Boolean, server_default=text("true"), default=True)
    # Lower goes first. Reminders use the first channel that succeeds.
    priority: Mapped[int] = mapped_column(SmallInteger, server_default="100", default=100)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created_at()

    user: Mapped[AppUser] = relationship(back_populates="channels")


class Connection(Base):
    """A two-sided, consented relationship. Shared rhythm = the slower of the two preferences."""

    __tablename__ = "connection"
    __table_args__ = (
        CheckConstraint("state IN ('active','ended')", name="state"),
        CheckConstraint("shared_cadence_days > 0", name="shared_cadence_positive"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    shared_cadence_days: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(Text, server_default="active", default="active")
    created_at: Mapped[datetime] = _created_at()
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Only set when the person ending the connection explicitly chose to leave a note.
    goodbye_note: Mapped[str | None] = mapped_column(Text)
    goodbye_from: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL")
    )

    members: Mapped[list[ConnectionMember]] = relationship(
        back_populates="connection", lazy="selectin", passive_deletes=True
    )


class ConnectionMember(Base):
    """One person's side of a connection: what they have agreed to."""

    __tablename__ = "connection_member"
    __table_args__ = (
        UniqueConstraint("connection_id", "user_id", name="uq_connection_member_connection_user"),
        CheckConstraint("state IN ('active','paused','left')", name="state"),
        CheckConstraint("preferred_cadence_days > 0", name="preferred_cadence_positive"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    connection_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("connection.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"), index=True)
    preferred_cadence_days: Mapped[int] = mapped_column(Integer)
    # "Thinking of you" signals: off by default, only the recipient can turn them on.
    allow_nudges: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)
    share_status: Mapped[bool] = mapped_column(Boolean, server_default=text("true"), default=True)
    state: Mapped[str] = mapped_column(Text, server_default="active", default="active")
    # NULL with state='paused' means "until I resume".
    paused_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_nudge_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()
    left_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # What the other person goes on seeing them called, so that nothing they do afterwards, not even
    # changing their name, reaches someone they left.
    name_when_left: Mapped[str | None] = mapped_column(Text)

    connection: Mapped[Connection] = relationship(back_populates="members")
    user: Mapped[AppUser] = relationship(lazy="joined")


class TrackedContact(Base):
    """A user's private record of one person, and that user's reminder schedule for them."""

    __tablename__ = "tracked_contact"
    __table_args__ = (
        CheckConstraint("layer IN (5,15,50,150)", name="layer"),
        CheckConstraint("cadence_days > 0", name="cadence_positive"),
        CheckConstraint(
            "reach_kind IS NULL OR reach_kind IN "
            "('whatsapp','telegram','signal','sms','phone','facetime','email')",
            name="reach_kind",
        ),
        # The scheduler's hot path: rows whose next reminder is due.
        Index(
            "ix_tracked_contact_next_due_at",
            "next_due_at",
            postgresql_where=text("next_due_at IS NOT NULL"),
        ),
        Index(
            "uq_tracked_contact_owner_connection",
            "owner_id",
            "connection_id",
            unique=True,
            postgresql_where=text("connection_id IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"), index=True)
    display_name: Mapped[str] = mapped_column(Text)
    # Optional, encrypted, and never used to contact the person: only to build
    # one-tap links on the owner's own device.
    reach_kind: Mapped[str | None] = mapped_column(Text)
    reach_handle_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    layer: Mapped[int] = mapped_column(SmallInteger)
    cadence_days: Mapped[int] = mapped_column(Integer)
    private_notes_enc: Mapped[bytes | None] = mapped_column(LargeBinary)

    last_catch_up_on: Mapped[date | None] = mapped_column(Date)
    snoozed_until: Mapped[date | None] = mapped_column(Date)
    # Scheduler cursor: when the next reminder should be planned. NULL while resting.
    next_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_reminded_cycle: Mapped[date | None] = mapped_column(Date)
    ignored_reminders: Mapped[int] = mapped_column(SmallInteger, server_default="0", default=0)
    suggest_slower: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)
    slower_prompt_answered: Mapped[bool] = mapped_column(
        Boolean, server_default=text("false"), default=False
    )

    connection_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("connection.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    owner: Mapped[AppUser] = relationship(back_populates="contacts", foreign_keys=[owner_id])
    connection: Mapped[Connection | None] = relationship()


class Invite(Base):
    __tablename__ = "invite"

    id: Mapped[uuid.UUID] = _uuid_pk()
    inviter_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"), index=True)
    tracked_contact_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tracked_contact.id", ondelete="CASCADE"), index=True
    )
    # 128-bit random token; only its SHA-256 is stored.
    token_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    proposed_cadence_days: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = _created_at()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Opened and declined are kept for the funnel only. Nothing the inviter sees may depend on them.
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    accepted_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_user.id", ondelete="SET NULL"))
    declined_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    connection_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("connection.id", ondelete="SET NULL")
    )

    inviter: Mapped[AppUser] = relationship(foreign_keys=[inviter_id])
    tracked_contact: Mapped[TrackedContact] = relationship()


class CatchUp(Base):
    """One real-world catch-up.

    Owned by the logger's tracked contact. `connection_id` marks it as shared: in a mutual
    connection either person's log counts, and a second log within 48 hours is merged into
    the first (`confirmed_by`) instead of creating a duplicate.
    """

    __tablename__ = "catch_up"
    __table_args__ = (
        CheckConstraint("status IN ('pending','confirmed')", name="status"),
        CheckConstraint(
            "medium IS NULL OR medium IN "
            "('voice_note','call','video','text','in_person','other')",
            name="medium",
        ),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    tracked_contact_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tracked_contact.id", ondelete="CASCADE"), index=True
    )
    connection_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("connection.id", ondelete="SET NULL"), index=True
    )
    occurred_on: Mapped[date] = mapped_column(Date)
    medium: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    logged_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"))
    confirmed_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = _created_at()
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Reminder(Base):
    """One planned reminder. The unique key makes planning idempotent: whichever worker
    wins the INSERT ... ON CONFLICT DO NOTHING owns the send."""

    __tablename__ = "reminder"
    __table_args__ = (
        UniqueConstraint("tracked_contact_id", "cycle_due_date", name="uq_reminder_contact_cycle"),
        Index(
            "ix_reminder_unclaimed_send_at",
            "send_at",
            postgresql_where=text("claimed_at IS NULL"),
        ),
        Index("ix_reminder_user_send_at", "user_id", "send_at"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"))
    tracked_contact_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tracked_contact.id", ondelete="CASCADE")
    )
    cycle_due_date: Mapped[date] = mapped_column(Date)
    send_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    channel: Mapped[str | None] = mapped_column(Text)
    # sent | failed | skipped | abandoned
    outcome: Mapped[str | None] = mapped_column(Text)


class Block(Base):
    __tablename__ = "block"

    blocker_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True
    )
    blocked_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True
    )
    created_at: Mapped[datetime] = _created_at()


class Nudge(Base):
    """A "Thinking of you 💛" signal. Silent: shown in the app and folded into a digest that
    is going out anyway, never sent as its own notification."""

    __tablename__ = "nudge"
    __table_args__ = (Index("ix_nudge_recipient_seen", "recipient_id", "seen_at"),)

    id: Mapped[uuid.UUID] = _uuid_pk()
    connection_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("connection.id", ondelete="CASCADE"))
    sender_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"))
    recipient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = _created_at()
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class StatusEvent(Base):
    """Owner-only audit log of status and mode changes."""

    __tablename__ = "status_event"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"), index=True)
    field: Mapped[str] = mapped_column(Text)
    old_value: Mapped[str | None] = mapped_column(Text)
    new_value: Mapped[str | None] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # When a delayed change becomes visible to friends.
    effective_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AnalyticsEvent(Base):
    """Product funnel events. No personal data in props; user_id is nulled on deletion."""

    __tablename__ = "analytics_event"
    __table_args__ = (Index("ix_analytics_event_name_at", "name", "at"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_user.id", ondelete="SET NULL"))
    subject_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    props: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default=text("'{}'"))


class OutboxMessage(Base):
    """Messages captured instead of sent (console email backend, Telegram without a token).
    Lets you click magic links locally. Stays empty in production."""

    __tablename__ = "outbox_message"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    channel: Mapped[str] = mapped_column(Text)
    recipient: Mapped[str] = mapped_column(Text)
    subject: Mapped[str | None] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text)
    html: Mapped[str | None] = mapped_column(Text)
    meta: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default=text("'{}'"))
    created_at: Mapped[datetime] = _created_at()
