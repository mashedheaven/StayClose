# StayClose

**The friendship app your friends actually agree to.**

StayClose gives you a gentle nudge, every so often, to send a voice note or call someone you don't want to drift from, then gets out of the way. It works fully on your own, with private reminders that never notify anyone. You can also invite a friend to *stay close together*: a two-sided, consented connection where either of you can pause, leave or block without the other ever being told.

This repository is the portfolio MVP from the research write-up ("StayClose: Is It Worth Building", December 2026): a FastAPI + PostgreSQL backend with a Postgres-backed reminder scheduler, and a React + TypeScript + Tailwind PWA.

## What's in it

| Area | What it does |
|---|---|
| **Single-player core** | People you add are private records: name, closeness layer, optional encrypted handle and notes. Rhythms follow Dunbar's layers (inner 5 ≈ weekly, 15 ≈ monthly, 50 ≈ quarterly, 150 ≈ yearly). The circle is capped at 15, the science-backed size of a close circle. |
| **Today screen** | One to three people at most, the most overdue relative to their own rhythm first. Voice-first one-tap buttons (`wa.me`, `t.me`, `signal.me`, `tel:`, `sms:`, `facetime-audio:`). A tap logs a *pending* catch-up; "Did you and Alex catch up?" (yes, or not yet) confirms it. No streaks, no scores, no red badges, no "overdue". |
| **Reminder engine** | Due dates are stored, not scanned for. Per-user advisory locks plus `FOR UPDATE SKIP LOCKED`; idempotent planning with `INSERT … ON CONFLICT DO NOTHING`; at most one reminder per relationship per cycle and one digest per day. Quiet hours, IANA time zones, daily or weekly digests, claim-then-send (at most once). Runs as a worker loop or from `POST /tasks/tick`. |
| **Channels** | Web push (VAPID, Declarative Web Push payload, iOS Home Screen coach), Telegram bot (answer from the reminder: "👍 Caught up" / "Not this week"), and email. Channels are tried in order, and dead push subscriptions are disabled. |
| **Mutual upgrade** | Single-use 128-bit invite tokens, stored hashed, valid 7 days, at most 10 open and three per person in 90 days. The inviter never learns whether a link was opened or declined. A server-rendered invite page with link previews says exactly what each person will and won't see. Accept with just a name (guest), an email link or a passkey. The slower rhythm wins. Catch-ups logged by both people within 48 hours are merged. |
| **Safety** | Visible status is only "Open" or "Slow to reply" (plus a one-line update), shown after a random delay of up to 24 hours. Private modes (active, quiet, away) are never shown. Pausing is invisible and leaving looks like an endless pause. Blocking is silent. "Thinking of you 💛" is opt-in by the recipient, limited to once per rhythm, and never a push. One tap leaves every connection at once. Support resources sit on the status screen. |
| **Privacy** | Envelope encryption for handles and notes (a per-user data key wrapped by a master key), JSON export, account deletion with a 30-day grace period (friends fall back to private records), an owner-only status audit log, no contact upload, and no messages ever sent to non-users. PDPA-first privacy policy with the Data Protection Officer's contact. |
| **Auth** | Email magic links (single-use, 15 minutes, redeemed by POST so link scanners can't burn them, no account enumeration) and passkeys (WebAuthn). Cookie sessions with sliding expiry, CSRF origin checks, and CSP on server-rendered pages. |
| **Metrics** | Invite funnel (sent → opened → accepted → first shared catch-up, ignoring link-preview bots), invite adoption, and the north star: the share of active relationships with a *confirmed* catch-up within their rhythm. Taps are reported separately. |

See [docs/architecture.md](docs/architecture.md), [docs/threat-model.md](docs/threat-model.md) and [docs/decisions.md](docs/decisions.md), which covers where and why this build departs from the research doc.

```mermaid
flowchart LR
  subgraph Browser["PWA (React + TS + Tailwind)"]
    UI[Today · People · You · Settings]
    SW[Service worker<br/>push + offline shell]
  end
  UI -- "same-origin JSON + cookie" --> API
  Invitee((Invitee)) -- "/i/token (server-rendered)" --> API
  subgraph Server["FastAPI"]
    API[API + invite pages]
    Worker[Worker: tick every minute<br/>plan → dispatch → housekeeping]
  end
  API --> PG[(PostgreSQL)]
  Worker --> PG
  Worker -- VAPID --> Push[Push services]
  Worker -- Bot API --> TG[Telegram]
  Worker -- SMTP --> Mail[Email]
  TG -- webhook --> API
  Push --> SW
```

## Running it locally

Prerequisites: Python 3.11+, Node 20+, and PostgreSQL (Docker is easiest).

```bash
docker compose up -d db
```

```bash
python3 -m venv backend/.venv && backend/.venv/bin/pip install -e "backend[dev]"
```

```bash
cp backend/.env.example backend/.env
```

```bash
scripts/dev-backend.sh
```

In a second terminal:

```bash
npm --prefix frontend install && npm --prefix frontend run dev
```

Open http://localhost:5173. In development, emails are captured instead of sent: request a sign-in link, then open the **development inbox** at http://localhost:5173/dev/inbox.

To process reminders, run the worker in a third terminal. In development it ticks every 30 seconds:

```bash
scripts/dev-worker.sh
```

Optional extras:

- **Web push:** run `backend/.venv/bin/stayclose generate-vapid-keys` and paste the output into `backend/.env`.
- **Telegram:** create a bot with @BotFather and set `STAYCLOSE_TELEGRAM_BOT_TOKEN` and `STAYCLOSE_TELEGRAM_BOT_USERNAME`. Locally, `backend/.venv/bin/stayclose telegram-poll` stands in for the webhook.
- **Funnel and north-star numbers:** run `backend/.venv/bin/stayclose metrics`.

## Tests

The backend suite runs against a real PostgreSQL database, because the scheduler relies on `SKIP LOCKED`, partial indexes and `ON CONFLICT`. It applies the Alembic migrations first, so the migrations are tested too. Point it at an empty database it may wipe; the docker-compose database creates `stayclose_test` for you.

```bash
cd backend && STAYCLOSE_TEST_DATABASE_URL=postgresql+psycopg://stayclose:stayclose@localhost:5432/stayclose_test .venv/bin/pytest
```

```bash
npm --prefix frontend test
```

GitHub Actions runs both suites, `ruff`, a production build of the PWA, and a Docker build that runs the migrations, the worker and a smoke test from the image, on every push to `main` and every pull request (`.github/workflows/ci.yml`).

Highlights:

- **Time-travel scheduler tests.** An injected clock steps through 90 simulated days, checking one reminder per cycle, the three-per-digest cap and backlog drain, quiet hours across time zones, weekly digests, one digest per day, pause and resume, quiet mode, blocking, and channel fallback. A brute-force check compares the slot search against an exhaustive search over 400 random configurations, including time zones with daylight saving.
- **Concurrency.** Four planners run against the same instant from separate threads; the per-digest cap still holds and no duplicate reminders appear. Requests from both sides of a connection are run in every order that could deadlock.
- **Real passkeys.** A software authenticator runs real WebAuthn ceremonies against `py_webauthn`: registration, sign-in, replay rejection, and rejection of a phishing origin.
- **The safety promises are tested as behaviour.** Leaving reads exactly like an endless pause, whatever the other person tries next, a friend's pause date is never shown, "Thinking of you" waits out a pause and vanishes when a connection ends, and a shared browser stops getting the previous account's reminders.

## Deploying

The `Dockerfile` builds one image that serves the API and the PWA from a single origin, which cookies, push and passkeys all need. Run it as two processes from the same image, plus a migration step on release:

```
release:  stayclose migrate
web:      uvicorn stayclose.main:app --host 0.0.0.0 --port $PORT --proxy-headers
worker:   stayclose worker
```

On serverless hosting, skip the worker and have a managed cron call `POST /tasks/tick` with `Authorization: Bearer $STAYCLOSE_TASKS_TOKEN` every minute. Production refuses to start without `STAYCLOSE_MASTER_KEY`, `STAYCLOSE_TASKS_TOKEN`, an `https` `STAYCLOSE_APP_BASE_URL` and SMTP email.

## Project layout

```
backend/
  stayclose/
    models.py          tables (see docs/architecture.md)
    relationships.py   resting? effective rhythm? next cursor? (one place for the rules)
    scheduling.py      pure time math: slots, quiet hours, cycles
    scheduler.py       plan → dispatch → housekeeping
    channels/          email, telegram, webpush
    services/          auth, contacts, catch-ups, invites, connections, privacy, users
    api/               JSON routes
    web/               server-rendered invite page
  alembic/             migrations
  tests/               pytest (real Postgres, frozen clock)
frontend/
  src/pages            Today, People, Person, Status, Settings, onboarding, auth
  src/components       UI kit, icons, the circle drawing, channels, connection panel
  public/fonts         Instrument Sans and Instrument Serif (SIL OFL), self-hosted
  public/sw.js         service worker (push + offline shell)
docs/                  architecture, threat model, decisions
```

## Out of scope for the MVP

These were deliberately left out, following the research doc: native apps, WhatsApp Business API reminders (a planned paid channel), contact import, AI-written messages, payments and groups. Before investing further, run the doc's cheap validation: a fake-door invite test with a kill criterion of under 20% acceptance. `stayclose metrics` reports exactly those numbers.
