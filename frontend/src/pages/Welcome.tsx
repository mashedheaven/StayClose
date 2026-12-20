import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, type ReactNode, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { Channels } from "../components/Channels";
import { EmptyCircle } from "../components/Circle";
import { Icon, Rings } from "../components/icons";
import { type GlowName, Screen } from "../components/Layout";
import { Brand, Button, Card, Field, Input, Notice, Select } from "../components/ui";
import { api, errorMessage } from "../lib/api";
import { cx } from "../lib/cx";
import { allTimeZones, browserTimeZone } from "../lib/device";
import { keys, useMe } from "../lib/queries";
import type { Me } from "../lib/types";

// 08:00-21:00: outside the default quiet hours (22:00-08:00), so the time picked is the time it arrives.
const TIMES = Array.from({ length: 14 }, (_, i) => `${String(i + 8).padStart(2, "0")}:00`);

function Step({ number, glow, title, lede, children }: { number: 1 | 2 | 3; glow: GlowName; title: string; lede: string; children: ReactNode }) {
  return (
    <Screen glow={glow}>
      <Brand />
      <div className="mt-7 flex flex-col gap-2">
        <div aria-hidden className="flex gap-1.5">
          {[1, 2, 3].map((n) => <span key={n} className={cx("h-1 flex-1 rounded-full", n <= number ? "bg-sage" : "bg-track")} />)}
        </div>
        <p className="text-over text-muted uppercase">Step {number} of 3</p>
      </div>
      <header className="mt-2 flex flex-col gap-2">
        <h1 className="headline text-[2.5rem]">{title}</h1>
        <p className="text-lead text-muted">{lede}</p>
      </header>
      {children}
    </Screen>
  );
}

/** What the reminder will look like, at the time they've picked. */
function Preview({ time }: { time: string }) {
  return (
    <Card radius="rounded-[1.25rem]" padding="px-3.5 py-3" className="mt-1">
      <div className="flex items-start gap-2.5" role="img" aria-label="Example notification">
        <span className="flex size-8.5 shrink-0 items-center justify-center rounded-[0.625rem] bg-[#2f5443] text-white">
          <Rings size={20} stroke={2.6} />
        </span>
        <div className="min-w-0 flex-1">
          <p className="flex items-baseline justify-between text-fine">
            <span className="font-bold">StayClose</span> <span className="text-xs text-faint">{time}</span>
          </p>
          <p className="text-note">Maya and Arjun might enjoy hearing from you</p>
        </div>
      </div>
    </Card>
  );
}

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
  const advance = (to: number) => {
    setStep(to);
    window.scrollTo(0, 0);
  };

  function finishProfile(event: FormEvent) {
    event.preventDefault();
    save.mutate({ display_name: name.trim(), timezone }, { onSuccess: () => advance(2) });
  }

  const done = (to: string) => navigate(to, { replace: true });
  const cameFromInvite = next?.startsWith("/people/");
  const problem = save.error && <Notice tone="amber">{errorMessage(save.error)}</Notice>;

  if (step === 1) {
    return (
      <Step number={1} glow="meadow" title="Welcome to StayClose" lede="A couple of quick things, then you're set.">
        <form onSubmit={finishProfile} className="mt-1.5 flex flex-col gap-4">
          <Card padding="p-5">
            <div className="flex flex-col gap-4.5">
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
            </div>
          </Card>
          {problem}
          <Button type="submit" size="lg" className="mt-2 w-full" busy={save.isPending}>Continue</Button>
        </form>
      </Step>
    );
  }

  if (step === 2) {
    return (
      <Step number={2} glow="dawn" title="How should we remind you?" lede="One gentle message, at most once a day, naming the one to three people who might enjoy hearing from you.">
        <Preview time={digestTime} />
        <Field label="Send it at">
          {(id) => (
            <Select id={id} value={digestTime} onChange={(e) => setDigestTime(e.target.value)}>
              {(TIMES.includes(digestTime) ? TIMES : [digestTime, ...TIMES]).map((t) => <option key={t} value={t}>{t}</option>)}
            </Select>
          )}
        </Field>
        <Card padding="px-4 py-1"><Channels /></Card>
        {problem}
        <Button size="lg" className="mt-1 w-full" busy={save.isPending} onClick={() => save.mutate({ digest_time: digestTime, onboarded: true }, { onSuccess: () => advance(3) })}>
          Continue
        </Button>
      </Step>
    );
  }

  return (
    <Step
      number={3}
      glow="dusk"
      title={cameFromInvite ? "You're all set" : "Who do you want to stay close to?"}
      lede={
        cameFromInvite
          ? "You can add other people any time. Start small: a handful is plenty."
          : "Start small. Three to five people you'd hate to drift from is plenty. Nobody is notified when you add them."
      }
    >
      <Card radius="rounded-hero" padding="px-4 pt-4" className="mt-1 overflow-hidden"><EmptyCircle /></Card>
      <div className="mt-1.5 flex flex-col gap-1.5">
        {cameFromInvite && next ? (
          <Button size="lg" className="w-full" onClick={() => done(next)}>Continue</Button>
        ) : (
          <>
            <Button size="lg" className="w-full" onClick={() => done("/people/new")}><Icon name="plus" /> Add someone</Button>
            <Button variant="text" className="w-full" onClick={() => done(next ?? "/today")}>I'll do it later</Button>
          </>
        )}
      </div>
    </Step>
  );
}
