# Architecture

StayClose is deliberately small: one FastAPI web process, one worker process, one PostgreSQL database, and a static PWA served from the same origin. There is no Redis, no Celery and no queue service. Jobs, retries and data share one database, as the research doc recommends for a solo developer.

## Data model

```mermaid
erDiagram
  app_user ||--o{ tracked_contact : owns
  app_user ||--o{ reminder_channel : "is reminded via"
  app_user ||--o{ connection_member : "is one side of"
  connection ||--|{ connection_member : "has two"
  connection ||--o{ tracked_contact : "is linked from (one per member)"
  tracked_contact ||--o{ catch_up : logs
  tracked_contact ||--o{ reminder : "is reminded about"
  tracked_contact ||--o{ invite : "is invited from"
  connection ||--o{ nudge : carries
  app_user ||--o{ block : blocks
  app_user ||--o{ status_event : "audits (owner-only)"
```

| Table | Role |
|---|---|
| `app_user` | Account, time zone, digest time and frequency, quiet hours, visible status (`open` or `slow` plus a life update, with a *pending* change and the time it becomes visible), private `presence` (`active`, `quiet` or `away`), and the user's wrapped data key. |
| `tracked_contact` | **A user's private record of one person, and that user's reminder schedule for them.** Name, layer, rhythm, encrypted handle and notes, `last_catch_up_on`, `snoozed_until`, the scheduler cursor `next_due_at` (partial index `WHERE next_due_at IS NOT NULL`), and cycle bookkeeping. `connection_id` is set when the relationship is mutual. |
| `connection` | A consented two-sided relationship: `shared_cadence_days` (the slower preference), state, and an optional goodbye note. |
| `connection_member` | One person's side of a connection: preferred rhythm, `share_status`, `allow_nudges` (off by default), pause state, when they last sent a nudge, and `name_when_left`, the name the other person goes on seeing after they leave. |
| `catch_up` | One real-world catch-up: pending (from a tap) or confirmed. It is owned by the logger's tracked contact; `connection_id` marks it as shared, and `confirmed_by` records a merged second log. Entries stay in the shared log when their owner leaves, so the other person's history doesn't change, and move to that person if their contact is deleted. There is at most one pending question per person. |
| `reminder` | One planned reminder. `UNIQUE (tracked_contact_id, cycle_due_date)` is the idempotency key. It also stores `send_at`, the claim and send times, the channel and the outcome. |
| `invite` | `token_hash` (SHA-256 of a 128-bit token), expiry, opened, consumed, declined and revoked times. |
| `block`, `nudge`, `status_event`, `analytics_event` | Safety, signals, an owner-only audit log, and funnel events that carry ids only. |
| `user_session`, `action_token`, `passkey_credential`, `webauthn_challenge` | Auth. Every bearer secret is stored only as a hash. |

### Why the schedule lives on `tracked_contact`

The research doc proposed putting `next_due_at` on `connection_member`. This build gives **every** relationship, private or mutual, exactly one `tracked_contact` per user. Mutual connections need one anyway: private notes must stay private, and when a friend deletes their account the doc says you "fall back to [your] own private tracked contact". The per-user schedule therefore lives there, and `connection_member` holds only what that person has agreed to share. The result:

- one table to scan and one partial index;
- one idempotency key for reminders;
- one code path for single-player and mutual relationships;
- "fall back to private" is just `connection_id = NULL`, because the schedule is already in place.

## The relationship rules (`relationships.py`)

`Relationship(contact)` is the only place that answers three questions:

1. **Is it resting?** Possible reasons are: the owner is deleted, quiet or away; the connection ended or the other side left; either side paused (until a known time, or indefinitely); or the friend is quiet or away. The owner sees plain words for their own reasons. For everything else they see only "Reminders resting", never who or why.
   When the other person has left, the connection still reads as resting (forever) and your own pause still shows as yours, so leaving can't be told apart from an endless pause.
2. **What is the effective rhythm?** For private contacts it's the contact's own rhythm. For mutual ones it's `max(my_preference, shared)`, unless the other person allows nudges, in which case it's my own preference. Someone who has left counts as not allowing them, just as their switch reads.
3. **When is the next reminder?** It's the next unreminded *cycle* after the anchor (last catch-up plus rhythm, or later if snoozed), placed on a digest slot, and never earlier than the next upcoming slot.

