"""`stayclose` command line: migrations, the worker loop, one-off ticks, keys and metrics."""

from __future__ import annotations

import argparse
import base64
import json
import logging
import os
import signal
import sys
import time
from pathlib import Path
from typing import Any

log = logging.getLogger("stayclose")


def _migrate(_: argparse.Namespace) -> None:
    from alembic import command
    from alembic.config import Config

    # Beside the package in a checkout. In the Docker image the package is in site-packages, and
    # the migrations are in the working directory.
    folders = (Path(__file__).resolve().parent.parent, Path.cwd())
    ini = next((f / "alembic.ini" for f in folders if (f / "alembic.ini").is_file()), None)
    if ini is None:
        sys.exit("alembic.ini not found. Run this from the backend folder.")
    command.upgrade(Config(str(ini)), "head")  # alembic/env.py reads the database URL


def _worker(args: argparse.Namespace) -> None:
    """One worker process: a plain loop around tick(). No Redis, no Celery."""
    from .clock import SystemClock
    from .db import session_factory
    from .scheduler import tick

    stop = False

    def _graceful(*_: object) -> None:
        nonlocal stop
        stop = True
        log.info("stopping after the current tick")

    signal.signal(signal.SIGTERM, _graceful)
    signal.signal(signal.SIGINT, _graceful)
    clock = SystemClock()
    log.info("worker started (every %ss)", args.interval)
    while not stop:
        started = time.monotonic()
        try:
            result = tick(session_factory(), clock.now())
            if result.planned or result.digests_sent or result.digests_failed:
                log.info("tick %s", result.as_dict())
        except Exception:
            log.exception("tick failed; retrying next interval")
        remaining = args.interval - (time.monotonic() - started)
        while remaining > 0 and not stop:
            time.sleep(min(1.0, remaining))
            remaining -= 1.0


def _tick(_: argparse.Namespace) -> None:
    from .clock import SystemClock
    from .db import session_factory
    from .scheduler import tick

    print(json.dumps(tick(session_factory(), SystemClock().now()).as_dict(), indent=2))


def _vapid(_: argparse.Namespace) -> None:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key = ec.generate_private_key(ec.SECP256R1())
    private_raw = key.private_numbers().private_value.to_bytes(32, "big")
    public_raw = key.public_key().public_bytes(serialization.Encoding.X962,
                                               serialization.PublicFormat.UncompressedPoint)

    def b64(data: bytes) -> str:
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode()

    print(f"STAYCLOSE_VAPID_PUBLIC_KEY={b64(public_raw)}")
    print(f"STAYCLOSE_VAPID_PRIVATE_KEY={b64(private_raw)}")


def _master_key(_: argparse.Namespace) -> None:
    print(f"STAYCLOSE_MASTER_KEY={base64.b64encode(os.urandom(32)).decode()}")


def _metrics(args: argparse.Namespace) -> None:
    from .clock import SystemClock
    from .db import session_factory
    from .metrics import compute_metrics

    with session_factory()() as db:
        print(json.dumps(compute_metrics(db, SystemClock().now(), days=args.days), indent=2))


def _telegram_poll(_: argparse.Namespace) -> None:
    """Local development without a public webhook URL: long-poll getUpdates."""
    import httpx

    from .channels.telegram import call
    from .clock import SystemClock
    from .config import get_settings
    from .db import session_factory
    from .services.telegram_bot import handle_update

    if not get_settings().telegram_bot_token:
        sys.exit("Set STAYCLOSE_TELEGRAM_BOT_TOKEN first.")

    def ask(method: str, payload: dict) -> Any:
        """What Telegram answers, however many tries it takes to get through."""
        while True:
            try:
                answer = call(method, payload, client).json()
            except (httpx.HTTPError, ValueError) as exc:
                problem = type(exc).__name__
            else:
                if answer["ok"]:
                    return answer["result"]
                if answer.get("error_code") in (401, 404):
                    sys.exit("Telegram doesn't know this bot. Check STAYCLOSE_TELEGRAM_BOT_TOKEN.")
                problem = answer.get("description")
            log.warning("no luck with Telegram (%s); trying again in 5 seconds", problem)
            time.sleep(5)

    with httpx.Client(timeout=35) as client:  # Telegram holds getUpdates open for up to 25 seconds
        ask("deleteWebhook", {})  # it won't answer getUpdates while there is one
        log.info("polling Telegram (Ctrl+C to stop)")
        offset = 0
        while True:
            for update in ask("getUpdates", {"offset": offset, "timeout": 25}):
                offset = update["update_id"] + 1
                try:
                    with session_factory()() as db:
                        handle_update(db, update, SystemClock().now())
                        db.commit()
                except Exception:
                    log.exception("update %s failed; skipping it", update["update_id"])


def _set_webhook(_: argparse.Namespace) -> None:
    from .channels.telegram import call
    from .config import get_settings

    settings = get_settings()
    url = f"{settings.app_base_url}/telegram/webhook"
    response = call("setWebhook", {"url": url, "secret_token": settings.telegram_webhook_secret,
                                   "allowed_updates": ["message", "callback_query"]})
    print(response.text)


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # it logs URLs; Telegram's hold the bot token
    parser = argparse.ArgumentParser(prog="stayclose")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate", help="apply database migrations").set_defaults(func=_migrate)
    worker = sub.add_parser("worker", help="run the reminder scheduler loop")
    worker.add_argument("--interval", type=float, default=60.0)
    worker.set_defaults(func=_worker)
    sub.add_parser("tick", help="run the scheduler once").set_defaults(func=_tick)
    sub.add_parser("generate-vapid-keys", help="print a new VAPID key pair").set_defaults(func=_vapid)
    sub.add_parser("generate-master-key", help="print a new field-encryption master key").set_defaults(
        func=_master_key)
    metrics = sub.add_parser("metrics", help="invite funnel and north-star metrics")
    metrics.add_argument("--days", type=int, default=30)
    metrics.set_defaults(func=_metrics)
    sub.add_parser("telegram-poll", help="dev: poll Telegram instead of a webhook").set_defaults(
        func=_telegram_poll)
    sub.add_parser("telegram-set-webhook", help="register the webhook with Telegram").set_defaults(
        func=_set_webhook)
    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
