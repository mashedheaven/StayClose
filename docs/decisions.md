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
| Ignored invites: no re-invite for 90 days | The wait counts from **expiry**, for declined and ignored invites alike. Cancelling never starts it, but only three links per person fit in any 90 days. | If a decline started the clock early, the inviter could tell decline from ignore. If cancelling cost more once a link had been opened, it would work as a read receipt. The limit keeps cancelling from becoming a way round the wait. |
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

## The redesign

The interface follows a design canvas: 24 screens, drawn at phone size, in light. It's built to match, with these deliberate differences:

| On the canvas | In the app | Why |
|---|---|---|
| Light only | Light as drawn, plus a dark version in the same language | The app already followed the device's theme. Text meets the WCAG AA contrast minimum in both (4.5:1, or 3:1 for large text), measured where it actually sits on every screen, sheet and invite page. |
| Fonts from Google | The same fonts, self-hosted | The privacy page says we share nothing, and the app's security policy only allows its own files. |
| "What Maya sees when they open it" | "What Maya sees if they say yes" | Opening an invite reveals only who sent it. Status and catch-ups are shared after accepting. |
| Reminder channels show "On" | "On" opens test, turn off, use first and remove | The canvas had no way to turn a channel off, which every email digest promises. |
| Privacy text on the people you add | Adds "We use it only to remind you" | The purpose limit is a PDPA commitment the previous policy made. |
| Rose button text `#a1435b` | `#973a52` | 4.3:1 on its own tint, just under the 4.5:1 minimum. |
| Small labels in `#6f665d` directly on the glows, and on the tab bar | The next shade, `#5a524b` | They dropped to 3.8:1 over a glow's centre, and to 3.6:1 when a dark button scrolled beneath the bar. On cards they're unchanged. |
| "Here is what the link opens", after asking for a sign-in link | Left out | It only steps through the prototype; the real page needs the link from the email. |

It also changed some behaviour:

- **Reminders name people.** A notification reads "Maya and Arjun might enjoy hearing from you", exactly as onboarding previews it, instead of "2 people might love to hear from you".
- **A pause ends on the day it says.** "For two weeks" now means back in 14 days; it used to be 15.
- **WhatsApp contacts get a video call button.** Like the voice note, it opens the chat, where the call is one tap away.

## Found while checking the redesign

The invite page promises that the inviter won't be told if you say "Not now", and that nobody sees whether you've read anything. Two things broke that, both since the first version:

16. **A declined invite gave itself away.** Its link switched to "This invite has expired" at once, and the inviter holds that link too. Opening it showed that the friend had declined or blocked them, while the app still said "Invite sent". A declined link now works until it expires, which also leaves room for a change of mind.
17. **Cancelling an invite worked as a read receipt.** Once the link had been opened, the inviter had to wait 90 days to send another; before that, they could send one straight away. Cancelling now always allows a new link, up to three per person in any 90 days.

The tests compare everything an inviter can see (the app, their own link, and that link in a private window) after the friend ignores, opens, declines or blocks it.

## Found while testing everything end to end

Every screen was used in a real browser: in light and dark, offline, on slow networks, and with the clock moved through six weeks of reminders. Every endpoint was fed awkward input, and several clients used the same accounts at once. Fixes in the backend and in the frontend's shared code have regression tests. Fixes inside a screen were only checked in the browser, because the frontend has no component tests.

**Privacy promises that leaked**

18. **Leaving showed in what came next.** Catch-ups logged after leaving still reached the other person's history, and so did a new name or the contact being removed. Changing the rhythm, logging a catch-up or reading the export also gave an ended connection away. The shared log now stays as it was, under the name the person had when they left. A test tries everything the other person can do next, after every way of leaving, and compares it with an endless pause.
19. **The next person on a shared browser saw the last one's friends** for a moment after signing in with a passkey. Signing in now clears whatever an earlier account left in the tab.
20. **Blocking didn't always end the connection.** From an invite left open in another tab, the block was saved while the two stayed connected.
21. **The Telegram bot's token was in the worker's logs.** The address of every request was logged, and Telegram's addresses contain the token.

**Things that got lost or stuck**

22. **Catch-ups both people had logged could vanish** for one of them after leaving, deleting an account, restoring it or staying close again. Each person now keeps what they logged.
23. **Restoring a deleted account left people stuck** in a connection that had ended: resting for good, and impossible to invite again. Migration `0002` also releases anyone already stuck.
24. **Requests from both sides could deadlock**, and one of them failed: two friends logging the same catch-up, or someone being removed while the worker wrote about them. Everything now takes its locks [in one order](architecture.md#one-order-for-locks).
25. **Two requests at the same moment could trip over each other.** Two people accepting each other's invites ended up connected twice, and when someone new opened two sign-in links at once, one of them failed.
26. **Tapping "Stay close" twice could lock a guest out.** On a slow connection the browser threw away the answer to the first tap, and with it the guest's only way into the account it had just made. The second tap then said the invite was already used. An answer that got lost on the way did the same. Trying again from the same page now leads back to that account.

**Catch-ups and reminders**

27. **"Did you catch up?" piled up**, one question per tap, and stayed after the catch-up was logged. There's now one question per person, and logging a catch-up answers it. Pressing "Caught up" twice counts once.
28. **Reaching out just before the digest used up the whole cycle's reminder.** Now it only puts the reminder off, because the answer may be "Not yet".
29. **"+N more in the app" didn't match the app**, and was missing from HTML emails.

**In the browser**

30. **No connection looked like being signed out.** Reloading while offline, or while the server had trouble, led to the sign-in page, and buttons pressed offline spun forever. Screens now say what's wrong and offer to try again.
31. **After a new release, the app opened offline as a blank page.** The stored page was never updated, but the files it needs were. The two are now kept together.
32. **Settings said one thing and did another.** Choosing the same hour for both ends of quiet hours silently switched them off, and a reminder time inside quiet hours was shown as if reminders would arrive then.
33. **"This link has expired" was sometimes wrong.** It flashed by after tapping "Sign in", and appeared when the link just couldn't be checked.
34. **Notifications that had stopped working couldn't be turned on again**, because the browser kept handing back the same dead subscription. Turning them on now always starts afresh.
35. **Smaller ones:** changing mode wiped a half-written life update; logging a catch-up failed when the phone's date was ahead of the account's time zone; a bad `next` address, or any unexpected error, left a blank page; signing out in another tab led to a dead end; switches lagged on slow networks; very long names were cut off on small phones.

**Operations**

36. **`stayclose migrate` failed in the Docker image**, which couldn't find its own migrations, and with a `%` in the database password. GitHub Actions now runs the migrations and the worker from the image it builds.
37. **People in India or Vietnam could get stuck on the welcome screen** when the app ran from the Docker image. Some browsers there report older zone names (`Asia/Calcutta`, `Asia/Saigon`) that the slim image doesn't include. `tzdata` is now a dependency.
38. **Smaller hardening:** line breaks and NUL characters in names, malformed push subscriptions, unreachable push services and odd paths no longer cause errors; a missing asset is a 404 instead of the app's page; `telegram-poll` survives timeouts; and a trailing slash in `STAYCLOSE_APP_BASE_URL` no longer breaks links.

## Not built (by design, per the doc's MVP scope)

Native apps or a Capacitor wrapper, WhatsApp Business API reminders, contact import (the Contact Picker is Android-only anyway), AI, payments and groups. Before building more, run the doc's validation: the fake-door invite test (kill criterion: under 20% acceptance), the concierge Telegram bot, and a price test. `stayclose metrics` reports the funnel those tests need.
