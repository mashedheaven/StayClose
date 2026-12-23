import { browserSupportsWebAuthn } from "@simplewebauthn/browser";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type ButtonHTMLAttributes, type FormEvent, type ReactNode, useEffect, useMemo, useState } from "react";
import { Link } from "react-router";
import { Channels } from "../components/Channels";
import { Icon, type IconName } from "../components/icons";
import { Screen } from "../components/Layout";
import { useToast } from "../components/toast";
import { Button, Card, Field, Input, Notice, Rule, SectionTitle, Select, Sheet, SheetActions, Spinner } from "../components/ui";
import { api, errorMessage } from "../lib/api";
import { cx } from "../lib/cx";
import { allTimeZones, deviceNoun, isStandalone } from "../lib/device";
import { formatLongDay } from "../lib/format";
import { passkeyError, registerPasskey } from "../lib/passkeys";
import { keys, useConfig, useMe, useRefresh } from "../lib/queries";
import { inQuietHours, quietEnd } from "../lib/reminders";
import { signOut } from "../lib/session";
import type { Me } from "../lib/types";

const HOURS = Array.from({ length: 24 }, (_, h) => `${String(h).padStart(2, "0")}:00`);
/** On the hour, plus the current time if it isn't (so a select never lies). */
const hours = (current: string) => (!current || HOURS.includes(current) ? HOURS : [current, ...HOURS]);
const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

/* --- Rows that do something --------------------------------------------------------------- */

const ROW = "flex min-h-12 w-full cursor-pointer items-center gap-2.5 text-left text-row font-semibold transition hover:opacity-80";
type RowTone = "sage" | "muted" | "amber";
const ROW_TONES: Record<RowTone, string> = { sage: "text-sage-deep", muted: "text-muted", amber: "text-amber" };

function RowBody({ icon, children, end = "forward" }: { icon: IconName; children: ReactNode; end?: IconName }) {
  return (
    <>
      <Icon name={icon} />
      <span className="flex-1">{children}</span>
      <Icon name={end} size={16} className="text-faint" />
    </>
  );
}

function ActionRow({ icon, tone = "sage", end, children, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { icon: IconName; tone?: RowTone; end?: IconName }) {
  return (
    <button type="button" {...rest} className={cx(ROW, ROW_TONES[tone], "disabled:opacity-55")}>
      <RowBody icon={icon} end={end}>{children}</RowBody>
    </button>
  );
}

/* --- Reminders ---------------------------------------------------------------------------- */

function DigestPreferences({ me }: { me: Me }) {
  const client = useQueryClient();
  const toast = useToast();
  const zones = useMemo(() => allTimeZones(), []);
  const { start, end } = me.quiet_hours;
  const quiet = start && end && start !== end; // anything else means none
  const [form, setForm] = useState({
    digest_frequency: me.digest.frequency as string,
    digest_weekday: me.digest.weekday,
    digest_time: me.digest.time,
    quiet_start: quiet ? start : "",
    quiet_end: quiet ? end : "",
    timezone: me.timezone,
  });
  const save = useMutation({
    mutationFn: () => api.patch<Me>("/api/me", { ...form, quiet_start: form.quiet_start || null, quiet_end: form.quiet_end || null }),
    onSuccess: (user) => {
      client.setQueryData(keys.me, user);
      toast("Saved");
    },
  });
  const set = (key: keyof typeof form, value: string | number) => setForm((f) => ({ ...f, [key]: value }));
  const setQuietStart = (value: string) => setForm((f) => ({ ...f, quiet_start: value, quiet_end: quietEnd(value, f.quiet_end) }));

  return (
    <form onSubmit={(e) => { e.preventDefault(); save.mutate(); }} className="flex flex-col gap-4">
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
              {hours(form.digest_time).map((h) => <option key={h} value={h}>{h}</option>)}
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
              {hours(form.quiet_start).map((h) => <option key={h} value={h}>{h}</option>)}
            </Select>
          )}
        </Field>
        <Field label="Until">
          {(id) => (
            <Select id={id} value={form.quiet_end} onChange={(e) => set("quiet_end", e.target.value)} disabled={!form.quiet_start}>
              {!form.quiet_start && <option value="">—</option>}
              {hours(form.quiet_end).filter((h) => h !== form.quiet_start).map((h) => <option key={h} value={h}>{h}</option>)}
            </Select>
          )}
        </Field>
      </div>
      {inQuietHours(form.digest_time, form.quiet_start, form.quiet_end) && (
        <Notice>{form.digest_time} is inside your quiet hours, so your reminders will wait until {form.quiet_end}.</Notice>
      )}
      <Field label="Time zone">
        {(id) => (
          <Select id={id} value={form.timezone} onChange={(e) => set("timezone", e.target.value)}>
            {(zones.includes(form.timezone) ? zones : [form.timezone, ...zones]).map((z) => <option key={z} value={z}>{z.replace(/_/g, " ")}</option>)}
          </Select>
        )}
      </Field>
      {save.error && <Notice tone="amber">{errorMessage(save.error)}</Notice>}
      <Button type="submit" className="mt-1 w-full" busy={save.isPending}>Save reminder settings</Button>
    </form>
  );
}

