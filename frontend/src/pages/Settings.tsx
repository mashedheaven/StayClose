import { browserSupportsWebAuthn } from "@simplewebauthn/browser";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, KeyRound, LogOut, Trash2 } from "lucide-react";
import { type FormEvent, useEffect, useMemo, useState } from "react";
import { Link } from "react-router";
import { RemindersSetup } from "../components/RemindersSetup";
import { useToast } from "../components/toast";
import { Button, Card, Field, Input, Modal, Notice, PageTitle, SectionTitle, Select, Spinner } from "../components/ui";
import { api, errorMessage } from "../lib/api";
import { allTimeZones } from "../lib/device";
import { formatDate } from "../lib/format";
import { passkeyError, registerPasskey } from "../lib/passkeys";
import { signOut } from "../lib/session";
import { keys, useMe, useRefresh } from "../lib/queries";
import type { Me } from "../lib/types";

const HOURS = Array.from({ length: 24 }, (_, h) => `${String(h).padStart(2, "0")}:00`);
const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

function DigestPreferences({ me }: { me: Me }) {
  const client = useQueryClient();
  const toast = useToast();
  const zones = useMemo(() => allTimeZones(), []);
  const [form, setForm] = useState({
    digest_frequency: me.digest.frequency,
    digest_weekday: me.digest.weekday,
    digest_time: me.digest.time,
    quiet_start: me.quiet_hours.start ?? "",
    quiet_end: me.quiet_hours.end ?? "",
    timezone: me.timezone,
  });
  const save = useMutation({
    mutationFn: () =>
      api.patch<Me>("/api/me", {
        ...form,
        quiet_start: form.quiet_start || null,
        quiet_end: form.quiet_end || null,
      }),
    onSuccess: (user) => {
      client.setQueryData(keys.me, user);
      toast("Saved");
    },
  });
  const set = (key: keyof typeof form, value: string | number) => setForm((f) => ({ ...f, [key]: value }));
  // Quiet hours need both ends; a start on its own would silently switch them off.
  const setQuietStart = (value: string) =>
    setForm((f) => ({ ...f, quiet_start: value, quiet_end: value ? f.quiet_end || "08:00" : "" }));

  return (
    <div className="mt-4 border-t border-line pt-2">
      <div className="grid grid-cols-2 gap-3">
        <Field label="How often">
          {(id) => (
            <Select id={id} value={form.digest_frequency} onChange={(e) => set("digest_frequency", e.target.value)}>
              <option value="daily">Daily</option>
              <option value="weekly">Weekly</option>
            </Select>
          )}
        </Field>
        <Field label="At">
          {(id) => (
            <Select id={id} value={form.digest_time} onChange={(e) => set("digest_time", e.target.value)}>
              {(HOURS.includes(form.digest_time) ? HOURS : [form.digest_time, ...HOURS]).map((h) => <option key={h} value={h}>{h}</option>)}
            </Select>
          )}
        </Field>
      </div>
      {form.digest_frequency === "weekly" && (
        <Field label="On">
          {(id) => (
            <Select id={id} value={form.digest_weekday} onChange={(e) => set("digest_weekday", Number(e.target.value))}>
              {WEEKDAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}
            </Select>
          )}
        </Field>
      )}
      <div className="grid grid-cols-2 gap-3">
        <Field label="Quiet from">
          {(id) => (
            <Select id={id} value={form.quiet_start} onChange={(e) => setQuietStart(e.target.value)}>
              <option value="">No quiet hours</option>
              {HOURS.map((h) => <option key={h} value={h}>{h}</option>)}
            </Select>
          )}
        </Field>
        <Field label="Until">
          {(id) => (
            <Select id={id} value={form.quiet_end} onChange={(e) => set("quiet_end", e.target.value)} disabled={!form.quiet_start}>
              {!form.quiet_start && <option value="">—</option>}
              {HOURS.filter((h) => h !== form.quiet_start).map((h) => <option key={h} value={h}>{h}</option>)}
            </Select>
          )}
        </Field>
      </div>
      <Field label="Time zone">
        {(id) => (
          <Select id={id} value={form.timezone} onChange={(e) => set("timezone", e.target.value)}>
            {(zones.includes(form.timezone) ? zones : [form.timezone, ...zones]).map((z) => <option key={z} value={z}>{z.replace(/_/g, " ")}</option>)}
          </Select>
        )}
      </Field>
      <Button className="mt-5" onClick={() => save.mutate()} busy={save.isPending}>Save reminder settings</Button>
      {save.error && <div className="mt-3"><Notice tone="warm">{errorMessage(save.error)}</Notice></div>}
    </div>
  );
}

