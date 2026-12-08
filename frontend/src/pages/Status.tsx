import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Hourglass, LifeBuoy, Moon, Smile, Sun, Wind } from "lucide-react";
import { useEffect, useState } from "react";
import { useToast } from "../components/toast";
import { Button, Card, Field, Input, Notice, PageTitle, SectionTitle, Spinner } from "../components/ui";
import { api, errorMessage } from "../lib/api";
import { keys, useRefresh, useStatus } from "../lib/queries";
import type { Availability, Mode, StatusInfo } from "../lib/types";

const AVAILABILITY: { value: Availability; label: string; detail: string; icon: typeof Sun }[] = [
  { value: "open", label: "Open to hearing from you", detail: "The default. Friends see a warm welcome.", icon: Smile },
  { value: "slow", label: "Slow to reply right now ⏳", detail: "No explanation needed, and none is shown.", icon: Hourglass },
];

const MODES: { value: Mode; label: string; detail: string; icon: typeof Sun }[] = [
  { value: "active", label: "Active", detail: "Reminders as usual.", icon: Sun },
  { value: "quiet", label: "Quiet", detail: "No reminders for you, and friends aren't nudged about you.", icon: Wind },
  { value: "away", label: "Away", detail: "Everything rests, and nobody can accept your invites until you're back.", icon: Moon },
];

function OptionCard({ selected, onSelect, label, detail, Icon, name }: { selected: boolean; onSelect: () => void; label: string; detail: string; Icon: typeof Sun; name: string }) {
  return (
    <label className={`flex cursor-pointer items-start gap-3 rounded-3xl border p-4 transition ${selected ? "border-sage bg-sage-soft" : "border-line bg-surface hover:bg-sunken"}`}>
      <input type="radio" name={name} checked={selected} onChange={onSelect} className="sr-only" />
      <Icon className={`mt-0.5 size-5 shrink-0 ${selected ? "text-sage" : "text-faint"}`} aria-hidden />
      <span>
        <span className="block font-semibold">{label}</span>
        <span className="block text-sm text-muted">{detail}</span>
      </span>
    </label>
  );
}

export default function Status() {
  const status = useStatus();
  const client = useQueryClient();
  const refresh = useRefresh();
  const toast = useToast();
  const [availability, setAvailability] = useState<Availability>("open");
  const [lifeUpdate, setLifeUpdate] = useState("");

  useEffect(() => {
    if (status.data) {
      setAvailability(status.data.availability);
      setLifeUpdate(status.data.life_update ?? "");
    }
  }, [status.data]);

  const saveStatus = useMutation({
    mutationFn: () => api.put<StatusInfo>("/api/me/status", { availability, life_update: lifeUpdate.trim() || null }),
    onSuccess: (data) => {
      client.setQueryData(keys.status, data);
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

  if (status.isPending) return <Spinner />;
  if (status.error) return <p className="py-16 text-center text-muted">{errorMessage(status.error)}</p>;
  const s = status.data;
  const dirty = availability !== s.availability || (lifeUpdate.trim() || null) !== s.life_update;

  return (
    <div>
      <PageTitle subtitle="Share as much or as little as you like.">How are you doing?</PageTitle>

      <SectionTitle>What close friends see</SectionTitle>
      <div className="grid gap-2">
        {AVAILABILITY.map((a) => (
          <OptionCard key={a.value} name="availability" selected={availability === a.value} onSelect={() => setAvailability(a.value)} label={a.label} detail={a.detail} Icon={a.icon} />
        ))}
      </div>
      <Field label="One-line life update (optional)" hint={`${lifeUpdate.length}/140 · e.g. “Moving house this month 📦”`}>
        {(id) => <Input id={id} maxLength={140} value={lifeUpdate} onChange={(e) => setLifeUpdate(e.target.value)} placeholder="What's going on with you?" />}
      </Field>
      <Button className="mt-4" onClick={() => saveStatus.mutate()} disabled={!dirty} busy={saveStatus.isPending}>Save</Button>
      {saveStatus.error && <div className="mt-3"><Notice tone="warm">{errorMessage(saveStatus.error)}</Notice></div>}
      {s.visible_to_friends_by && (
        <p className="mt-3 text-sm text-muted">
          Friends will see this within a day. The delay is deliberate, so nobody can tie a change to a particular moment.
        </p>
      )}
      <p className="mt-3 text-sm text-faint">
        Only people you stay close with can see this, and you can hide it from anyone. There's no “last seen” and no read
        receipts.
      </p>

      <SectionTitle>Your mode</SectionTitle>
      <p className="-mt-1 mb-3 text-sm text-muted">Never shown to friends. At most they see “Reminders resting”.</p>
      <div className="grid gap-2">
        {MODES.map((m) => (
          <OptionCard key={m.value} name="mode" selected={s.mode === m.value} onSelect={() => setMode.mutate(m.value)} label={m.label} detail={m.detail} Icon={m.icon} />
        ))}
      </div>

      <Card tone="sage" className="mt-8">
        <h2 className="flex items-center gap-2 font-semibold"><LifeBuoy className="size-5 text-sage" aria-hidden /> Going through something hard?</h2>
        <p className="mt-1 text-[0.95rem] text-muted">You don't have to do it alone. Talking to someone can help.</p>
        <ul className="mt-3 space-y-1.5 text-[0.95rem]">
          <li>Samaritans of Singapore, 24 hours: <a className="font-semibold text-sage underline" href="tel:1767">1767</a></li>
          <li>SOS CareText on WhatsApp: <a className="font-semibold text-sage underline" href="https://wa.me/6591511767" target="_blank" rel="noopener noreferrer">9151 1767</a></li>
          <li>Elsewhere: <a className="font-semibold text-sage underline" href="https://findahelpline.com" target="_blank" rel="noopener noreferrer">findahelpline.com</a></li>
        </ul>
      </Card>
    </div>
  );
}