/* --- Account ------------------------------------------------------------------------------ */

interface Passkey {
  id: string;
  name: string;
  created_at: string;
  last_used_at: string | null;
}

function Account({ me }: { me: Me }) {
  const client = useQueryClient();
  const toast = useToast();
  const [name, setName] = useState(me.display_name);
  const [email, setEmail] = useState("");
  const [emailSent, setEmailSent] = useState(false);
  const [confirmSignOut, setConfirmSignOut] = useState(false);
  useEffect(() => setName(me.display_name), [me.display_name]);

  const passkeys = useQuery({ queryKey: keys.passkeys, queryFn: () => api.get<{ passkeys: Passkey[] }>("/api/auth/passkeys") });
  const rename = useMutation({
    mutationFn: () => api.patch<Me>("/api/me", { display_name: name.trim() }),
    onSuccess: (user) => {
      client.setQueryData(keys.me, user);
      toast("Saved");
    },
    onError: (e) => toast(errorMessage(e)),
  });
  const addEmail = useMutation({ mutationFn: () => api.post("/api/me/email", { email: email.trim() }), onSuccess: () => setEmailSent(true) });
  const addPasskey = useMutation({
    mutationFn: () => registerPasskey(deviceNoun() === "computer" ? "Passkey" : deviceNoun()),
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
      <div className="flex flex-col gap-4">
        <form onSubmit={submitName} className="flex items-end gap-2">
          <Field label="Your name" className="flex-1">{(id) => <Input id={id} value={name} maxLength={80} autoComplete="name" onChange={(e) => setName(e.target.value)} />}</Field>
          <Button type="submit" variant="tonal" className="mb-0.5" disabled={name.trim() === me.display_name || !name.trim()} busy={rename.isPending}>Save</Button>
        </form>

        {me.email ? (
          <div>
            <p className="text-note font-semibold">Email</p>
            <p className="text-row break-words text-muted">{me.email}</p>
          </div>
        ) : emailSent ? (
          <p className="text-row text-muted" role="status">Check your inbox to confirm {email}.</p>
        ) : (
          <form onSubmit={(e) => { e.preventDefault(); if (email.trim()) addEmail.mutate(); }} className="flex flex-col gap-2">
            <div className="flex items-end gap-2">
              <Field label="Email" className="flex-1">{(id) => <Input id={id} type="email" required autoComplete="email" placeholder="you@example.com" value={email} onChange={(e) => setEmail(e.target.value)} />}</Field>
              <Button type="submit" variant="tonal" className="mb-0.5" busy={addEmail.isPending}>Add</Button>
            </div>
            {addEmail.error && <Notice tone="amber">{errorMessage(addEmail.error)}</Notice>}
          </form>
        )}

        <div className="flex flex-col items-start gap-1">
          <p className="text-note font-semibold">Passkeys</p>
          <p className="text-fine text-faint">Sign in with your face, fingerprint or screen lock. Nothing to remember.</p>
          <ul className="w-full">
            {passkeys.data?.passkeys.map((pk) => (
              <li key={pk.id} className="mt-1 flex min-h-11 items-center gap-2">
                <Icon name="key" className="text-sage" />
                <span className="min-w-0 flex-1 text-row">{pk.name} <span className="text-faint">· added {formatLongDay(pk.created_at)}</span></span>
                <Button variant="text" size="sm" aria-label={`Remove ${pk.name} passkey`} disabled={removePasskey.isPending} onClick={() => removePasskey.mutate(pk.id)}><Icon name="trash" size={16} /></Button>
              </li>
            ))}
          </ul>
          {browserSupportsWebAuthn() && (
            <Button variant="tonal" size="sm" className="mt-1" onClick={() => addPasskey.mutate()} busy={addPasskey.isPending}>
              {!addPasskey.isPending && <Icon name="plus" size={16} />} Add a passkey
            </Button>
          )}
          {addPasskey.error && <Notice tone="amber">{passkeyError(addPasskey.error)}</Notice>}
        </div>

        <div className="-mb-2.5">
          <Rule className="mb-1" />
          <ActionRow icon="signout" tone="muted" onClick={startSignOut} disabled={signOutHere.isPending}>Sign out</ActionRow>
        </div>
      </div>

      <Sheet open={confirmSignOut} onClose={() => setConfirmSignOut(false)} title="Sign out for good?">
        <p className="text-body text-muted">
          You joined with just your name, so there's no way back into this account after signing out. Add an email or a passkey
          first if you'd like to keep your people and notes.
        </p>
        <SheetActions confirm="Keep me signed in" onConfirm={() => setConfirmSignOut(false)} cancel="Sign out anyway" onCancel={() => signOutHere.mutate()} />
      </Sheet>
    </Card>
  );
}

/* --- Privacy and safety ------------------------------------------------------------------- */

interface StatusChange {
  field: string;
  from: string | null;
  to: string | null;
  at: string;
}

const CHANGED: Record<string, string> = { availability: "Status", life_update: "Life update", presence: "Mode", pause: "Pause" };

function describeChange({ from, to }: StatusChange): string {
  const words = (value: string | null) => (!value ? "none" : /^\d{4}-\d\d-\d\dT/.test(value) ? `until ${formatLongDay(value)}` : value);
  return from ? `${words(from)} → ${words(to)}` : words(to);
}

function PrivacySafety() {
  const client = useQueryClient();
  const refresh = useRefresh();
  const toast = useToast();
  const graceDays = useConfig().data?.deletion_grace_days ?? 30;
  const [sheet, setSheet] = useState<"reset" | "delete" | null>(null);
  const [showHistory, setShowHistory] = useState(false);
  const history = useQuery({ queryKey: keys.statusHistory, queryFn: () => api.get<{ events: StatusChange[] }>("/api/me/status-history"), enabled: showHistory });
  const blocks = useQuery({ queryKey: keys.blocks, queryFn: () => api.get<{ blocked: { user_id: string; name: string }[] }>("/api/blocks") });
  const unblock = useMutation({ mutationFn: (id: string) => api.del(`/api/blocks/${id}`), onSuccess: () => client.invalidateQueries({ queryKey: keys.blocks }), onError: (e) => toast(errorMessage(e)) });
  const reset = useMutation({
    mutationFn: () => api.post<{ left: number }>("/api/me/reset-connections"),
    onSuccess: ({ left }) => {
      setSheet(null);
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
  const close = () => setSheet(null);

  return (
    <Card padding="px-4.5 py-1">
      <div className="divide-y divide-rule">
        <a href="/api/me/export" download className={cx(ROW, ROW_TONES.sage)}><RowBody icon="download">Download all my data (JSON)</RowBody></a>
        <div>
          <ActionRow icon="clock" end="down" aria-expanded={showHistory} onClick={() => setShowHistory((v) => !v)}>{showHistory ? "Hide" : "Show"} my status history</ActionRow>
          {showHistory && (
            <ul className="flex flex-col gap-1 pb-3 pl-7 text-fine text-muted">
              {!history.data && <li>{history.error ? errorMessage(history.error) : "Loading…"}</li>}
              {history.data?.events.length === 0 && <li>No changes yet.</li>}
              {history.data?.events.map((e, i) => (
                <li key={i} className="break-words">
                  {formatLongDay(e.at)}, {new Date(e.at).toLocaleTimeString("en-SG", { hour: "2-digit", minute: "2-digit", hour12: false })} · {CHANGED[e.field] ?? e.field}: {describeChange(e)}
                </li>
              ))}
            </ul>
          )}
        </div>
        <div className="py-2.5">
          <p className="text-note font-semibold">Blocked</p>
          {blocks.data?.blocked.length ? (
            <ul>
              {blocks.data.blocked.map((b) => (
                <li key={b.user_id} className="flex min-h-11 items-center justify-between gap-3">
                  <span className="truncate text-row">{b.name}</span>
                  <Button variant="text" size="sm" className="-mr-2.5" disabled={unblock.isPending} onClick={() => unblock.mutate(b.user_id)}>Unblock</Button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-small text-faint">{blocks.data ? "Nobody. Blocking is silent and can be undone here." : blocks.error ? errorMessage(blocks.error) : "Loading…"}</p>
          )}
        </div>
        <div>
          <ActionRow icon="link" tone="amber" onClick={() => setSheet("reset")}>Leave all shared connections…</ActionRow>
          <ActionRow icon="trash" tone="amber" onClick={() => setSheet("delete")}>Delete my account…</ActionRow>
        </div>
      </div>

      <Sheet open={sheet === "reset"} onClose={close} title="Leave all shared connections?">
        <p className="text-body text-muted">
          You'll stop staying close with everyone at once. Nobody is told; to them it looks like reminders are resting. Your
          people stay in your circle as private reminders.
        </p>
        {reset.error && <Notice tone="amber">{errorMessage(reset.error)}</Notice>}
        <SheetActions confirm="Leave all" onConfirm={() => reset.mutate()} onCancel={close} busy={reset.isPending} />
      </Sheet>
      <Sheet open={sheet === "delete"} onClose={close} title="Delete your account?">
        <p className="text-body text-muted">
          Shared connections end right away; friends keep only their own notes and catch-ups. Everything else is permanently
          erased after {graceDays} days. Sign back in before then if you change your mind.
        </p>
        {remove.error && <Notice tone="amber">{errorMessage(remove.error)}</Notice>}
        <SheetActions confirm="Delete my account" onConfirm={() => remove.mutate()} onCancel={close} busy={remove.isPending} />
      </Sheet>
    </Card>
  );
}

export default function Settings() {
  const me = useMe();
  if (me.isPending || !me.data) return <Screen glow="dusk" nav><Spinner /></Screen>;
  return (
    <Screen glow="dusk" nav>
      <h1 className="headline text-[2.625rem]">Settings</h1>

      <SectionTitle>Reminders</SectionTitle>
      <Card padding="px-4.5 pt-2 pb-3.5">
        <Channels />
        <Rule className="mt-1.5 mb-4" />
        <DigestPreferences me={me.data} />
        {!isStandalone() && (
          <Link to="/install" className={cx(ROW, ROW_TONES.sage, "mt-2 -mb-1.5")}><RowBody icon="homescreen">Add StayClose to your Home Screen</RowBody></Link>
        )}
      </Card>

      <SectionTitle>Account</SectionTitle>
      <Account me={me.data} />

      <SectionTitle>Privacy and safety</SectionTitle>
      <PrivacySafety />

      <p className="mt-1 flex justify-center gap-2 text-fine font-semibold text-muted">
        <Link to="/privacy" className="hover:text-ink">Privacy policy</Link> <span aria-hidden>·</span>
        <Link to="/dpo" className="hover:text-ink">Data Protection Officer</Link>
      </p>
    </Screen>
  );
}
