import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Icon, type IconName } from "../components/icons";
import { Screen } from "../components/Layout";
import { useToast } from "../components/toast";
import { Button, Card, Field, Input, LoadError, Notice, OptionCard, SectionTitle, Spinner } from "../components/ui";
import { api, errorMessage } from "../lib/api";
import { keys, useRefresh, useStatus } from "../lib/queries";
import type { Availability, Mode, StatusInfo } from "../lib/types";

const LIFE_UPDATE_MAX = 140;

const AVAILABILITY: { value: Availability; title: string; detail: string; icon: IconName }[] = [
  { value: "open", title: "Open to hearing from you", detail: "The default. Friends see a warm welcome.", icon: "smile" },
  { value: "slow", title: "Slow to reply right now", detail: "No explanation needed, and none is shown.", icon: "hourglass" },
];

const MODES: { value: Mode; title: string; detail: string; icon: IconName }[] = [
  { value: "active", title: "Active", detail: "Reminders as usual.", icon: "sun" },
  { value: "quiet", title: "Quiet", detail: "No reminders for you, and friends aren't nudged about you.", icon: "wind" },
  { value: "away", title: "Away", detail: "Everything rests, and nobody can accept your invites until you're back.", icon: "moon" },
];

const LINK = "font-bold text-sage-deep underline underline-offset-2";

export default function Status() {
  const status = useStatus();
  const client = useQueryClient();
  const refresh = useRefresh();
  const toast = useToast();
  // Only what's been changed here and not saved yet, so nothing that reloads the page's data can undo it.
  const [draft, setDraft] = useState<{ availability?: Availability; lifeUpdate?: string }>({});
  const availability = draft.availability ?? status.data?.availability ?? "open";
  const lifeUpdate = draft.lifeUpdate ?? status.data?.life_update ?? "";

  const saveStatus = useMutation({
    mutationFn: () => api.put<StatusInfo>("/api/me/status", { availability, life_update: lifeUpdate.trim() || null }),
    onSuccess: (data) => {
      client.setQueryData(keys.status, data);
      setDraft({});
      toast(data.visible_to_friends_by ? "Saved. Friends will see it within a day." : "Saved");
    },
  });
  const setMode = useMutation({
    mutationFn: (mode: Mode) => api.put<StatusInfo>("/api/me/mode", { mode }),
    onSuccess: (data) => {
      client.setQueryData(keys.status, data);
      void refresh();
    },
    onError: (e) => toast(errorMessage(e)),
  });

  if (status.isPending) return <Screen glow="hearth" nav><Spinner /></Screen>;
  if (!status.data) return <Screen glow="hearth" nav><LoadError error={status.error} onRetry={() => void status.refetch()} /></Screen>;
  const s = status.data;
  const mode = setMode.isPending ? setMode.variables : s.mode;
  const dirty = availability !== s.availability || (lifeUpdate.trim() || null) !== s.life_update;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (dirty) saveStatus.mutate();
  }

  return (
    <Screen glow="hearth" nav>
      <header className="flex flex-col gap-1.5">
        <h1 className="headline text-[2.625rem]">How are you doing?</h1>
        <p className="text-row text-muted">Share as much or as little as you like.</p>
      </header>

      <SectionTitle>What close friends see</SectionTitle>
      <form onSubmit={submit} className="flex flex-col gap-4">
        <div role="radiogroup" aria-label="What close friends see" className="flex flex-col gap-2">
          {AVAILABILITY.map((a) => <OptionCard key={a.value} name="availability" {...a} checked={availability === a.value} onChange={() => setDraft((d) => ({ ...d, availability: a.value }))} />)}
        </div>
        <Card>
          <div className="flex flex-col gap-3.5">
            <Field label="One-line life update (optional)" hint={`${lifeUpdate.length}/${LIFE_UPDATE_MAX}`}>
              {(id) => <Input id={id} maxLength={LIFE_UPDATE_MAX} value={lifeUpdate} onChange={(e) => setDraft((d) => ({ ...d, lifeUpdate: e.target.value }))} placeholder="Moving house this month" />}
            </Field>
            <div className="flex items-center gap-3">
              <Button type="submit" disabled={!dirty} busy={saveStatus.isPending}>Save</Button>
              <p className="flex-1 text-chip text-faint">Friends see changes within a day, so nobody can tie them to a moment.</p>
            </div>
            {saveStatus.error && <Notice tone="amber">{errorMessage(saveStatus.error)}</Notice>}
          </div>
        </Card>
      </form>
      <p className="flex items-start gap-2 text-fine text-muted">
        <Icon name="eye" size={16} className="mt-0.5" /> Only people you stay close with can see this. No “last seen”, no read receipts.
      </p>

      <SectionTitle>Your mode</SectionTitle>
      <p className="-mt-2 text-small text-muted">Never shown to friends. At most they see “Reminders resting”.</p>
      <div role="radiogroup" aria-label="Your mode" className="flex flex-col gap-2">
        {MODES.map((m) => <OptionCard key={m.value} name="mode" {...m} checked={mode === m.value} onChange={() => setMode.mutate(m.value)} disabled={setMode.isPending} />)}
      </div>

      <Card tone="sage" className="mt-2.5">
        <h2 className="flex items-center gap-2 text-base leading-[1.3] font-bold tracking-[-0.01em]">
          <Icon name="support" size={20} className="text-sage" /> Going through something hard?
        </h2>
        <p className="mt-1.5 text-note text-muted">You don't have to do it alone. Talking to someone can help.</p>
        <ul className="mt-2.5 flex flex-col gap-1 text-note">
          <li>Samaritans of Singapore, 24 hours: <a className={LINK} href="tel:1767">1767</a></li>
          <li>SOS CareText on WhatsApp: <a className={LINK} href="https://wa.me/6591511767" target="_blank" rel="noopener noreferrer">9151 1767</a></li>
          <li>Elsewhere: <a className={LINK} href="https://findahelpline.com" target="_blank" rel="noopener noreferrer">findahelpline.com</a></li>
        </ul>
      </Card>
    </Screen>
  );
}
