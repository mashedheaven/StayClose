import { useMutation } from "@tanstack/react-query";
import { Heart, Leaf, UserPlus } from "lucide-react";
import { Link, useNavigate } from "react-router";
import { DuePersonCard } from "../components/ReachButtons";
import { SaveAccountCard } from "../components/SaveAccount";
import { useToast } from "../components/toast";
import { Avatar, Button, Card, EmptyState, SectionTitle, Spinner } from "../components/ui";
import { api, errorMessage } from "../lib/api";
import { firstName, timingLabel } from "../lib/format";
import { useMe, useRefresh, useToday } from "../lib/queries";

export default function Today() {
  const today = useToday();
  const me = useMe();
  const refresh = useRefresh();
  const toast = useToast();
  const navigate = useNavigate();

  const act = useMutation({
    mutationFn: ({ path, body }: { path: string; body?: object }) => api.post(path, body ?? {}),
    onSuccess: () => void refresh(),
    onError: (e) => toast(errorMessage(e)),
  });

  if (today.isPending) return <Spinner />;
  if (today.error) return <p className="py-16 text-center text-muted">{errorMessage(today.error)}</p>;
  const t = today.data;
  const dateLine = new Date().toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" });

  return (
    <div>
      <header className="mb-6">
        <p className="text-sm font-semibold text-faint">{dateLine}</p>
        <h1 className="mt-1 font-serif text-[2rem] leading-tight font-semibold tracking-tight">{t.greeting}</h1>
      </header>

      {t.mode !== "active" && (
        <Card tone="warm" className="mb-4">
          <p>
            {t.mode === "quiet" ? "Quiet mode is on, so reminders are resting." : "You're away, so everything is resting."}{" "}
            <Link to="/status" className="font-semibold underline">Change</Link>
          </p>
        </Card>
      )}

      {me.data?.is_guest && <SaveAccountCard />}

      {t.nudges.map((nudge) => (
        <Card key={nudge.id} tone="heart" className="mb-3">
          <p className="flex items-center gap-2 text-lg font-semibold">
            <Heart className="size-5 fill-current text-heart" aria-hidden /> {nudge.from} is thinking of you
          </p>
          <p className="mt-1 text-sm text-muted">No reply needed. Just a little warmth.</p>
          <Button size="sm" variant="quiet" className="mt-3" disabled={act.isPending} onClick={() => act.mutate({ path: `/api/nudges/${nudge.id}/seen` })}>
            Thank you 💛
          </Button>
        </Card>
      ))}

      {t.confirmations.map((c) => (
        <Card key={c.id} className="mb-3">
          <p className="text-lg font-semibold">Did you and {firstName(c.name)} catch up?</p>
          <div className="mt-3 flex gap-2">
            <Button size="sm" disabled={act.isPending} onClick={() => act.mutate({ path: `/api/catch-ups/${c.id}/confirm` })}>👍 Yes, we did</Button>
            <Button size="sm" variant="ghost" disabled={act.isPending} onClick={() => act.mutate({ path: `/api/catch-ups/${c.id}/dismiss` })}>Not yet</Button>
          </div>
        </Card>
      ))}

      {t.slower.map((s) => (
        <Card key={s.id} tone="sage" className="mb-3">
          <p className="font-semibold">Want to make the rhythm with {firstName(s.name)} a little slower?</p>
          <p className="mt-1 text-sm text-muted">Some friendships breathe at a different pace. That's fine.</p>
          <div className="mt-3 flex gap-2">
            <Button size="sm" disabled={act.isPending} onClick={() => act.mutate({ path: `/api/people/${s.id}/slower`, body: { accept: true } })}>Yes, slower</Button>
            <Button size="sm" variant="ghost" disabled={act.isPending} onClick={() => act.mutate({ path: `/api/people/${s.id}/slower`, body: { accept: false } })}>Keep it</Button>
          </div>
        </Card>
      ))}

      {t.people_count === 0 ? (
        <EmptyState
          icon={<UserPlus className="size-6" />}
          title="Who do you want to stay close to?"
          action={<Button onClick={() => navigate("/people/new")}>Add someone</Button>}
        >
          Add a few people you'd hate to drift from. They won't be notified.
        </EmptyState>
      ) : t.due.length === 0 ? (
        <EmptyState icon={<Leaf className="size-6" />} title="Nobody's waiting on you today">
          Enjoy your day. We'll let you know when someone might enjoy hearing from you.
        </EmptyState>
      ) : (
        <>
          <SectionTitle>This week</SectionTitle>
          <div className="space-y-3">
            {t.due.map((person) => <DuePersonCard key={person.id} person={person} />)}
          </div>
          {t.more_due > 0 && (
            <p className="mt-3 text-sm text-muted">
              {t.more_due} more when you're ready. <Link to="/people" className="font-semibold text-sage">See everyone</Link>
            </p>
          )}
        </>
      )}

      {t.upcoming.length > 0 && (
        <>
          <SectionTitle>Coming up</SectionTitle>
          <ul className="divide-y divide-line rounded-3xl border border-line bg-surface px-4">
            {t.upcoming.map((p) => (
              <li key={p.id}>
                <Link to={`/people/${p.id}`} className="flex items-center gap-3 py-3">
                  <Avatar name={p.display_name} size="sm" />
                  <span className="flex-1 font-medium">{p.display_name}</span>
                  <span className="text-sm text-faint">{timingLabel(p)}</span>
                </Link>
              </li>
            ))}
          </ul>
        </>
      )}

      <footer className="mt-10 mb-4 space-y-2 text-center text-sm">
        {t.caught_up_line && <p className="font-medium text-sage">{t.caught_up_line}</p>}
        <p className="text-faint italic">{t.reassurance}</p>
      </footer>
    </div>
  );
}
