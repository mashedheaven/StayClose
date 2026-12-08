import { useMutation } from "@tanstack/react-query";
import { ChevronLeft, Lock, Pencil } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { ConnectionPanel } from "../components/ConnectionPanel";
import { InviteCard } from "../components/InviteCard";
import { PersonForm, type PersonValues } from "../components/PersonForm";
import { CatchUpButtons, FriendStatusLine, ReachButtons } from "../components/ReachButtons";
import { SaveAccountCard } from "../components/SaveAccount";
import { useToast } from "../components/toast";
import { Avatar, Button, Card, Field, Input, Modal, Notice, SectionTitle, Select, Spinner } from "../components/ui";
import { api, ApiError, errorMessage } from "../lib/api";
import { firstName, formatDate, formatDay, MEDIUM_LABELS } from "../lib/format";
import { useConfig, useMe, usePerson, useRefresh } from "../lib/queries";
import type { Medium } from "../lib/types";

function todayIso(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export default function PersonPage() {
  const { id = "" } = useParams();
  const person = usePerson(id);
  const config = useConfig();
  const me = useMe();
  const refresh = useRefresh();
  const toast = useToast();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const editing = params.get("edit") === "1";
  const welcome = params.get("welcome") === "1";
  const [modal, setModal] = useState<"remove" | "earlier" | null>(null);
  const [earlierDate, setEarlierDate] = useState(todayIso());
  const [earlierMedium, setEarlierMedium] = useState<Medium>("call");

  const save = useMutation({
    mutationFn: (values: PersonValues) =>
      api.patch(`/api/people/${id}`, {
        display_name: values.display_name,
        layer: values.layer,
        cadence_days: values.cadence_days,
        reach_kind: values.reach_kind || null,
        reach_handle: values.reach_kind ? values.reach_handle : null,
        notes: values.notes || null,
      }),
    onSuccess: () => {
      void refresh();
      setParams({});
      toast("Saved");
    },
  });
  const act = useMutation({
    mutationFn: ({ path, body }: { path: string; body?: object }) => api.post(path, body ?? {}),
    onSuccess: () => void refresh(),
    onError: (e) => toast(errorMessage(e)),
  });
  const remove = useMutation({
    mutationFn: () => api.del(`/api/people/${id}`),
    onSuccess: () => {
      void refresh();
      navigate("/people", { replace: true });
    },
  });

  if (person.isPending || !config.data) return <Spinner />;
  if (person.error) {
    const missing = person.error instanceof ApiError && person.error.status === 404;
    return <p className="py-16 text-center text-muted">{missing ? "This person isn't in your circle." : errorMessage(person.error)}</p>;
  }
  const p = person.data;
  const name = firstName(p.display_name);

  return (
    <div>
      <Link to="/people" className="mb-4 inline-flex items-center gap-1 text-sm font-semibold text-muted">
        <ChevronLeft className="size-4" aria-hidden /> People
      </Link>

      <header className="mb-6 flex items-center gap-4">
        <Avatar name={p.display_name} size="lg" />
        <div className="min-w-0">
          <h1 className="truncate font-serif text-3xl font-semibold tracking-tight">{p.display_name}</h1>
          <p className="text-muted">
            {p.layer_label} · {p.cadence_description}
          </p>
          {p.shared && p.friend_name && <p className="text-sm text-sage">Staying close together with {p.friend_name}</p>}
        </div>
      </header>

      {welcome && (
        <Card tone="sage" className="mb-4">
          <h2 className="text-lg font-semibold">You're now staying close with {name} 🌱</h2>
          <p className="mt-1 text-[0.95rem] text-muted">
            We'll gently remind you both, at the slower of your two rhythms. Neither of you can see the other's notes.
          </p>
        </Card>
      )}
      {welcome && me.data?.is_guest && <SaveAccountCard />}

      {p.connection?.goodbye_note && (
        <Card className="mb-4">
          <p className="text-sm font-semibold text-faint">{name} left a note</p>
          <p className="mt-1 font-serif text-lg italic">“{p.connection.goodbye_note}”</p>
        </Card>
      )}

      {p.resting && (
        <Card tone="warm" className="mb-4">
          <p className="font-medium">{p.resting.label}</p>
          {p.connection?.paused_by_me ? (
            <Button size="sm" variant="quiet" className="mt-3" disabled={act.isPending} onClick={() => act.mutate({ path: `/api/connections/${p.connection!.id}/resume` })}>
              Resume reminders
            </Button>
          ) : p.resting.by_me ? (
            <Link to="/status" className="mt-2 inline-block text-sm font-semibold underline">Change your mode</Link>
          ) : null}
        </Card>
      )}

      {p.pending_catch_up_id && (
        <Card className="mb-4">
          <p className="text-lg font-semibold">Did you and {name} catch up?</p>
          <div className="mt-3 flex gap-2">
            <Button size="sm" disabled={act.isPending} onClick={() => act.mutate({ path: `/api/catch-ups/${p.pending_catch_up_id}/confirm` })}>👍 Yes, we did</Button>
            <Button size="sm" variant="ghost" disabled={act.isPending} onClick={() => act.mutate({ path: `/api/catch-ups/${p.pending_catch_up_id}/dismiss` })}>Not yet</Button>
          </div>
        </Card>
      )}

      {editing ? (
        <Card>
          <PersonForm
            layers={config.data.layers}
            mode="edit"
            initial={{
              display_name: p.display_name,
              layer: p.layer,
              cadence_days: p.private_cadence_days,
              reach_kind: p.reach?.kind ?? "",
              reach_handle: p.reach?.handle ?? "",
              notes: p.notes ?? "",
            }}
            submitting={save.isPending}
            error={save.error ? errorMessage(save.error) : null}
            onSubmit={(values) => save.mutate(values)}
            onCancel={() => setParams({})}
          />
        </Card>
      ) : (
        <>
          {!p.resting && (
            <Card>
              {p.friend_status && <FriendStatusLine person={p} />}
              <p className="mt-2 font-medium">
                {p.state === "due" ? `${name} might enjoy hearing from you this week.` : `Next gentle nudge around ${formatDay(p.next_around)}.`}
              </p>
              <ReachButtons person={p} />
              <CatchUpButtons person={p} />
              <button type="button" className="mt-2 text-sm text-muted underline" onClick={() => setModal("earlier")}>
                Log an earlier catch-up
              </button>
            </Card>
          )}

          {p.suggest_slower && (
            <Card tone="sage" className="mt-4">
              <p className="font-semibold">Want to make the rhythm with {name} a little slower?</p>
              <div className="mt-3 flex gap-2">
                <Button size="sm" disabled={act.isPending} onClick={() => act.mutate({ path: `/api/people/${id}/slower`, body: { accept: true } })}>Yes, slower</Button>
                <Button size="sm" variant="ghost" disabled={act.isPending} onClick={() => act.mutate({ path: `/api/people/${id}/slower`, body: { accept: false } })}>Keep it</Button>
              </div>
            </Card>
          )}

          <SectionTitle action={<Button variant="ghost" size="sm" onClick={() => setParams({ edit: "1" })}><Pencil className="size-4" aria-hidden /> Edit</Button>}>
            Private notes
          </SectionTitle>
          <Card>
            {p.notes ? <p className="whitespace-pre-wrap">{p.notes}</p> : <p className="text-muted">Nothing yet. Jot down what to ask {name} about next time.</p>}
            <p className="mt-3 flex items-center gap-1.5 text-xs text-faint"><Lock className="size-3.5" aria-hidden /> Only you can see these.</p>
          </Card>

          {p.history.length > 0 && (
            <>
              <SectionTitle>Catch-ups</SectionTitle>
              <ul className="divide-y divide-line rounded-3xl border border-line bg-surface px-4">
                {p.history.map((h) => (
                  <li key={h.id} className="flex items-center justify-between gap-3 py-3 text-[0.95rem]">
                    <span>{formatDate(h.occurred_on)}</span>
                    <span className="text-muted">
                      {h.medium ? MEDIUM_LABELS[h.medium] : "Caught up"}
                      {h.both_logged ? " · you both logged it" : h.shared && !h.logged_by_me ? ` · logged by ${name}` : ""}
                    </span>
                  </li>
                ))}
              </ul>
            </>
          )}

          <div className="mt-8">{p.connection ? <ConnectionPanel person={p} /> : <InviteCard person={p} />}</div>

          <div className="mt-8 mb-4 flex justify-center">
            <Button variant="ghost" size="sm" onClick={() => setModal("remove")}>Remove {name} from my circle</Button>
          </div>
        </>
      )}

      <Modal open={modal === "remove"} onClose={() => setModal(null)} title={`Remove ${name}?`}>
        <p className="text-muted">
          This deletes {name} and your notes{p.shared ? ", and quietly ends the shared connection" : ""}. {name} isn't notified.
        </p>
        {remove.error && <div className="mt-3"><Notice tone="warm">{errorMessage(remove.error)}</Notice></div>}
        <div className="mt-5 flex gap-2">
          <Button onClick={() => remove.mutate()} busy={remove.isPending}>Remove</Button>
          <Button variant="ghost" onClick={() => setModal(null)}>Cancel</Button>
        </div>
      </Modal>

      <Modal open={modal === "earlier"} onClose={() => setModal(null)} title="Log a catch-up">
        <Field label="When">
          {(fid) => <Input id={fid} type="date" max={todayIso()} value={earlierDate} onChange={(e) => setEarlierDate(e.target.value)} />}
        </Field>
        <Field label="How">
          {(fid) => (
            <Select id={fid} value={earlierMedium} onChange={(e) => setEarlierMedium(e.target.value as Medium)}>
              {(Object.keys(MEDIUM_LABELS) as Medium[]).map((m) => <option key={m} value={m}>{MEDIUM_LABELS[m]}</option>)}
            </Select>
          )}
        </Field>
        <div className="mt-5 flex gap-2">
          <Button
            busy={act.isPending}
            onClick={() =>
              act.mutate(
                { path: `/api/people/${id}/catch-ups`, body: { occurred_on: earlierDate, medium: earlierMedium } },
                { onSuccess: () => { setModal(null); toast("Logged 🌱"); } },
              )
            }
          >
            Log it
          </Button>
          <Button variant="ghost" onClick={() => setModal(null)}>Cancel</Button>
        </div>
      </Modal>
    </div>
  );
}
