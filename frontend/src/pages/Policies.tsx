import type { ReactNode } from "react";
import { Link } from "react-router";
import { PlainLayout } from "../components/Layout";
import { Brand } from "../components/ui";
import { useConfig } from "../lib/queries";

function Doc({ title, children }: { title: string; children: ReactNode }) {
  return (
    <PlainLayout>
      <Link to="/">
        <Brand />
      </Link>
      <article className="rise mt-10 space-y-4 leading-relaxed text-muted [&_h2]:mt-8 [&_h2]:text-lg [&_h2]:font-semibold [&_h2]:text-ink [&_strong]:text-ink">
        <h1 className="font-serif text-4xl font-semibold tracking-tight text-ink">{title}</h1>
        {children}
      </article>
    </PlainLayout>
  );
}

export function Privacy() {
  const config = useConfig();
  return (
    <Doc title="Privacy, in plain words">
      <p>
        StayClose helps you keep in touch with people you care about. This page explains what we store, why, and what
        you can do about it. It's written for Singapore's Personal Data Protection Act (PDPA) first.
      </p>
      <h2>What we store about you</h2>
      <p>
        Your name, your email (if you give one), your time zone and reminder settings, how you'd like to be reminded (an
        email address, a Telegram chat, or a push subscription for this browser), and an audit log of your own status
        changes that only you can see.
      </p>
      <h2>What we store about the people you add</h2>
      <p>
        Only what you type: a name, and optionally how you reach them and private notes. Handles and notes are encrypted
        with a key that belongs to your account. We use this <strong>only to remind you</strong>. We never contact anyone
        you add, never tell them you added them, and never match phone numbers to find out who else uses StayClose.
        Removing a person deletes their record.
      </p>
      <h2>Shared connections</h2>
      <p>
        If you invite someone and they say yes, you each see the other's “Open” or “Slow to reply” status (if you both
        allow it), an optional one-line life update, and catch-ups either of you logs. You never see each other's notes.
        Status changes appear to friends after a random delay of up to a day. There is no “last seen”, no read receipts,
        and pausing, leaving or blocking is never announced.
      </p>
      <h2>What we never do</h2>
      <p>No ads. No selling or sharing data. No uploading your address book. No AI-written messages sent in your name.</p>
      <h2>Your choices</h2>
      <p>
        Download everything as JSON or delete your account from Settings at any time. Deletion ends shared connections
        immediately; everything else is permanently erased after a 30-day grace period, during which you can change your
        mind.
      </p>
      <h2>If something goes wrong</h2>
      <p>
        If a data breach is likely to cause significant harm, or affects 500 or more people, we notify the PDPC within
        three days of assessing it, and tell affected people directly when they could be harmed.
      </p>
      <h2>Contact</h2>
      <p>
        Our Data Protection Officer: {config.data?.dpo.name} ·{" "}
        <a className="text-sage underline" href={`mailto:${config.data?.dpo.email}`}>{config.data?.dpo.email}</a>
      </p>
    </Doc>
  );
}

export function Dpo() {
  const config = useConfig();
  return (
    <Doc title="Data Protection Officer">
      <p>
        Every organisation in Singapore appoints a Data Protection Officer under the PDPA. Contact ours for access or
        correction requests, to withdraw consent, or with any question about how StayClose handles personal data.
      </p>
      <div className="rounded-3xl border border-line bg-surface p-5">
        <p className="font-semibold text-ink">{config.data?.dpo.name}</p>
        <a className="text-sage underline" href={`mailto:${config.data?.dpo.email}`}>{config.data?.dpo.email}</a>
      </div>
      <p>
        Most things you can do yourself, instantly: download your data or delete your account in <Link className="text-sage underline" to="/settings">Settings</Link>.
      </p>
    </Doc>
  );
}
