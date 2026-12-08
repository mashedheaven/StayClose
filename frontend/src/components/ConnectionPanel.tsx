import { useMutation } from "@tanstack/react-query";
import { Heart } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router";
import { api, errorMessage } from "../lib/api";
import { firstName, rhythmLabel, rhythmOptions } from "../lib/format";
import { useRefresh } from "../lib/queries";
import type { PersonDetail } from "../lib/types";
import { useToast } from "./toast";
import { Button, Card, Field, Modal, Notice, Select, Textarea, Toggle } from "./ui";

const PAUSES = [
  { value: "14", label: "For two weeks" },
  { value: "30", label: "For a month" },
  { value: "90", label: "For three months" },
  { value: "open", label: "Until I resume" },
];

function isoDateInDays(days: number): string {
  const d = new Date();
  d.setDate(d.getDate() + days);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export function ConnectionPanel({ person }: { person: PersonDetail }) {
  const conn = person.connection!;
  const name = firstName(person.display_name);
  const refresh = useRefresh();
  const toast = useToast();
  const navigate = useNavigate();
  const [modal, setModal] = useState<"pause" | "leave" | "block" | null>(null);
  const [pauseFor, setPauseFor] = useState("30");
  const [keepPrivate, setKeepPrivate] = useState(true);
  const [goodbye, setGoodbye] = useState("");

  const call = useMutation({
    mutationFn: ({ path, body, method = "post" }: { path: string; body?: object; method?: "post" | "patch" }) =>
      method === "patch" ? api.patch(path, body ?? {}) : api.post(path, body ?? {}),
    onSuccess: () => void refresh(),
    onError: (e) => toast(errorMessage(e)),
  });
  const base = `/api/connections/${conn.id}`;

  if (!conn.active) return null; // an ended connection looks like an endless pause: nothing to manage

  function confirmPause() {
    const body = pauseFor === "open" ? {} : { until: isoDateInDays(Number(pauseFor)) };
    call.mutate({ path: `${base}/pause`, body }, { onSuccess: () => { setModal(null); toast("Reminders are resting"); } });
  }

  function confirmLeave() {
    call.mutate(
      { path: `${base}/leave`, body: { keep_private: keepPrivate, goodbye_note: goodbye.trim() || null } },
      {
        onSuccess: () => {
          setModal(null);
          if (!keepPrivate) navigate("/people", { replace: true });
        },
      },
    );
  }

  function confirmBlock() {
    call.mutate({ path: `${base}/block` }, { onSuccess: () => { setModal(null); toast(`${name} is blocked. They won't be told.`); } });
  }

  return (
    <Card>
      <h2 className="text-lg font-semibold">Staying close together</h2>
      <p className="mt-1 text-sm text-muted">You both agreed to this. Here's what you share with {name}.</p>

      <Field label="Your rhythm" hint={`You both use the slower of your two rhythms: ${rhythmLabel(conn.shared_cadence_days).toLowerCase()}.`}>
        {(id) => (
          <Select
            id={id}
            value={conn.my_preferred_cadence_days}
            onChange={(e) => call.mutate({ path: base, method: "patch", body: { preferred_cadence_days: Number(e.target.value) } })}
          >
            {rhythmOptions(conn.my_preferred_cadence_days).map((r) => <option key={r.days} value={r.days}>{r.label}</option>)}
          </Select>
        )}
      </Field>

      <div className="mt-4 divide-y divide-line">
        <Toggle
          label={`Show ${name} my status`}
          description="“Open” or “Slow to reply”, plus your one-line update. Never when you were last online."
          checked={conn.share_status}
          onChange={(value) => call.mutate({ path: base, method: "patch", body: { share_status: value } })}
        />
        <Toggle
          label={`Let ${name} send me “Thinking of you” 💛`}
          description="At most once per rhythm, delivered quietly. Also lets them keep a faster rhythm than yours."
          checked={conn.allow_nudges}
          onChange={(value) => call.mutate({ path: base, method: "patch", body: { allow_nudges: value } })}
        />
      </div>

      {conn.nudges_welcome && (
        <div className="mt-4 rounded-2xl bg-heart-soft p-4">
          <Button
            variant="quiet"
            disabled={!conn.can_send_nudge}
            onClick={() => call.mutate({ path: `${base}/thinking-of-you` }, { onSuccess: () => toast(`Sent. ${name} will see it quietly 💛`) })}
          >
            <Heart className="size-4 text-heart" aria-hidden /> {conn.can_send_nudge ? "Send “Thinking of you”" : "Sent recently 💛"}
          </Button>
          <p className="mt-2 text-sm text-muted">No reply needed. It never arrives as a notification.</p>
        </div>
      )}

      <div className="mt-5 flex flex-wrap gap-1 border-t border-line pt-4">
        {conn.paused_by_me ? (
          <Button variant="secondary" size="sm" onClick={() => call.mutate({ path: `${base}/resume` })}>Resume reminders</Button>
        ) : (
          <Button variant="ghost" size="sm" onClick={() => setModal("pause")}>Rest reminders…</Button>
        )}
        <Button variant="ghost" size="sm" onClick={() => setModal("leave")}>Stop staying close…</Button>
        <Button variant="ghost" size="sm" onClick={() => setModal("block")}>Block…</Button>
      </div>

      <Modal open={modal === "pause"} onClose={() => setModal(null)} title="Rest reminders">
        <p className="text-muted">
          Reminders stop for both of you. {name} will only see “Reminders resting”, never who paused or why.
        </p>
        <div className="mt-4 grid gap-2">
          {PAUSES.map((p) => (
            <label key={p.value} className={`flex cursor-pointer items-center gap-3 rounded-2xl border p-3 ${pauseFor === p.value ? "border-sage bg-sage-soft" : "border-line"}`}>
              <input type="radio" name="pause" checked={pauseFor === p.value} onChange={() => setPauseFor(p.value)} className="accent-[var(--color-sage)]" />
              {p.label}
            </label>
          ))}
        </div>
        <div className="mt-5 flex gap-2">
          <Button onClick={confirmPause} busy={call.isPending}>Rest reminders</Button>
          <Button variant="ghost" onClick={() => setModal(null)}>Cancel</Button>
        </div>
      </Modal>

      <Modal open={modal === "leave"} onClose={() => setModal(null)} title="Stop staying close?">
        <p className="text-muted">{name} won't be told. To them it will look like reminders are resting.</p>
        <Toggle label={`Keep ${name} as a private reminder`} description="Your notes stay; nothing is shared any more." checked={keepPrivate} onChange={setKeepPrivate} />
        <Field label="Goodbye note (optional)" hint="Only sent if you write something.">
          {(id) => <Textarea id={id} maxLength={280} value={goodbye} onChange={(e) => setGoodbye(e.target.value)} placeholder="Taking a step back for a while. Thinking of you." />}
        </Field>
        <div className="mt-5 flex gap-2">
          <Button onClick={confirmLeave} busy={call.isPending}>Stop staying close</Button>
          <Button variant="ghost" onClick={() => setModal(null)}>Cancel</Button>
        </div>
      </Modal>

      <Modal open={modal === "block"} onClose={() => setModal(null)} title={`Block ${name}?`}>
        <p className="text-muted">
          {name} won't be told. They won't be able to invite you again or see your status, and their “Thinking of you”
          signals stop. You can unblock later in Settings.
        </p>
        <div className="mt-5 flex gap-2">
          <Button onClick={confirmBlock} busy={call.isPending}>Block</Button>
          <Button variant="ghost" onClick={() => setModal(null)}>Cancel</Button>
        </div>
      </Modal>
      {call.error && <div className="mt-3"><Notice tone="warm">{errorMessage(call.error)}</Notice></div>}
    </Card>
  );
}
