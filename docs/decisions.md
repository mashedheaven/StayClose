# Decisions and departures from the research doc

The research write-up was the spec. This page records where the build follows it, where it deliberately departs, and the bugs that testing caught along the way.

## Followed as recommended

- **Single-player first, mutual as an optional upgrade.** Tracked contacts never notify anyone; the invite is a one-tap link the user sends themselves.
- **FastAPI + Postgres + React PWA**, with a **Postgres-backed scheduler** (no Celery or Redis), `SKIP LOCKED`, idempotent reminder rows and an injected clock with time-travel tests.
- **Web push + email + Telegram** (WhatsApp later), the Declarative Web Push payload, and an iOS Home Screen coach screen.
- **Dunbar layers drive rhythms** (inner ≈ 7 days, close ≈ 30, wider ≈ 90, keep in touch ≈ 365), with a **free-tier cap of 15**.
- **Visible status is only "Open" or "Slow to reply"** plus a one-line update. Quiet and away are never shown.
- **Quiet mode, fixed:** you get no reminders, *and* friends aren't nudged about you (the doc's item 5).
- **No streaks, scores, feeds, read receipts, last-active times, or AI-written messages.** "Not this week" asks for no reason. Copy is autonomy-supportive and voice-first, with the Liu et al. reassurance line.
- **North star:** the share of relationships caught up within their rhythm, counting only *confirmed* catch-ups. Taps are reported separately.
- **PDPA:** a DPO page, no messages to non-users, no contact upload, export and delete.

## Deliberate departures

| Doc said | Built instead | Why |
|---|---|---|
| Per-side `next_due_at` on `connection_member` | Per-user schedule on `tracked_contact`, which every relationship has. Per-side *settings* stay on `connection_member`. | Every member needs a private tracked contact anyway (notes, and falling back on account deletion). One scan, one index, one idempotency key, one code path. See [architecture.md](architecture.md#why-the-schedule-lives-on-tracked_contact). |
| After sending, `next_due_at = now() + snooze_floor` (e.g. 3 days) | Reminder **cycles**: at most one reminder per `anchor + k × rhythm`. | With a snooze floor, a neglected weekly friend would get a reminder every 3 days, against the doc's own "one reminder per relationship per cycle". |
| Contact-level `FOR UPDATE SKIP LOCKED` | A per-user advisory lock (try, skip) plus contact-level `FOR UPDATE SKIP LOCKED`. | Row locks alone let two workers each plan three reminders for the same user, breaking the per-digest cap. A test runs four concurrent planners to prove the cap holds. |
| "Record the result from the provider" | Claim, commit, then send (at most once), plus re-validation at send time. | For gentle nudges, losing one on a crash beats sending one twice. Re-validation drops reminders for people you caught up with, or already reached out to, after planning. |
| One reminder whenever something falls due | Reminders land on the user's **digest slot** (a chosen time, daily or weekly, moved out of quiet hours), at most one digest per day, at most three people. | The doc asks to batch a user's reminders into a single message and to respect quiet hours. A slot model does both and keeps reminders at a predictable, chosen time. |
| Pause "sets every membership to paused" when away | Away is checked at evaluation time instead of rewriting member rows. | Coming back restores each connection's own pause state; the effect for friends is identical ("Reminders resting"). |
| Ignored invites: no re-invite for 90 days | The cooldown counts from **expiry** for both declined and ignored invites. Cancelling an unopened invite has no cooldown. | If a decline started the clock early, the inviter could tell decline from ignore. Cancelling a link that was never seen (for example, sent to the wrong chat) shouldn't penalise anyone. |
| Fixed session length | Sliding 90-day sessions, extended at most once a week. | The app is meant to be opened a few times a month, so a fixed expiry would sign people out of a working PWA. |
| `citext` email column | Emails lower-cased in the app, with a unique constraint. | Same behaviour, with no database extension needed. |

## Bugs that testing caught

1. **Quiet hours could swallow every reminder.** With a digest time inside quiet hours (for example 23:30 with 22:00–08:00), each day's slot spills into the next morning. The slot search began at the instant's own date and skipped the spilled-over slot, so the cursor slid forward a day at a time and nothing was ever sent. It was caught by a time-zone time-travel test; the search now starts a day early.
2. **`next_slot_after` skipped a day.** Fixing the first bug exposed a second: the search jumped past a spilled slot's own date. Both are now pinned by a regression test and by a brute-force comparison over 400 random time zones, digest times and quiet hours.
3. **Real browsers couldn't accept invites.** The invite page sent `Referrer-Policy: no-referrer` to protect its token. Under that policy browsers send `Origin: null` on the page's own form POSTs, so the CSRF check rejected every acceptance. The test client always sent a proper `Origin`, so only a manual browser run-through showed it. The page now uses `same-origin`, and tests assert both the header and that `Origin: null` is refused.
4. **Sessions expired under light use.** A 90-day simulation showed a user who opens the app rarely being signed out, which led to the sliding sessions above.

## Found in the review pass

A second, line-by-line review against the doc's promises turned up these. Each now has a regression test.

**Privacy promises that leaked**

5. **Leaving could be detected.** When the other person left, the connection panel vanished and settings changes failed with "This connection has ended", unlike any pause. Now the remaining person's controls keep working, the shared history stays put, and "Thinking of you" reads as switched off.
6. **A friend's pause end date was shown** ("Reminders resting until 1 Apr") and sent in the API, which told you who paused and for how long. Worse, your *own* pause date disappeared when your friend had paused open-endedly. Only your own pause ever shows a date now.
7. **"Thinking of you" signals outlived the connection.** Signals still appeared after a connection ended, or while the recipient had paused it, sometimes labelled with the sender's chosen name. They now wait out a pause, vanish when a connection ends, and always use the recipient's own name for the sender.
8. **Shared devices kept the old account's push.** Signing out left the browser subscribed, so the next person on a family iPad would keep seeing the previous user's reminders (with their friends' names). Signing out now removes the subscription; an endpoint or Telegram chat belongs to the last account that connected it.

**Correctness**

9. **Undelivered reminders counted as ignored.** A guest with no channel was offered "a slower rhythm?" for reminders they never received. Only delivered reminders count now.
10. **"Caught up with N people" missed catch-ups the friend logged** in a shared connection.
11. **"Leave all shared connections" skipped ones the other person had already ended**, leaving them resting forever. Accepting a fresh invite from the same person also created a duplicate; it now reuses the earlier record, with your notes.
12. **"A little slower" jumped to rhythms the app couldn't display** (weekly went straight to monthly, and doubling produced values like 28 or 120 days that the pickers didn't list). It now steps through the offered rhythms.
13. **Email reminders couldn't be turned off**, even though every digest said they could. Each channel now has an on/off switch.

**Operations**

14. **The Docker build would have broken.** With no `.dockerignore`, `COPY frontend/ ./` would copy a macOS `node_modules` over the Linux one. GitHub Actions now runs the tests, builds the image and smoke-tests it.
15. **Smaller hardening:**
    - production refuses a malformed master key or half-set Telegram/VAPID settings;
    - the push allow-list names exact push hosts;
    - `HEAD` works for health checks;
    - email carries `Date`/`Message-ID` headers;
    - the add-your-email confirmation no longer reads like a sign-in link.

## Not built (by design, per the doc's MVP scope)

Native apps or a Capacitor wrapper, WhatsApp Business API reminders, contact import (the Contact Picker is Android-only anyway), AI, payments and groups. Before building more, run the doc's validation: the fake-door invite test (kill criterion: under 20% acceptance), the concierge Telegram bot, and a price test. `stayclose metrics` reports the funnel those tests need.
