"""The command line, including migrations the way a deployment runs them."""

from __future__ import annotations

import json
import logging
import zoneinfo
from pathlib import Path

import httpx
import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import text

from stayclose import cli
from stayclose import db as db_module
from stayclose.config import get_settings
from stayclose.errors import AppError
from stayclose.models import Base
from stayclose.services.users import validate_timezone

from .conftest import TEST_DB, connect_pair

BACKEND = Path(__file__).parent.parent


@pytest.fixture
def installed(monkeypatch, tmp_path):
    """As in the Docker image: the package is in site-packages, away from alembic.ini."""
    monkeypatch.setattr(cli, "__file__", str(tmp_path / "site-packages" / "stayclose" / "cli.py"))


def test_the_migrations_match_the_models():
    with db_module.engine().connect() as conn:
        assert compare_metadata(MigrationContext.configure(conn), Base.metadata) == []


def test_migrating_from_an_installed_package(installed, monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "database_url", f"{TEST_DB}?application_name=100%25")
    monkeypatch.chdir(BACKEND)
    cli.main(["migrate"])
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit, match="backend folder"):
        cli.main(["migrate"])


def test_an_upgrade_releases_people_stuck_in_a_connection_you_left(app, sf, clock):
    alex, jamie, alex_view, jamie_view = connect_pair(app, sf, clock)
    alex.post(f"/api/connections/{alex_view['connection_id']}/leave", json={"keep_private": True})
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", TEST_DB)
    command.downgrade(cfg, "0001")
    try:
        with db_module.engine().begin() as conn:  # what deleting and restoring an account left behind
            conn.execute(text("UPDATE tracked_contact SET connection_id = :c, next_due_at = NULL "
                              "WHERE id = :p"), {"c": alex_view["connection_id"], "p": alex_view["id"]})
    finally:
        command.upgrade(cfg, "head")

    mine = alex.get(f"/api/people/{alex_view['id']}").json()
    assert mine["shared"] is False and mine["resting"] is None
    # Jamie's side still rests, under the name Alex had on leaving.
    alex.patch("/api/me", json={"display_name": "Alexandra"})
    theirs = jamie.get(f"/api/people/{jamie_view['id']}").json()
    assert (theirs["friend_name"], theirs["resting"]["label"]) == ("Alex", "Reminders resting")


def telegram_answers(monkeypatch, *answers) -> list[tuple[str, dict]]:
    """Give the bot a token and a Telegram that answers like this. Returns the calls it gets."""
    calls: list[tuple[str, dict]] = []
    queue = list(answers)

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.url.path.rsplit("/", 1)[1], json.loads(request.content)))
        answer = queue.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(200, json=answer)

    real = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: real(**kw, transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(get_settings(), "telegram_bot_token", "123:SECRET")
    monkeypatch.setattr(cli.time, "sleep", lambda _: None)
    return calls


def test_polling_telegram_carries_on_through_trouble(monkeypatch):
    broken = {"update_id": 7, "message": "not what Telegram sends"}
    calls = telegram_answers(
        monkeypatch,
        {"ok": True, "result": True},  # deleteWebhook
        httpx.ReadTimeout("nothing new"),
        {"ok": False, "error_code": 409, "description": "Conflict"},
        {"ok": True, "result": [broken]},
        {"ok": False, "error_code": 401, "description": "Unauthorized"},
    )
    with pytest.raises(SystemExit, match="STAYCLOSE_TELEGRAM_BOT_TOKEN"):
        cli.main(["telegram-poll"])
    assert [name for name, _ in calls] == ["deleteWebhook"] + ["getUpdates"] * 4
    assert calls[-1][1]["offset"] == 8  # the update that failed isn't fetched for ever


def test_the_bot_token_stays_out_of_the_logs(monkeypatch, caplog):
    telegram_answers(monkeypatch, {"ok": True, "result": True})
    monkeypatch.setattr(logging.getLogger("httpx"), "disabled", False)  # running migrations disables it
    with caplog.at_level(logging.INFO):
        cli.main(["telegram-set-webhook"])
    assert "SECRET" not in caplog.text


def test_older_zone_names_work_wherever_it_runs():
    """Browsers in India report Asia/Calcutta, which slim images leave out."""
    zoneinfo.reset_tzpath(to=[])
    zoneinfo.ZoneInfo.clear_cache()
    try:
        assert validate_timezone("Asia/Calcutta") == "Asia/Calcutta"
        for name in ("America", "Nowhere/Special", "../etc/passwd", "a\x00b"):
            with pytest.raises(AppError):
                validate_timezone(name)
    finally:
        zoneinfo.reset_tzpath()
        zoneinfo.ZoneInfo.clear_cache()


def test_the_other_commands_run(capsys):
    for command_line in ("generate-master-key", "generate-vapid-keys", "metrics --days 7", "tick"):
        cli.main(command_line.split())
    printed = capsys.readouterr().out
    for expected in ("STAYCLOSE_MASTER_KEY=", "STAYCLOSE_VAPID_PRIVATE_KEY=", '"planned": 0'):
        assert expected in printed
