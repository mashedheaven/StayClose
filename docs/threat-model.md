# Threat model

StayClose holds a sensitive kind of data: who matters to whom, and how people are feeling. The design goal is that the app can never become a tool for pressure or surveillance between people, and that a breach of the server reveals as little as possible.

## Assets

1. The social graph: who tracks whom, and who is connected to whom.
2. Private notes and contact handles.
3. Status and mode: "slow to reply", life updates, quiet or away.
4. Accounts and sessions.
5. Reminder channels: email addresses, Telegram chat ids, push subscriptions.

## Actors

- **A controlling partner or ex** with a legitimate connection, who wants to pressure or monitor.
- **An invite spammer** who wants to reach people or confirm that they use the app.
- **An outsider** attacking the web app: CSRF, XSS, SSRF, token theft or account takeover.
- **Someone with a copy of the database**: a leaked backup, or a curious operator.

## People-to-people abuse

| Threat | Mitigation |
|---|---|
| Using nudges to apply pressure | "Thinking of you" is off by default, and **only the recipient** can turn it on, per connection. It's limited to one per rhythm period and delivered silently: shown in the app and folded into a digest that is going out anyway, never sent as a push. A signal waits while the recipient has paused the connection, never arrives once the connection has ended, and is always labelled with the recipient's own name for the sender. |
| Monitoring someone through their status ("you were Open but didn't reply") | No "last active", no read receipts, no "seen your nudge". Status changes become visible after a **random delay of up to 24 hours**. Only two visible states exist, and "Need space" and "Off the grid" are never shown. Each connection can hide status entirely. |
| Learning that someone paused, left or blocked | Pausing is invisible: the other side sees "Reminders resting", with no end date and never who or why (only your *own* pause ever shows a date). Leaving and blocking look like a pause that never ends: the connection panel stays, your own settings, pauses and rhythm changes keep working, the shared catch-up history stays as it was, and "Thinking of you" reads as switched off. Nothing the person who left does later shows either: not a catch-up, a new name, or removing the other. A goodbye note is sent only if the first person to leave writes one. |
| Learning whether an invite was opened, declined or blocked | Every answer the inviter can get is the same whichever it was. The app says "Invite sent" until the invite expires, then the same 90-day wait, counted from expiry. Their own link keeps working until then too, even after a decline or a block, because they can open it themselves, signed in or in a private window. Cancelling has the same result in every case. |
| Getting out of an unsafe situation fast | One-tap block: silent, ends the connection wherever it's tapped (even on an old invite page), can't be undone by the blocked person, revokes your invites to them, deletes their pending signals, and makes any invite from them show "This invite isn't available". "Leave all shared connections" works like a breakup tool. Away mode rests everything and stops your invites from being accepted. |
| Being nudged about someone who wants distance | The shared rhythm is the slower one. A friend in quiet or away mode stops everyone's reminders about them. "Never send 'Alex is overdue' to Alex because of Jamie's settings": every reminder is computed only from the recipient's own side. |
| Someone struggling | The status screen links to support resources (Samaritans of Singapore 1767, SOS CareText, findahelpline.com). There is deliberately no crisis detection. |

## Invite abuse

| Threat | Mitigation |
|---|---|
| Spam | At most 10 open invites per user; tokens expire after 7 days and work once; 90-day wait per contact after an invite runs out unaccepted. At most three links per contact in any 90 days, so cancelling and sending again doesn't get round it. |
| Messaging non-users | StayClose never contacts anyone who hasn't signed up. The user sends the link from their own messenger, which keeps PDPA purpose limits intact and avoids Singapore DNC rules for server-sent messages. |
| Finding out who uses StayClose, or that you're blocked | No address-book upload, no phone-number matching. Invite pages return the identical neutral page and status (404, "This invite isn't available") for unknown tokens, blocked viewers, and inviters who are away or deleted. |
| Hijacking a forwarded link | Tokens are single-use and consumed inside a transaction (`SELECT … FOR UPDATE`). A replayed accept gets 409. Declining doesn't end a link early (that would reveal the decline), so it stays usable for the rest of its week. |
| Inflated funnel numbers | Link-preview crawlers (WhatsApp, Telegram and others) are excluded from "opened". |

## Web application threats

