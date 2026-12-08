import { useMutation } from "@tanstack/react-query";
import { Copy, Send, Share2 } from "lucide-react";
import { useState } from "react";
import { api, errorMessage } from "../lib/api";
import { firstName, formatDate } from "../lib/format";
import { useRefresh } from "../lib/queries";
import { shareInvite, telegramShareUrl, whatsappShareUrl } from "../lib/reach";
import type { InviteCreated, PersonDetail } from "../lib/types";
import { useToast } from "./toast";
import { Button, Card, Notice, Textarea } from "./ui";

/** The optional mutual upgrade. The user sends the link from their own messenger. */
export function InviteCard({ person }: { person: PersonDetail }) {
  const name = firstName(person.display_name);
  const refresh = useRefresh();
  const toast = useToast();
  const [invite, setInvite] = useState<InviteCreated | null>(null);
  const [message, setMessage] = useState("");

  const create = useMutation({
    mutationFn: () => api.post<InviteCreated>(`/api/people/${person.id}/invite`),
    onSuccess: (data) => {
      setInvite(data);
      setMessage(data.share_text);
      void refresh();
    },
  });
  const cancel = useMutation({
    mutationFn: () => api.del(`/api/people/${person.id}/invite`),
    onSuccess: () => {
      setInvite(null);
      void refresh();
    },
  });

  // Whatever the user writes, the link must stay in the message.
  const text = invite && !message.includes(invite.url) ? `${message.trim()} ${invite.url}` : message;
  const phone = person.reach?.kind === "whatsapp" ? person.reach.handle : null;

  async function nativeShare() {
    if (!invite) return;
    const result = await shareInvite({ ...invite, share_text: text });
    if (result === "unsupported") toast("Sharing isn't available here. Copy the link instead.");
  }

  async function copy() {
    if (!invite) return;
    try {
      await navigator.clipboard.writeText(text);
      toast("Copied. Paste it into your chat with " + name);
    } catch {
      toast("Couldn't copy here. Select the message above and copy it yourself.");
    }
  }

  if (invite) {
    return (
      <Card tone="sage">
        <h2 className="text-lg font-semibold">Your invite is ready</h2>
        <p className="mt-1 text-sm text-muted">Send it yourself, in your own words. StayClose never messages anyone for you.</p>
        <Textarea className="mt-3 bg-surface" value={message} onChange={(e) => setMessage(e.target.value)} aria-label="Invite message" />
        <div className="mt-3 flex flex-wrap gap-2">
          {typeof navigator.share === "function" && (
            <Button onClick={nativeShare}><Share2 className="size-4" aria-hidden /> Share…</Button>
          )}
          <a href={whatsappShareUrl(text, phone)} target="_blank" rel="noopener noreferrer" className="inline-flex min-h-11 items-center gap-2 rounded-full bg-surface px-5 font-semibold border border-line">
            WhatsApp
          </a>
          <a href={telegramShareUrl(invite.url, text)} target="_blank" rel="noopener noreferrer" className="inline-flex min-h-11 items-center gap-2 rounded-full bg-surface px-5 font-semibold border border-line">
            <Send className="size-4" aria-hidden /> Telegram
          </a>
          <Button variant="quiet" onClick={copy}><Copy className="size-4" aria-hidden /> Copy</Button>
        </div>
        <p className="mt-3 text-sm text-faint">The link works once and expires on {formatDate(invite.expires_at)}.</p>
      </Card>
    );
  }

  return (
    <Card>
      <h2 className="text-lg font-semibold">Stay close together</h2>
      {person.invite.state === "sent" ? (
        <>
          <p className="mt-1 text-muted">
            Invite sent. If {name} says yes, you'll both get gentle reminders. The link expires on{" "}
            {formatDate(person.invite.expires_at)}.
          </p>
          <Button variant="ghost" size="sm" className="mt-2 -ml-3" onClick={() => cancel.mutate()} busy={cancel.isPending}>
            Cancel the invite
          </Button>
        </>
      ) : person.invite.state === "cooldown" ? (
        <p className="mt-1 text-muted">
          That invite has expired. You can invite {name} again from {formatDate(person.invite.can_invite_after)}.
        </p>
      ) : (
        <>
          <p className="mt-1 text-muted">
            Invite {name} so you both get gentle reminders, and can see when the other is “Slow to reply”. Your notes stay
            private, and either of you can pause or leave without the other being told.
          </p>
          <Button className="mt-4" onClick={() => create.mutate()} busy={create.isPending}>
            Invite {name}
          </Button>
        </>
      )}
      {(create.error || cancel.error) && (
        <div className="mt-3"><Notice tone="warm">{errorMessage(create.error ?? cancel.error)}</Notice></div>
      )}
    </Card>
  );
}