function Account({ me }: { me: Me }) {
  const client = useQueryClient();
  const toast = useToast();
  const [name, setName] = useState(me.display_name);
  const [email, setEmail] = useState("");
  const [emailSent, setEmailSent] = useState(false);
  useEffect(() => setName(me.display_name), [me.display_name]);

  const passkeys = useQuery({
    queryKey: keys.passkeys,
    queryFn: () => api.get<{ passkeys: { id: string; name: string; created_at: string; last_used_at: string | null }[] }>("/api/auth/passkeys"),
  });
  const rename = useMutation({
    mutationFn: () => api.patch<Me>("/api/me", { display_name: name.trim() }),
    onSuccess: (user) => {
      client.setQueryData(keys.me, user);
      toast("Saved");
    },
  });
  const addEmail = useMutation({ mutationFn: () => api.post("/api/me/email", { email: email.trim() }), onSuccess: () => setEmailSent(true) });
  const addPasskey = useMutation({
    mutationFn: () => registerPasskey(navigator.userAgent.includes("iPhone") ? "iPhone" : "Passkey"),
    onSuccess: () => {
      toast("Passkey added");
      void client.invalidateQueries({ queryKey: keys.passkeys });
      void client.invalidateQueries({ queryKey: keys.me });
    },
  });
  const removePasskey = useMutation({
    mutationFn: (id: string) => api.del(`/api/auth/passkeys/${id}`),
    onSuccess: () => client.invalidateQueries({ queryKey: keys.passkeys }),
    onError: (e) => toast(errorMessage(e)),
  });
  const [confirmSignOut, setConfirmSignOut] = useState(false);
  const signOutHere = useMutation({
    mutationFn: signOut,
    onSuccess: () => {
      client.clear();
      window.location.assign("/");
    },
    onError: (e) => toast(errorMessage(e)),
  });
  // A guest has no email or passkey: signing out would lose the account for good.
  const startSignOut = () => (me.is_guest && !me.has_passkey ? setConfirmSignOut(true) : signOutHere.mutate());

  function submitName(event: FormEvent) {
    event.preventDefault();
    if (name.trim()) rename.mutate();
  }

  return (
    <Card>
      <form onSubmit={submitName} className="flex items-end gap-2">
        <div className="flex-1">
          <Field label="Your name">{(id) => <Input id={id} value={name} maxLength={80} onChange={(e) => setName(e.target.value)} />}</Field>
        </div>
        <Button type="submit" variant="quiet" disabled={name.trim() === me.display_name || !name.trim()} busy={rename.isPending}>Save</Button>
      </form>

      <div className="mt-5">
        <p className="font-semibold">Email</p>
        {me.email ? (
          <p className="text-muted">{me.email}</p>
        ) : emailSent ? (
          <p className="text-muted">Check your inbox to confirm {email}.</p>
        ) : (
          <form onSubmit={(e) => { e.preventDefault(); if (email.trim()) addEmail.mutate(); }} className="mt-2 flex gap-2">
            <Input type="email" required placeholder="you@example.com" value={email} onChange={(e) => setEmail(e.target.value)} aria-label="Email" />
            <Button type="submit" busy={addEmail.isPending}>Add</Button>
          </form>
        )}
      </div>

      <div className="mt-5">
        <p className="font-semibold">Passkeys</p>
        <p className="text-sm text-muted">Sign in with your fingerprint, face or screen lock. Nothing to remember.</p>
        <ul className="mt-2 divide-y divide-line">
          {passkeys.data?.passkeys.map((pk) => (
            <li key={pk.id} className="flex items-center justify-between py-2.5">
              <span>
                <KeyRound className="mr-2 inline size-4 text-sage" aria-hidden />
                {pk.name} <span className="text-sm text-faint">· added {formatDate(pk.created_at)}</span>
              </span>
              <Button variant="ghost" size="sm" aria-label={`Remove ${pk.name}`} onClick={() => removePasskey.mutate(pk.id)}>
                <Trash2 className="size-4" aria-hidden />
              </Button>
            </li>
          ))}
        </ul>
        {browserSupportsWebAuthn() && (
          <Button variant="quiet" size="sm" className="mt-2" onClick={() => addPasskey.mutate()} busy={addPasskey.isPending}>
            Add a passkey
          </Button>
        )}
        {addPasskey.error && <div className="mt-2"><Notice tone="warm">{passkeyError(addPasskey.error)}</Notice></div>}
      </div>

      <Button variant="ghost" className="mt-6 -ml-3" onClick={startSignOut} busy={signOutHere.isPending}>
        <LogOut className="size-4" aria-hidden /> Sign out
      </Button>

      <Modal open={confirmSignOut} onClose={() => setConfirmSignOut(false)} title="Sign out for good?">
        <p className="text-muted">
          You joined with just your name, so there's no way back into this account after signing out. Add an email or a
          passkey above first if you'd like to keep your people and notes.
        </p>
        <div className="mt-5 flex flex-wrap gap-2">
          <Button onClick={() => setConfirmSignOut(false)}>Keep me signed in</Button>
          <Button variant="ghost" onClick={() => signOutHere.mutate()} busy={signOutHere.isPending}>Sign out anyway</Button>
        </div>
      </Modal>
    </Card>
  );
}