| Threat | Mitigation |
|---|---|
| CSRF | Cookie-authenticated unsafe methods must carry our `Origin`, or a matching `Referer`. `SameSite=Lax` cookies. Requests with `Origin: null` are refused. |
| XSS | React escapes by default. Server-rendered invite pages use Jinja autoescaping and a strict CSP (`default-src 'none'`, nonce-only scripts and styles). The production SPA is served with `script-src 'self'`. |
| Token leakage | Invite pages send `Referrer-Policy: same-origin` and `Cache-Control: no-store`, and are `noindex`. All tokens (sessions, magic links, invites, Telegram links, WebAuthn challenges) are stored only as hashes or are single-use. |
| Link scanners burning magic links | The emailed link opens a page; the token is redeemed only by a POST when the person taps "Sign in". |
| Account enumeration | The magic-link request returns `202 {"ok": true}` regardless, and rate limiting is silent. |
| Passkey phishing and replay | `py_webauthn` checks the origin and RP ID, challenges are single-use and expire after 5 minutes, sign counts are verified, and the user handle must match the stored credential. |
| SSRF through push subscriptions | Endpoints must be `https` on the default port and belong to a browser push service: `fcm.googleapis.com`, `updates.push.services.mozilla.com`, `web.push.apple.com` or `*.notify.windows.com` (not any `*.googleapis.com` host). |
| Shared devices | Signing out removes this browser's push subscription from your account and cancels it, and signing in clears anything an earlier account left in the tab. A push endpoint or a Telegram chat belongs to one account at a time: whoever connects it last gets it, so nobody keeps receiving someone else's reminders. Guests are warned before signing out, and the last way into an account (a guest's only passkey) can't be deleted. |
| Pre-hijacking an account through "add your email" | The confirmation email says plainly that it adds the address to a StayClose account and to ignore it if you didn't ask, so it can't pass for an ordinary sign-in link. An account waiting to be deleted counts as signed out on invite pages. |
| Forged Telegram updates | The webhook requires the `X-Telegram-Bot-Api-Secret-Token` secret (constant-time compare). Callback actions resolve the user from the linked chat id and act only on that user's own contacts. |
| Scheduler endpoint abuse | `/tasks/*` requires a bearer token (constant-time compare). Production refuses to start without one. |
| Clickjacking | `X-Frame-Options: DENY` and `frame-ancestors 'none'`. |
| Secrets and personal data in logs | The worker doesn't log the addresses it calls, because Telegram's contain the bot token. A push that can't be sent is logged without its endpoint, and a database error without the values the statement was called with. |

## Data at rest

- Handles and notes are encrypted with a per-user data key wrapped by a master key that lives only in the environment. A database dump alone reveals neither. AAD binds each ciphertext to its row and field.
- Analytics events carry ids, never names or text, and `user_id` is set to `NULL` when an account is deleted.
- Deletion ends shared connections immediately; everything else is hard-deleted after 30 days.

**Not claimed:** because wrapped data keys sit in the same database, deleting an account is not cryptographic erasure of older backups that also hold the master key. Rotate backups accordingly.

## Compliance notes (Singapore PDPA)

- A DPO contact is published in the app (`STAYCLOSE_DPO_*`), as s11(3) requires of every organisation.
- Data about non-users rests on the personal/domestic-purposes exception: it's used only for the user's own reminders, never to contact the person, match numbers or market.
- Breach response: notify the PDPC within 3 calendar days of assessing a breach as notifiable (likely significant harm, or 500 or more people), and tell affected individuals when harm is likely. Keep an incident runbook.
- Still to do before a real launch: a short legal review, data-processor agreements with the hosting and email providers, documentation for transfers outside Singapore, and a retention schedule. The research doc flags these as not yet verified against the statute.

## Residual risks and future work

- Rate limiting is per address for magic links only. Add IP-level throttling at the edge (proxy or CDN) before launch.
- Guest accounts live in one browser until the person adds an email or passkey; the app nudges them to do so.
- Push notification content is visible on lock screens. Digests contain first names only, and users can choose email or Telegram instead.
- A careful observer could notice a friend's status line and "Thinking of you" disappearing at the same moment their reminders start resting. Each also happens on its own (hiding your status, switching signals off, pausing), so it suggests a leave without proving one. Showing a frozen copy of the leaver's status would hide even that, at the cost of storing a snapshot.
- Deleting an account (as opposed to leaving) removes the catch-ups only that person logged from friends' history, as the research doc asks. Ones both people logged stay with the friend.
