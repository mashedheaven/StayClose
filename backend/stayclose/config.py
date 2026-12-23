"""Application settings, read from STAYCLOSE_* environment variables (or backend/.env)."""

from __future__ import annotations

import base64
import binascii
import hashlib
import logging
from functools import lru_cache
from typing import Literal
from urllib.parse import urlparse

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

log = logging.getLogger(__name__)

_DEV_MASTER_SEED = b"stayclose-development-only-master-key"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="STAYCLOSE_", env_file=".env", extra="ignore")

    env: Literal["development", "test", "production"] = "development"
    database_url: str = "postgresql+psycopg://stayclose:stayclose@localhost:5432/stayclose"
    # Public origin of the app (the SPA and the API are served from the same origin).
    app_base_url: str = "http://localhost:5173"
    app_name: str = "StayClose"

    # 32 random bytes, base64. Wraps each user's data key (envelope encryption).
    master_key: str = ""
    # Bearer token for /tasks/* (managed cron calling the scheduler tick).
    tasks_token: str = ""

    session_days: int = 90
    magic_link_minutes: int = 15
    magic_links_per_hour: int = 5

    # Email: "console" logs messages and stores them in the dev outbox.
    email_backend: Literal["console", "smtp"] = "console"
    email_from: str = "StayClose <hello@stayclose.local>"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_starttls: bool = True

    # Telegram bot (reminder channel). Empty token: messages go to the dev outbox.
    telegram_bot_token: str = ""
    telegram_bot_username: str = ""
    telegram_webhook_secret: str = ""

    # Web push (VAPID). Generate with `stayclose generate-vapid-keys`.
    vapid_public_key: str = ""
    vapid_private_key: str = ""
    vapid_subject: str = "mailto:dpo@stayclose.local"

    # Passkeys. rp_id defaults to the host of app_base_url.
    webauthn_rp_id: str = ""
    webauthn_rp_name: str = "StayClose"

    # Product rules (from the research doc).
    free_tier_contact_limit: int = 15  # 0 = unlimited
    max_open_invites: int = 10
    invite_ttl_days: int = 7
    reinvite_cooldown_days: int = 90
    max_links_per_person: int = 3  # within one cooldown, so cancelling can't be used to keep asking
    max_people_per_digest: int = 3
    deletion_grace_days: int = 30
    status_delay_max_hours: int = 24
    pending_catch_up_days: int = 7
    scheduler_batch_size: int = 200

    # Compliance (PDPA s11(3): every organisation appoints a DPO).
    dpo_name: str = "StayClose Data Protection Officer"
    dpo_email: str = "dpo@stayclose.local"

    # Path to the built SPA (frontend/dist). When set, FastAPI serves it.
    frontend_dist: str = ""

    @field_validator("app_base_url")
    @classmethod
    def _no_trailing_slash(cls, url: str) -> str:
        return url.rstrip("/")  # paths are appended to it

    @property
    def is_production(self) -> bool:
        return self.env == "production"

    @property
    def app_origin(self) -> str:
        parsed = urlparse(self.app_base_url)
        return f"{parsed.scheme}://{parsed.netloc}"

    @property
    def rp_id(self) -> str:
        return self.webauthn_rp_id or (urlparse(self.app_base_url).hostname or "localhost")

    @property
    def secure_cookies(self) -> bool:
        return self.app_base_url.startswith("https://")

    def master_key_bytes(self) -> bytes:
        if self.master_key:
            key = base64.b64decode(self.master_key, validate=True)
            if len(key) != 32:
                raise ValueError("STAYCLOSE_MASTER_KEY must be 32 bytes, base64-encoded")
            return key
        if self.is_production:
            raise RuntimeError("STAYCLOSE_MASTER_KEY is required in production")
        log.warning("Using the built-in development master key. Never do this in production.")
        return hashlib.sha256(_DEV_MASTER_SEED).digest()

    def validate_for_production(self) -> None:
        if not self.is_production:
            return
        problems = []
        if not self.master_key:
            problems.append("STAYCLOSE_MASTER_KEY")
        else:
            try:
                self.master_key_bytes()
            except (ValueError, binascii.Error):
                problems.append("STAYCLOSE_MASTER_KEY must be 32 random bytes, base64-encoded")
        if self.telegram_bot_token and not self.telegram_webhook_secret:
            problems.append("STAYCLOSE_TELEGRAM_WEBHOOK_SECRET (the webhook refuses updates without it)")
        if bool(self.vapid_public_key) != bool(self.vapid_private_key):
            problems.append("both STAYCLOSE_VAPID_PUBLIC_KEY and STAYCLOSE_VAPID_PRIVATE_KEY")
        if not self.tasks_token:
            problems.append("STAYCLOSE_TASKS_TOKEN")
        if not self.app_base_url.startswith("https://"):
            problems.append("STAYCLOSE_APP_BASE_URL must be https")
        if self.email_backend == "console":
            problems.append("STAYCLOSE_EMAIL_BACKEND must be smtp")
        if problems:
            raise RuntimeError("Missing production settings: " + ", ".join(problems))


@lru_cache
def get_settings() -> Settings:
    return Settings()