Every mutation (catch-up, snooze, rhythm change, pause, presence, leave, block, time zone change) calls `reschedule()` on the affected contacts, so the worker only ever needs `WHERE next_due_at <= now()`.

### One order for locks

A change to a shared relationship reaches both people's contacts, so two friends acting at the same moment could each hold what the other needs. Everything therefore takes its locks in one order: **connections** (by id), then **contacts**, then what belongs to them (catch-ups, reminders, invites). Two rules are easy to miss:

- `get_owned(…, lock=True)` also locks connections the contact has *left*, because what its owner logged is still in the log the other person sees.
- Accepting an invite first takes an advisory lock on the pair, since two people can invite each other.

A clash that still gets through answers 409 and asks to try again. `test_concurrency.py` holds one row back to force each bad order, instead of hoping to hit it.

## Time: slots, cycles and quiet hours (`scheduling.py`)

All of this is pure functions with the clock passed in.

- **Slot:** the user's digest time on a given day, moved to the chosen weekday for weekly digests, then moved out of quiet hours (for example, a 23:30 digest inside 22:00–08:00 quiet hours goes out at 08:00 the next day). Slots are computed in the user's IANA zone and stored in UTC, so daylight-saving changes keep the local time.
- **Cycle:** cycle *k* starts on `anchor + k × rhythm`. A neglected relationship gets **one reminder per cycle**. The doc's "snooze floor" would have produced a new reminder every few days; cycles fix that.
- **Anchor:** `last_catch_up_on + rhythm`, or `snoozed_until` if that is later ("Not this week" sets it to today + 7).

## The worker (`scheduler.py`)

`tick(now)` runs every minute (`stayclose worker`, or a managed cron calling `POST /tasks/tick`).

**Plan.** Owners with due cursors are processed one per short transaction:

1. `pg_try_advisory_xact_lock(user)`. If another worker holds it, skip this user and pick them up next tick. A per-user lock is what keeps the "at most three people per digest" cap correct with several workers; row locks alone can't.
2. `SELECT … FROM tracked_contact WHERE owner_id = :u AND next_due_at <= now FOR UPDATE SKIP LOCKED`. A row the API is editing right now is simply picked up on the next tick.
3. Re-evaluate each contact. Resting contacts park their cursor (until the pause ends, or `NULL`); contacts whose slot hasn't arrived move their cursor to the slot. Someone with an open "Did you catch up?" question waits for the next slot, without using up the cycle.
4. Sort the rest by how overdue they are relative to their own rhythm, then by layer. Count today's reminders and plan the remaining room (up to 3) with `INSERT … ON CONFLICT DO NOTHING`. Planned contacts advance to the next cycle; the others wait for the next slot.
5. Nothing here counts as "ignored": only a delivered reminder can be (see Dispatch).

**Dispatch.** For each user with unclaimed reminders whose `send_at` has passed, under the same lock:

1. Skip anyone deleted, quiet or away. Postpone to the next slot if a digest already went out today, or this week for weekly digests.
2. Re-validate each reminder: caught up since? Now resting? Already reached out (pending catch-up)? If so, mark it skipped.
3. **Claim, commit, then send.** Delivery is at most once: a crash after claiming loses a gentle nudge rather than sending it twice. Claims left unsent for 15 minutes are marked `abandoned` by housekeeping. Once a digest is delivered, each person in it counts one unanswered reminder; logging a catch-up, reaching out or "Not this week" resets the count. After three delivered-and-unanswered reminders the next digest asks once: "Want to make this rhythm slower?" Reminders that never arrive (no channel, quiet or away) never count.
4. Build one digest listing the people, a "+N more" count, pending confirmations, undelivered "Thinking of you" signals (silent: they only ride along in a digest that is going out anyway), slower-rhythm suggestions and "You've caught up with N people this month 🌱". Send it through the user's channels in priority order; a permanently failing channel (push 404/410, bot blocked) is disabled and the next one is tried.

