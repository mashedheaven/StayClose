import { useEffect, useRef } from "react";
import { useLocation } from "react-router";
import { Screen } from "../components/Layout";
import { BackLink, Card } from "../components/ui";
import { useConfig, useMe } from "../lib/queries";

/** The privacy policy, with the Data Protection Officer's contact at the end of it. /dpo opens
 * the same page at that card: PDPA asks for the contact to be easy to find. */
export default function Privacy() {
  const config = useConfig();
  const me = useMe();
  const officer = useRef<HTMLElement>(null);
  const { pathname } = useLocation();
  const toOfficer = pathname === "/dpo";
  useEffect(() => {
    if (toOfficer) officer.current?.scrollIntoView({ block: "center" });
  }, [toOfficer, config.data]);

  const days = config.data?.deletion_grace_days ?? 30;
  const sections = [
    ["What we store about you", "Your name, your email if you give one, your time zone and reminder settings, how you'd like to be reminded, and a log of your own status changes that only you can see."],
    ["What we store about the people you add", "Only what you type: a name, and optionally how you reach them and private notes, both encrypted with a key that belongs to your account. We use it only to remind you. We never contact anyone you add or tell them you added them."],
    ["Shared connections", "If you invite someone and they say yes, you each see the other's “Open” or “Slow to reply” status, an optional one-line update, and catch-ups either of you logs. Never each other's notes."],
    ["What we never do", "No ads. No selling or sharing data. No uploading your address book. No AI-written messages sent in your name."],
    ["Your choices", `Download everything or delete your account from Settings at any time. Deletion ends shared connections at once; everything else is erased after ${days} days.`],
    ["If something goes wrong", "If a data breach is likely to cause significant harm, or affects 500 or more people, we notify the PDPC within three days and tell affected people directly."],
  ];

  return (
    <Screen glow="meadow">
      <BackLink to={me.data ? "/settings" : "/"}>Back</BackLink>
      <header className="mt-2 flex flex-col gap-2">
        <p className="text-over text-sage-deep uppercase">Written for Singapore's PDPA first</p>
        <h1 className="headline text-[2.5rem]">Privacy, in plain words</h1>
      </header>
      <Card padding="px-5 py-0.5">
        <div className="divide-y divide-rule">
          {sections.map(([title, body]) => (
            <section key={title} className="flex flex-col gap-1.5 py-4.5">
              <h2 className="text-title font-bold">{title}</h2>
              <p className="text-body text-muted">{body}</p>
            </section>
          ))}
        </div>
      </Card>
      <section ref={officer} aria-label="Data Protection Officer">
        <Card tone="sage">
          <h2 className="text-over text-faint uppercase">Data Protection Officer</h2>
          <p className="mt-1 text-base leading-normal font-bold">{config.data?.dpo.name}</p>
          <a className="text-row font-semibold break-words text-sage-deep" href={`mailto:${config.data?.dpo.email}`}>{config.data?.dpo.email}</a>
          <p className="mt-2 text-fine text-muted">For access or correction requests, to withdraw consent, or to ask anything about your data.</p>
        </Card>
      </section>
    </Screen>
  );
}
