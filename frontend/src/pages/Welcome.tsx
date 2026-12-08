import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { PlainLayout } from "../components/Layout";
import { RemindersSetup } from "../components/RemindersSetup";
import { Brand, Button, Field, Input, Notice, Select } from "../components/ui";
import { api, errorMessage } from "../lib/api";
import { allTimeZones, browserTimeZone } from "../lib/device";
import { keys, useMe } from "../lib/queries";
import type { Me } from "../lib/types";

// 08:00-21:00: outside the default quiet hours (22:00-08:00), so the time picked is the time it arrives.
const TIMES = Array.from({ length: 14 }, (_, i) => `${String(i + 8).padStart(2, "0")}:00`);

export default function Welcome() {
  const me = useMe();
  const client = useQueryClient();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const next = params.get("next");
  const [step, setStep] = useState(1);
  const [name, setName] = useState(me.data?.display_name ?? "");
  const [timezone, setTimezone] = useState(browserTimeZone());
  const [digestTime, setDigestTime] = useState(me.data?.digest.time ?? "09:00");
  const zones = useMemo(() => allTimeZones(), []);

  const save = useMutation({
    mutationFn: (body: Partial<Record<string, unknown>>) => api.patch<Me>("/api/me", body),
    onSuccess: (user) => client.setQueryData(keys.me, user),
  });

  function finishProfile(event: FormEvent) {
    event.preventDefault();
    save.mutate({ display_name: name.trim(), timezone }, { onSuccess: () => setStep(2) });
  }

  function finishReminders() {
    save.mutate({ digest_time: digestTime, onboarded: true }, { onSuccess: () => setStep(3) });
  }

  const done = (to: string) => navigate(to, { replace: true });
  const cameFromInvite = next?.startsWith("/people/");

  return (
    <PlainLayout>
      <Brand />
      <p className="mt-8 text-sm font-semibold text-faint">Step {step} of 3</p>

      {step === 1 && (
        <form onSubmit={finishProfile} className="rise">
          <h1 className="mt-1 font-serif text-4xl font-semibold tracking-tight">Welcome to StayClose 🌱</h1>
          <p className="mt-2 text-muted">A couple of quick things, then you're set.</p>
          <Field label="What do your friends call you?">
            {(id) => <Input id={id} required maxLength={80} value={name} onChange={(e) => setName(e.target.value)} autoComplete="given-name" />}
          </Field>
          <Field label="Your time zone" hint="So reminders arrive at a sensible hour.">
            {(id) => (
              <Select id={id} value={timezone} onChange={(e) => setTimezone(e.target.value)}>
                {(zones.includes(timezone) ? zones : [timezone, ...zones]).map((z) => <option key={z} value={z}>{z.replace(/_/g, " ")}</option>)}
              </Select>
            )}
          </Field>
          {save.error && <div className="mt-4"><Notice tone="warm">{errorMessage(save.error)}</Notice></div>}
          <Button type="submit" size="lg" className="mt-8" busy={save.isPending}>Continue</Button>
        </form>
      )}

      {step === 2 && (
        <div className="rise">
          <h1 className="mt-1 font-serif text-4xl font-semibold tracking-tight">How should we remind you?</h1>
          <p className="mt-2 text-muted">
            One gentle message, at most once a day, listing the one to three people who might enjoy hearing from you.
          </p>
          <Field label="Send it at">
            {(id) => (
              <Select id={id} value={digestTime} onChange={(e) => setDigestTime(e.target.value)}>
                {TIMES.map((t) => <option key={t} value={t}>{t}</option>)}
              </Select>
            )}
          </Field>
          <div className="mt-6 rounded-3xl border border-line bg-surface p-5">
            <RemindersSetup />
          </div>
          {save.error && <div className="mt-4"><Notice tone="warm">{errorMessage(save.error)}</Notice></div>}
          <Button size="lg" className="mt-8" onClick={finishReminders} busy={save.isPending}>Continue</Button>
        </div>
      )}

      {step === 3 && (
        <div className="rise">
          <h1 className="mt-1 font-serif text-4xl font-semibold tracking-tight">
            {cameFromInvite ? "You're all set" : "Who do you want to stay close to?"}
          </h1>
          <p className="mt-2 text-muted">
            {cameFromInvite
              ? "You can add other people any time. Start small: a handful is plenty."
              : "Start small. Three to five people you'd hate to drift from is plenty. Nobody is notified when you add them."}
          </p>
          <div className="mt-8 flex flex-col gap-3">
            {cameFromInvite && next ? (
              <Button size="lg" onClick={() => done(next)}>Continue</Button>
            ) : (
              <>
                <Button size="lg" onClick={() => done("/people/new")}>Add someone</Button>
                <Button size="lg" variant="ghost" onClick={() => done(next ?? "/today")}>I'll do it later</Button>
              </>
            )}
          </div>
        </div>
      )}
    </PlainLayout>
  );
}