**Housekeeping** applies delayed status changes, ends expired pauses, drops pending catch-ups older than 7 days, marks abandoned claims, purges expired tokens and sessions, and hard-deletes accounts past the 30-day grace period.

## Delivery channels

| Channel | Notes |
|---|---|
| Web push | `pywebpush` + VAPID. Payload in Declarative Web Push format (`{"web_push": 8030, "notification": {…}}`), so Safari 18.4+ shows it without waking the service worker; other browsers hand it to `sw.js`, which reads the same JSON. iOS only allows push for Home Screen web apps, which the `/install` coach screen explains. Subscription endpoints must belong to a browser push service (no SSRF). An endpoint belongs to one account at a time, and signing out removes it. The API returns a hash of each endpoint so a browser can tell whether *it* is subscribed, without echoing the capability URL back. |
| Telegram | Bot API over `httpx`. Linking is a `t.me/<bot>?start=<one-time token>` deep link. Digests carry URL buttons (`wa.me`…) and callback buttons ("👍 Caught up", "Not this week", "Yes" or "Not yet" for pending catch-ups) handled by the webhook, which is authenticated with the secret-token header. |
| Email | SMTP in production. The `console` backend captures messages in `outbox_message`, so magic links can be clicked locally at `/dev/inbox`. |

## Auth and sessions

- **Magic links:** a 32-byte token, stored as SHA-256, single use, valid 15 minutes, rate-limited per address. The emailed link opens a page that redeems the token with a POST, so link scanners can't burn it. The request endpoint answers the same way whether or not an account exists.
- **Passkeys:** `py_webauthn` with discoverable credentials, single-use challenges in `webauthn_challenge`, sign-count checks, and the user handle checked against the stored credential.
- **Sessions:** a random cookie (`HttpOnly`, `SameSite=Lax`, `Secure` over https) stored hashed, with sliding 90-day expiry (extended at most weekly). A guest has no other way in, so theirs is worked out from a random value in the copy of the invite page they said yes on, using the master key: a second tap leads to the same account, and nobody can work it out from the page. The server never takes a session from a cookie it didn't set.
- **CSRF:** cookie-authenticated unsafe requests must carry our own `Origin`, or a matching `Referer`. The webhook and the tick endpoint are exempt because they use their own secrets.

## Encryption

Each user has a random 256-bit data key, stored wrapped with AES-256-GCM under a master key that exists only in the environment. Handles and notes are encrypted with the owner's key, and the row id and field name are bound in as associated data, so a ciphertext moved to another row fails to decrypt. A database dump or backup on its own reveals no handles or notes.

## Frontend

React 19, React Router, TanStack Query, Tailwind 4 and SimpleWebAuthn. Mobile-first: one phone-width column, a floating tab bar, bottom sheets on native `<dialog>` (centred on wide screens), safe-area insets, and no red anywhere. Reach-out buttons open the deep link synchronously inside the tap (so mobile browsers keep the user gesture) and log the pending catch-up with a `keepalive` request. The invite screen lets the user edit the message, then hands it to the Web Share API, WhatsApp, Telegram or the clipboard; StayClose never sends it. The server keeps only the link's hash, so the link itself travels in that tab's history state: a reload keeps it, and opening the screen without it goes back to the person.

When something can't be loaded, the screen says why and offers to try again; only a 401 counts as being signed out. The service worker (`public/sw.js`) keeps the app's page together with the files that page needs, and replaces both after a release, so the app still opens without a connection.

The look lives in three places:

- **`src/index.css`** holds every token (colour, type, radius, glass, glow) for light, dark, and "reduce transparency". Components name tokens, never raw colours.
- **`src/components/ui.tsx`, `icons.tsx` and `Layout.tsx`** are the kit: glass cards, buttons, fields, sheets, the design's own icon set, and the four light arrangements behind the glass.
- **`src/lib/circle.ts`** is the geometry for the drawing of your circle. It's pure maths with tests: people never overlap, avatars shrink as a ring fills, and a full ring ends in "+N".

Fonts are self-hosted in `public/fonts`, so no visitor's address ever reaches a font service. The server-rendered invite page uses the same files, colours and avatar tones in plain CSS, because it has no build step and must work without JavaScript. If you change a token, change it in both; a test on each side checks that the avatar colours still agree.