function PrivacySafety() {
  const client = useQueryClient();
  const refresh = useRefresh();
  const toast = useToast();
  const [modal, setModal] = useState<"reset" | "delete" | null>(null);
  const [showHistory, setShowHistory] = useState(false);
  const history = useQuery({
    queryKey: keys.statusHistory,
    queryFn: () => api.get<{ events: { field: string; from: string | null; to: string | null; at: string; visible_to_friends_from: string | null }[] }>("/api/me/status-history"),
    enabled: showHistory,
  });
  const blocks = useQuery({ queryKey: keys.blocks, queryFn: () => api.get<{ blocked: { user_id: string; name: string; since: string }[] }>("/api/blocks") });
  const unblock = useMutation({ mutationFn: (id: string) => api.del(`/api/blocks/${id}`), onSuccess: () => client.invalidateQueries({ queryKey: keys.blocks }) });
  const reset = useMutation({
    mutationFn: () => api.post<{ left: number }>("/api/me/reset-connections"),
    onSuccess: ({ left }) => {
      setModal(null);
      toast(left ? `Left ${left} shared connection${left === 1 ? "" : "s"}. Nobody was told.` : "You had no shared connections.");
      void refresh();
    },
  });
  const remove = useMutation({
    mutationFn: () => api.del("/api/me"),
    onSuccess: () => {
      client.clear();
      window.location.assign("/");
    },
  });

  return (
    <Card>
      <a href="/api/me/export" download className="flex items-center gap-2 py-2 font-semibold text-sage">
        <Download className="size-4" aria-hidden /> Download all my data (JSON)
      </a>

      <button type="button" className="py-2 text-left font-semibold text-sage" onClick={() => setShowHistory((v) => !v)}>
        {showHistory ? "Hide" : "Show"} my status history
      </button>
      {showHistory && (
        <ul className="mb-2 space-y-1 text-sm text-muted">
          {history.data?.events.length === 0 && <li>No changes yet.</li>}
          {history.data?.events.map((e, i) => (
            <li key={i}>
              {new Date(e.at).toLocaleString()} · {e.field.replace("_", " ")}: {e.from ?? "none"} → {e.to ?? "none"}
            </li>
          ))}
        </ul>
      )}

      <div className="mt-3">
        <p className="font-semibold">Blocked</p>
        {blocks.data?.blocked.length ? (
          <ul className="divide-y divide-line">
            {blocks.data.blocked.map((b) => (
              <li key={b.user_id} className="flex items-center justify-between py-2">
                <span>{b.name}</span>
                <Button variant="ghost" size="sm" onClick={() => unblock.mutate(b.user_id)}>Unblock</Button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-muted">Nobody. Blocking is silent and can be undone here.</p>
        )}
      </div>

      <div className="mt-5 flex flex-col items-start gap-1 border-t border-line pt-4">
        <Button variant="ghost" size="sm" className="-ml-3" onClick={() => setModal("reset")}>Leave all shared connections…</Button>
        <Button variant="ghost" size="sm" className="-ml-3" onClick={() => setModal("delete")}>Delete my account…</Button>
      </div>
      <p className="mt-3 text-sm text-faint">
        <Link to="/privacy" className="underline">Privacy policy</Link> · <Link to="/dpo" className="underline">Data Protection Officer</Link>
      </p>

      <Modal open={modal === "reset"} onClose={() => setModal(null)} title="Leave all shared connections?">
        <p className="text-muted">
          You'll stop staying close with everyone at once. Nobody is told; to them it looks like reminders are resting. Your
          people stay in your circle as private reminders.
        </p>
        <div className="mt-5 flex gap-2">
          <Button onClick={() => reset.mutate()} busy={reset.isPending}>Leave all</Button>
          <Button variant="ghost" onClick={() => setModal(null)}>Cancel</Button>
        </div>
      </Modal>
      <Modal open={modal === "delete"} onClose={() => setModal(null)} title="Delete your account?">
        <p className="text-muted">
          Shared connections end right away; friends keep only their own notes. Everything else is permanently erased after
          30 days. Sign back in before then if you change your mind.
        </p>
        {remove.error && <div className="mt-3"><Notice tone="warm">{errorMessage(remove.error)}</Notice></div>}
        <div className="mt-5 flex gap-2">
          <Button onClick={() => remove.mutate()} busy={remove.isPending}>Delete my account</Button>
          <Button variant="ghost" onClick={() => setModal(null)}>Cancel</Button>
        </div>
      </Modal>
    </Card>
  );
}

export default function Settings() {
  const me = useMe();
  if (me.isPending || !me.data) return <Spinner />;
  return (
    <div>
      <PageTitle>Settings</PageTitle>
      <SectionTitle>Reminders</SectionTitle>
      <Card>
        <RemindersSetup />
        <DigestPreferences me={me.data} />
      </Card>
      <SectionTitle>Account</SectionTitle>
      <Account me={me.data} />
      <SectionTitle>Privacy &amp; safety</SectionTitle>
      <PrivacySafety />
    </div>
  );
}
