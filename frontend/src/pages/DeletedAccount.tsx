import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Screen } from "../components/Layout";
import { Brand, Button, Card, Notice } from "../components/ui";
import { api, errorMessage } from "../lib/api";
import { formatDate } from "../lib/format";
import { keys, useConfig } from "../lib/queries";
import { signOut } from "../lib/session";
import type { Me } from "../lib/types";

const RADIUS = 54;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;

/** How much of the grace period is left, as a ring that empties. */
function Countdown({ until, grace }: { until: string; grace: number }) {
  const days = Math.max(0, Math.floor((new Date(until).getTime() - Date.now()) / 86_400_000));
  const left = Math.min(1, Math.max(0.02, days / grace));
  return (
    <svg role="img" aria-label={`${days} of ${grace} days left to restore`} viewBox="0 0 132 132" width="132" height="132">
      <circle cx="66" cy="66" r={RADIUS} fill="none" stroke="var(--color-track)" strokeWidth="8" />
      <circle cx="66" cy="66" r={RADIUS} fill="none" stroke="var(--color-amber)" strokeWidth="8" strokeLinecap="round" strokeDasharray={`${left * CIRCUMFERENCE} ${CIRCUMFERENCE}`} transform="rotate(-90 66 66)" />
      <text x="66" y="68" textAnchor="middle" fontFamily="Instrument Serif, Georgia, serif" fontSize="40" fill="var(--color-ink)">{days || "<1"}</text>
      <text x="66" y="88" textAnchor="middle" fontFamily="Instrument Sans, system-ui, sans-serif" fontSize="11" fontWeight="600" fill="var(--color-faint)">{days > 1 ? "DAYS LEFT" : "DAY LEFT"}</text>
    </svg>
  );
}

export default function DeletedAccount({ me }: { me: Me }) {
  const client = useQueryClient();
  const config = useConfig();
  const restore = useMutation({
    mutationFn: () => api.post<Me>("/api/me/restore"),
    onSuccess: (user) => {
      client.setQueryData(keys.me, user);
      void client.invalidateQueries();
    },
  });
  const signOutHere = useMutation({
    mutationFn: signOut,
    onSuccess: () => {
      client.clear();
      window.location.assign("/");
    },
  });
  return (
    <Screen glow="dusk">
      <Brand />
      <Card radius="rounded-[2rem]" padding="px-5.5 py-6.5" className="mt-10">
        <div className="flex flex-col items-center gap-3.5 text-center">
          <Countdown until={me.deletion_scheduled_for!} grace={config.data?.deletion_grace_days ?? 30} />
          <h1 className="headline text-[2.125rem]">Your account is being deleted</h1>
          <p className="text-row text-muted">
            Everything will be permanently erased on <strong className="text-ink">{formatDate(me.deletion_scheduled_for)}</strong>.
            Your shared connections have already ended. Until then you can restore your private reminders and notes.
          </p>
        </div>
      </Card>
      {(restore.error || signOutHere.error) && <Notice tone="amber">{errorMessage(restore.error ?? signOutHere.error)}</Notice>}
      <div className="flex flex-col gap-1.5">
        <Button size="lg" className="w-full" onClick={() => restore.mutate()} busy={restore.isPending}>Restore my account</Button>
        <Button variant="text" className="w-full" onClick={() => signOutHere.mutate()} busy={signOutHere.isPending}>Sign out</Button>
      </div>
    </Screen>
  );
}
