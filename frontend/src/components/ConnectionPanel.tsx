import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router";
import { api, errorMessage } from "../lib/api";
import { firstName, formatLongDay, inDays, isoDate, rhythmLabel, rhythmOptions } from "../lib/format";
import { keys, useRefresh } from "../lib/queries";
import type { ConnectionInfo, PersonDetail } from "../lib/types";
import { Icon } from "./icons";
import { useToast } from "./toast";
import { Button, Card, Field, Notice, OptionCard, Rule, Select, Sheet, SheetActions, Textarea, Toggle } from "./ui";

const PAUSES = [
  { value: "14", days: 14, label: "For two weeks" },
  { value: "30", days: 30, label: "For a month" },
  { value: "90", days: 90, label: "For three months" },
  { value: "open", days: null, label: "Until I resume" },
];

export function ConnectionPanel({ person }: { person: PersonDetail }) {
  const conn = person.connection!;
  const name = firstName(person.display_name);
  const client = useQueryClient();
  const refresh = useRefresh();
  const toast = useToast();
  const navigate = useNavigate();
  const [sheet, setSheet] = useState<"pause" | "leave" | "block" | null>(null);
  const [pauseFor, setPauseFor] = useState("30");
  const [keepPrivate, setKeepPrivate] = useState(true);
  const [goodbye, setGoodbye] = useState("");
  const close = () => setSheet(null);

  const base = `/api/connections/${conn.id}`;
  const call = useMutation({
    mutationFn: ({ path, body }: { path: string; body?: object }) => api.post(path, body ?? {}),
    onSuccess: () => refresh(),
    onError: (e) => toast(errorMessage(e)),
  });
  // A switch moves as soon as it's tapped: waiting for a slow network feels like it didn't work.
  // Once the save is done, or has failed, the page shows what the server has.
  const change = useMutation({
    mutationFn: ({ body }: { body: object; shown: Partial<ConnectionInfo> }) => api.patch(base, body),
    onMutate: async ({ shown }) => {
      await client.cancelQueries({ queryKey: keys.person(person.id) });
      client.setQueryData<PersonDetail>(keys.person(person.id), (now) => now?.connection ? { ...now, connection: { ...now.connection, ...shown } } : now);
    },
    onError: (e) => toast(errorMessage(e)),
    onSettled: () => refresh(),
  });

  if (!conn.active) return null; // you left: nothing here is yours to manage any more

  function confirmPause() {
    const days = PAUSES.find((p) => p.value === pauseFor)?.days;
    // The server rests reminders *through* this date, so they're back the morning after it.
    const body = days ? { until: isoDate(inDays(days - 1)) } : {};
    call.mutate({ path: `${base}/pause`, body }, { onSuccess: () => { close(); toast("Reminders are resting"); } });
  }

  function confirmLeave() {
    call.mutate(
      { path: `${base}/leave`, body: { keep_private: keepPrivate, goodbye_note: goodbye.trim() || null } },
      { onSuccess: () => { close(); if (!keepPrivate) navigate("/people", { replace: true }); } },
    );
  }

  function confirmBlock() {
    call.mutate({ path: `${base}/block` }, { onSuccess: () => { close(); toast(`${name} is blocked. They won't be told.`); } });
  }

  return (
    <Card padding="p-5" className="mt-2.5">
      <div className="flex flex-col gap-3.5">
        <h2 className="text-lg leading-[1.3] font-bold tracking-[-0.01em]">Staying close together</h2>
        <p className="text-note text-muted">You both agreed to this. Here's what you share with {name}.</p>

        <Field label="Your rhythm" hint={`You both use the slower of your two rhythms: ${rhythmLabel(conn.shared_cadence_days).toLowerCase()}.`}>
          {(id) => (
            <Select id={id} value={conn.my_preferred_cadence_days} onChange={(e) => { const days = Number(e.target.value); change.mutate({ body: { preferred_cadence_days: days }, shown: { my_preferred_cadence_days: days } }); }}>
              {rhythmOptions(conn.my_preferred_cadence_days).map((r) => <option key={r.days} value={r.days}>{r.label}</option>)}
            </Select>
          )}
        </Field>

        <div className="divide-y divide-rule">
          <Toggle
            label={`Show ${name} my status`}
            description="“Open” or “Slow to reply”, plus your one-line update. Never when you were last online."
            checked={conn.share_status}
            onChange={(value) => change.mutate({ body: { share_status: value }, shown: { share_status: value } })}
          />
          <Toggle
            label={`Let ${name} send me “Thinking of you”`}
            description="At most once per rhythm, delivered quietly. It also lets them keep a faster rhythm than yours."
            checked={conn.allow_nudges}
            onChange={(value) => change.mutate({ body: { allow_nudges: value }, shown: { allow_nudges: value } })}
          />
        </div>

        {conn.nudges_welcome && (
          <Card tone="rose" radius="rounded-[1.25rem]" padding="p-3.5">
            <div className="flex flex-col items-start gap-2">
              <Button
                variant="rose"
                disabled={!conn.can_send_nudge || call.isPending}
                onClick={() => call.mutate({ path: `${base}/thinking-of-you` }, { onSuccess: () => toast(`Sent. ${name} will see it quietly.`) })}
              >
                <Icon name="heart" /> {conn.can_send_nudge ? "Send “Thinking of you”" : "Sent recently"}
              </Button>
              <p className="text-fine text-muted">No reply needed. It never arrives as a notification.</p>
            </div>
          </Card>
        )}

        <Rule />
        <div className="-ml-2 flex flex-wrap gap-0.5">
          {conn.paused_by_me ? (
            <Button variant="text" size="sm" disabled={call.isPending} onClick={() => call.mutate({ path: `${base}/resume` })}>Resume reminders</Button>
          ) : (
            <Button variant="text" size="sm" onClick={() => setSheet("pause")}><Icon name="pause" size={16} /> Rest reminders…</Button>
          )}
          <Button variant="text" size="sm" onClick={() => setSheet("leave")}>Stop staying close…</Button>
          <Button variant="text" size="sm" onClick={() => setSheet("block")}>Block…</Button>
        </div>
      </div>

      <Sheet open={sheet === "pause"} onClose={close} title="Rest reminders">
        <p className="text-body text-muted">Reminders stop for both of you. {name} will only see “Reminders resting”, never who paused or why.</p>
        <div role="radiogroup" aria-label="How long" className="flex flex-col gap-2">
          {PAUSES.map((p) => (
            <OptionCard
              key={p.value}
              name="pause"
              value={p.value}
              checked={pauseFor === p.value}
              onChange={() => setPauseFor(p.value)}
              title={p.label}
              detail={p.days ? `Back on ${formatLongDay(isoDate(inDays(p.days)))}` : "No end date"}
            />
          ))}
        </div>
        <SheetActions confirm="Rest reminders" icon="pause" onConfirm={confirmPause} onCancel={close} busy={call.isPending} />
      </Sheet>

      <Sheet open={sheet === "leave"} onClose={close} title="Stop staying close?">
        <p className="text-body text-muted">{name} won't be told. To them it will look like reminders are resting.</p>
        <Card radius="rounded-[1.25rem]" padding="px-4 py-0.5">
          <Toggle label={`Keep ${name} as a private reminder`} description="Your notes stay; nothing is shared any more." checked={keepPrivate} onChange={setKeepPrivate} />
        </Card>
        <Field label="Goodbye note (optional)" hint="Only sent if you write something.">
          {(id) => <Textarea id={id} rows={3} maxLength={280} value={goodbye} onChange={(e) => setGoodbye(e.target.value)} placeholder="Taking a step back for a while. Thinking of you." />}
        </Field>
        {call.error && <Notice tone="amber">{errorMessage(call.error)}</Notice>}
        <SheetActions confirm="Stop staying close" onConfirm={confirmLeave} onCancel={close} busy={call.isPending} />
      </Sheet>

      <Sheet open={sheet === "block"} onClose={close} title={`Block ${name}?`}>
        <p className="text-body text-muted">
          {name} won't be told. They won't be able to invite you again or see your status, and their “Thinking of you” signals
          stop. You can unblock later in Settings.
        </p>
        <SheetActions confirm="Block" onConfirm={confirmBlock} onCancel={close} busy={call.isPending} />
      </Sheet>
    </Card>
  );
}
