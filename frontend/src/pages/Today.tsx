import { useMutation } from "@tanstack/react-query";
import { Link } from "react-router";
import { Icon } from "../components/icons";
import { Screen } from "../components/Layout";
import { DuePersonCard } from "../components/ReachButtons";
import { SaveAccountCard } from "../components/SaveAccount";
import { useToast } from "../components/toast";
import { Avatar, Banner, Button, ButtonLink, Card, EmptyState, ListCard, LoadError, SectionTitle, Spinner } from "../components/ui";
import { api, errorMessage } from "../lib/api";
import { firstName, formatToday, timingLabel } from "../lib/format";
import { useMe, useRefresh, useToday } from "../lib/queries";

export default function Today() {
  const today = useToday();
  const me = useMe();
  const refresh = useRefresh();
  const toast = useToast();

  const act = useMutation({
    mutationFn: ({ path, body }: { path: string; body?: object }) => api.post(path, body ?? {}),
    onSuccess: () => refresh(), // the buttons wait for the page to catch up, so nothing is answered twice
    onError: (e) => toast(errorMessage(e)),
  });

  if (today.isPending) return <Screen glow="meadow" nav><Spinner /></Screen>;
  if (!today.data) return <Screen glow="meadow" nav><LoadError error={today.error} onRetry={() => void today.refetch()} /></Screen>;
  const t = today.data;
  const quietDay = t.due.length === 0;

  return (
    <Screen glow={quietDay ? "dusk" : "meadow"} nav>
      <header className="flex flex-col gap-1.5">
        <p className="text-over text-muted uppercase">{formatToday()}</p>
        <h1 className="headline flex items-center gap-2.5 text-[2.625rem]">
          {t.greeting} <Icon name="leaf" size={28} stroke={1.6} className="text-sage" />
        </h1>
      </header>

      {t.mode !== "active" && (
        <Banner icon={t.mode === "quiet" ? "wind" : "moon"}>
          {t.mode === "quiet" ? "Quiet mode is on, so reminders are resting." : "You're away, so everything is resting."}{" "}
          <Link to="/status" className="font-bold text-amber underline">Change</Link>
        </Banner>
      )}

      {me.data?.is_guest && <SaveAccountCard />}

      {t.nudges.map((nudge) => (
        <Card key={nudge.id} tone="rose" padding="px-4.5 py-4">
          <div className="flex flex-col items-start gap-1.5">
            <h2 className="flex items-center gap-2 text-title font-bold">
              <Icon name="heart" size={20} filled className="text-rose" /> {firstName(nudge.from)} is thinking of you
            </h2>
            <p className="text-note text-muted">No reply needed. Just a little warmth.</p>
            <Button size="sm" variant="rose" className="mt-1" disabled={act.isPending} onClick={() => act.mutate({ path: `/api/nudges/${nudge.id}/seen` })}>Thank you</Button>
          </div>
        </Card>
      ))}

      {t.confirmations.map((c) => (
        <Card key={c.id} padding="px-4.5 py-4">
          <h2 className="text-title font-bold">Did you and {firstName(c.name)} catch up?</h2>
          <div className="mt-2.5 flex gap-1.5">
            <Button size="sm" disabled={act.isPending} onClick={() => act.mutate({ path: `/api/catch-ups/${c.id}/confirm` })}><Icon name="check" size={16} /> Yes, we did</Button>
            <Button size="sm" variant="text" disabled={act.isPending} onClick={() => act.mutate({ path: `/api/catch-ups/${c.id}/dismiss` })}>Not yet</Button>
          </div>
        </Card>
      ))}

      {t.slower.map((s) => (
        <Card key={s.id} tone="sage" padding="px-4.5 py-4">
          <h2 className="text-title font-bold">Want to make the rhythm with {firstName(s.name)} a little slower?</h2>
          <p className="mt-1.5 text-note text-muted">Some friendships breathe at a different pace. That's fine.</p>
          <div className="mt-2.5 flex gap-1.5">
            <Button size="sm" disabled={act.isPending} onClick={() => act.mutate({ path: `/api/people/${s.id}/slower`, body: { accept: true } })}>Yes, slower</Button>
            <Button size="sm" variant="text" disabled={act.isPending} onClick={() => act.mutate({ path: `/api/people/${s.id}/slower`, body: { accept: false } })}>Keep it</Button>
          </div>
        </Card>
      ))}

      {t.people_count === 0 ? (
        <EmptyState icon="people" title="Who do you want to stay close to?" action={<ButtonLink to="/people/new"><Icon name="plus" /> Add someone</ButtonLink>}>
          Add a few people you'd hate to drift from. They won't be notified.
        </EmptyState>
      ) : quietDay ? (
        <EmptyState icon="leaf" title="Nobody's waiting on you today">
          Enjoy your day. We'll let you know when someone might enjoy hearing from you.
        </EmptyState>
      ) : (
        <>
          <SectionTitle>This week</SectionTitle>
          {t.due.map((person) => <DuePersonCard key={person.id} person={person} />)}
          {t.more_due > 0 && (
            <p className="text-note text-muted">
              {t.more_due} more when you're ready. <Link to="/people" className="font-semibold text-sage">See everyone</Link>
            </p>
          )}
        </>
      )}

      {t.upcoming.length > 0 && (
        <>
          <SectionTitle>Coming up</SectionTitle>
          <ListCard>
            {t.upcoming.map((p) => (
              <li key={p.id}>
                <Link to={`/people/${p.id}`} className="flex min-h-19 items-center gap-3 py-2">
                  <Avatar name={p.display_name} size="xs" />
                  <span className="min-w-0 flex-1 truncate text-lead font-medium">{p.display_name}</span>
                  <span className="text-small text-faint">{timingLabel(p)}</span>
                </Link>
              </li>
            ))}
          </ListCard>
        </>
      )}

      <footer className="mt-3 flex flex-col gap-1 text-center">
        {t.caught_up_line && <p className="text-body font-semibold text-sage">{t.caught_up_line}</p>}
        <p className="text-small text-muted italic">{t.reassurance}</p>
      </footer>
    </Screen>
  );
}
