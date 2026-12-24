"""Test harness.

Tests run against a real PostgreSQL database (the scheduler relies on SKIP LOCKED, partial
indexes and ON CONFLICT), migrated with Alembic so the migrations are tested too. Point
STAYCLOSE_TEST_DATABASE_URL at an empty database you don't mind being wiped.
"""

from __future__ import annotations

import os
import random
import re
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest

TEST_DB = os.environ.get(
    "STAYCLOSE_TEST_DATABASE_URL",
    "postgresql+psycopg://stayclose:stayclose@localhost:5432/stayclose_test",
)
os.environ.update({
    "STAYCLOSE_ENV": "test",
    "STAYCLOSE_DATABASE_URL": TEST_DB,
    "STAYCLOSE_APP_BASE_URL": "http://localhost:5173",
    "STAYCLOSE_TASKS_TOKEN": "test-tasks-token",
    "STAYCLOSE_TELEGRAM_WEBHOOK_SECRET": "test-webhook-secret",
    "STAYCLOSE_EMAIL_BACKEND": "console",
    "STAYCLOSE_TELEGRAM_BOT_TOKEN": "",
    "STAYCLOSE_VAPID_PUBLIC_KEY": "",
    "STAYCLOSE_VAPID_PRIVATE_KEY": "",
    "STAYCLOSE_FREE_TIER_CONTACT_LIMIT": "15",
})

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select, text  # noqa: E402

from stayclose import db as db_module  # noqa: E402
from stayclose.clock import FrozenClock  # noqa: E402
from stayclose.config import get_settings  # noqa: E402
from stayclose.models import Base, OutboxMessage  # noqa: E402

ORIGIN = "http://localhost:5173"
# Monday 2 March 2026, 06:00 in Singapore (UTC+8): before the default 09:00 digest.
START = datetime(2026, 3, 1, 22, 0, tzinfo=UTC)


@pytest.fixture(scope="session", autouse=True)
def database() -> Iterator[None]:
    from alembic import command
    from alembic.config import Config

    get_settings.cache_clear()
    db_module.configure(TEST_DB)
    with db_module.engine().begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    cfg = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", TEST_DB)
    command.upgrade(cfg, "head")
    yield
    db_module.engine().dispose()


@pytest.fixture(autouse=True)
def clean_tables() -> Iterator[None]:
    yield
    names = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    with db_module.engine().begin() as conn:
        conn.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))


@pytest.fixture
def clock() -> FrozenClock:
    return FrozenClock(START)


@pytest.fixture
def sf():
    return db_module.session_factory()


@pytest.fixture
def db(sf):
    with sf() as session:
        yield session


@pytest.fixture
def app(clock):
    from stayclose.main import create_app

    return create_app(clock=clock, rng=random.Random(7))


def make_client(app) -> TestClient:
    return TestClient(app, base_url="http://testserver", headers={"Origin": ORIGIN})


@pytest.fixture
def client(app) -> TestClient:
    return make_client(app)


def last_link(sf, email: str) -> str:
    with sf() as session:
        message = session.scalars(
            select(OutboxMessage).where(OutboxMessage.recipient == email)
            .order_by(OutboxMessage.id.desc())
        ).first()
    assert message is not None, f"no email to {email}"
    return message.meta["link"]


def token_from_link(link: str) -> str:
    match = re.search(r"token=([\w-]+)", link)
    assert match
    return match.group(1)


def visit_from_page(page) -> str:
    """The value in an invite page's guest form that tells one copy of the page from another."""
    match = re.search(r'name="visit" value="([\w-]{43})"', page.text)
    assert match, "no guest form on this page"
    return match.group(1)


def sign_in(client: TestClient, sf, email: str, name: str | None = None,
            timezone: str = "Asia/Singapore") -> dict:
    assert client.post("/api/auth/magic-link", json={"email": email}).status_code == 202
    token = token_from_link(last_link(sf, email))
    response = client.post("/api/auth/magic-link/verify", json={"token": token})
    assert response.status_code == 200, response.text
    patch = {"timezone": timezone, "onboarded": True}
    if name:
        patch["display_name"] = name
    me = client.patch("/api/me", json=patch)
    assert me.status_code == 200, me.text
    return me.json()


def add_person(client: TestClient, name: str, layer: int = 5, **extra) -> dict:
    response = client.post("/api/people", json={"display_name": name, "layer": layer, **extra})
    assert response.status_code == 201, response.text
    return response.json()


def outbox(sf, channel: str | None = None) -> list[OutboxMessage]:
    with sf() as session:
        stmt = select(OutboxMessage).order_by(OutboxMessage.id)
        if channel:
            stmt = stmt.where(OutboxMessage.channel == channel)
        return list(session.scalars(stmt))


def connect_pair(app, sf, clock, *, inviter_layer: int = 5, invitee_rhythm: int | None = None,
                 tag: str = ""):
    """Two signed-in users with a mutual connection. Returns (alex, jamie, alex_person, jamie_person).
    A `tag` gives them other email addresses, so one test can have several pairs."""
    alex, jamie = make_client(app), make_client(app)
    sign_in(alex, sf, f"alex{tag}@example.com", "Alex")
    sign_in(jamie, sf, f"jamie{tag}@example.com", "Jamie")
    person = add_person(alex, "Jamie", layer=inviter_layer)
    invite = alex.post(f"/api/people/{person['id']}/invite").json()
    token = invite["url"].rsplit("/", 1)[1]
    rhythm = invitee_rhythm or person["cadence_days"]
    response = jamie.post(f"/i/{token}/accept", data={"rhythm": str(rhythm)}, follow_redirects=False)
    assert response.status_code == 303, response.text
    jamie_person_id = response.headers["location"].split("/people/")[1].split("?")[0]
    alex_view = alex.get(f"/api/people/{person['id']}").json()
    jamie_view = jamie.get(f"/api/people/{jamie_person_id}").json()
    return alex, jamie, alex_view, jamie_view
