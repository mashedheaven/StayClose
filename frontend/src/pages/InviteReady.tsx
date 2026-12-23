import { useState } from "react";
import { Navigate, useLocation, useParams } from "react-router";
import { Icon, type IconName, Rings } from "../components/icons";
import { Screen } from "../components/Layout";
import { useToast } from "../components/toast";
import { Avatar, BackLink, Button, Card, Field, LoadError, SectionTitle, Spinner, Textarea } from "../components/ui";
import { cx } from "../lib/cx";
import { firstName, formatLongDay } from "../lib/format";
import { useMe, usePerson } from "../lib/queries";
import { shareInvite, telegramShareUrl, whatsappShareUrl } from "../lib/reach";
import type { InviteCreated } from "../lib/types";

const PROMISES: { icon: IconName; shared: boolean; text: string }[] = [
  { icon: "eye", shared: true, text: "Whether you're “Open” or “Slow to reply”, and your one-line update" },
  { icon: "check", shared: true, text: "Catch-ups either of you logs" },
  { icon: "lock", shared: false, text: "Never your notes, when you were last online, or anyone else in your circle" },
  { icon: "shield", shared: false, text: "Never that you paused, left or blocked" },
];

/** Where the user sends the invite themselves, from their own messenger. */
export default function InviteReady() {
  const { id = "" } = useParams();
  const invite = (useLocation().state as { invite?: InviteCreated } | null)?.invite;
  const person = usePerson(id);
  const me = useMe();
  const toast = useToast();
  const [message, setMessage] = useState(invite?.share_text ?? "");

  if (!invite) return <Navigate to={`/people/${id}`} replace />; // opened without a link to send
  if (person.error && !person.data) return <Screen glow="dusk" nav><LoadError error={person.error} onRetry={() => void person.refetch()} /></Screen>;
  if (!person.data || !me.data) return <Screen glow="dusk" nav><Spinner /></Screen>;

  const name = firstName(person.data.display_name);
  // Whatever the user writes, the link must stay in the message.
  const text = message.includes(invite.url) ? message : `${message.trim()} ${invite.url}`.trim();
  const phone = person.data.reach?.kind === "whatsapp" ? person.data.reach.handle : null;
  const open = (url: string) => window.open(url, "_blank", "noopener,noreferrer");

  async function share() {
    const result = await shareInvite({ ...invite!, share_text: text });
    if (result === "unsupported") toast("Sharing isn't available here. Copy the message instead.");
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      toast(`Copied. Paste it into your chat with ${name}.`);
    } catch {
      toast("Couldn't copy here. Select the message and copy it yourself.");
    }
  }

  const canShare = typeof navigator.share === "function";
  return (
    <Screen glow="dusk" nav>
      <BackLink to={`/people/${id}`}>{person.data.display_name}</BackLink>
      <div aria-hidden className="mt-1.5 flex items-center">
        <Avatar name={person.data.display_name} size="lg" />
        <Rings size={30} className="-mx-0.5 text-sage" />
        <Avatar name={me.data.display_name} size="lg" />
      </div>
      <header className="flex flex-col gap-2">
        <h1 className="headline text-[2.375rem]">Your invite is ready</h1>
        <p className="text-lead text-muted">Send it yourself, in your own words. StayClose never messages anyone for you.</p>
      </header>

      <Card tone="sage" padding="p-5">
        <div className="flex flex-col gap-3.5">
          <Field label="Your message">
            {(field) => <Textarea id={field} rows={5} value={message} onChange={(e) => setMessage(e.target.value)} />}
          </Field>
          <div className="grid grid-cols-2 gap-2">
            {canShare && <Button onClick={share}><Icon name="share" /> Share…</Button>}
            <Button variant={canShare ? "tonal" : "primary"} className={cx(!canShare && "col-span-2")} onClick={copy}><Icon name="copy" /> Copy</Button>
            <Button variant="glass" onClick={() => open(whatsappShareUrl(text, phone))}><Icon name="chat" /> WhatsApp</Button>
            <Button variant="glass" onClick={() => open(telegramShareUrl(invite.url, text))}><Icon name="send" /> Telegram</Button>
          </div>
          <p className="flex items-center gap-1.5 text-fine text-faint">
            <Icon name="clock" size={15} /> The link works once and expires on {formatLongDay(invite.expires_at)}.
          </p>
        </div>
      </Card>

      <SectionTitle>What {name} sees if they say yes</SectionTitle>
      <Card>
        <ul className="flex flex-col gap-3">
          {PROMISES.map(({ icon, shared, text: line }) => (
            <li key={line} className="flex items-start gap-2.5 text-note">
              <Icon name={icon} size={17} className={cx("mt-0.5", shared ? "text-sage" : "text-faint")} /> {line}
            </li>
          ))}
        </ul>
      </Card>
    </Screen>
  );
}
