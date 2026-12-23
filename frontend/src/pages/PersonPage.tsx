import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { ConnectionPanel } from "../components/ConnectionPanel";
import { Icon, Rings } from "../components/icons";
import { InviteOffer } from "../components/InviteOffer";
import { Screen } from "../components/Layout";
import { PersonForm, type PersonValues } from "../components/PersonForm";
import { CatchUpButtons, FriendStatus, ReachButtons } from "../components/ReachButtons";
import { SaveAccountCard } from "../components/SaveAccount";
import { useToast } from "../components/toast";
import { Avatar, BackLink, Banner, Button, Card, Field, Input, ListCard, LoadError, Notice, PillChoice, SectionTitle, Sheet, SheetActions, Spinner, TextAction } from "../components/ui";
import { api, ApiError, errorMessage } from "../lib/api";
import { firstName, formatLongDay, formatWeekday, MEDIUM_LABELS, sentence, todayIn } from "../lib/format";
import { keys, useConfig, useMe, usePerson, useRefresh } from "../lib/queries";
import type { Medium, PersonDetail } from "../lib/types";
import { PersonFormHeader } from "./NewPerson";

const HOW = (["voice_note", "call", "video", "text", "in_person"] as const).map((value) => ({ value: value as Medium, label: MEDIUM_LABELS[value] }));

function EditPerson({ person, onDone }: { person: PersonDetail; onDone: () => void }) {
  const client = useQueryClient();
  const config = useConfig();
  const refresh = useRefresh();
  const toast = useToast();
  const save = useMutation({
    mutationFn: (values: PersonValues) =>
      api.patch<PersonDetail>(`/api/people/${person.id}`, {
        display_name: values.display_name,
        layer: values.layer,
        cadence_days: values.cadence_days,
        reach_kind: values.reach_kind || null,
        reach_handle: values.reach_kind ? values.reach_handle : null,
        notes: values.notes || null,
      }),
    onSuccess: (saved) => {
      client.setQueryData(keys.person(person.id), saved);
      void refresh();
      onDone();
      toast("Saved");
    },
  });
  return (
    <Screen glow="hearth" nav>
      <BackLink to={`/people/${person.id}`}>{person.display_name}</BackLink>
      <PersonFormHeader title={`Edit ${firstName(person.display_name)}`} />
      {config.data ? (
        <PersonForm
          layers={config.data.layers}
          mode="edit"
          initial={{
            display_name: person.display_name,
            layer: person.layer,
            cadence_days: person.private_cadence_days,
            reach_kind: person.reach?.kind ?? "",
            reach_handle: person.reach?.handle ?? "",
            notes: person.notes ?? "",
          }}
          submitting={save.isPending}
          error={save.error ? errorMessage(save.error) : null}
          onSubmit={(values) => save.mutate(values)}
        />
      ) : config.error ? (
        <LoadError error={config.error} onRetry={() => void config.refetch()} />
      ) : (
        <Spinner />
      )}
    </Screen>
  );
}

function LogSheet({ person, open, onClose }: { person: PersonDetail; open: boolean; onClose: () => void }) {
  const refresh = useRefresh();
  const toast = useToast();
  const today = todayIn(useMe().data?.timezone);
  const [date, setDate] = useState(today);
  const [medium, setMedium] = useState<Medium>("voice_note");
  const log = useMutation({
    mutationFn: () => api.post(`/api/people/${person.id}/catch-ups`, { occurred_on: date, medium }),
    onSuccess: () => {
      void refresh();
      onClose();
      toast("Logged");
    },
  });
  return (
    <Sheet open={open} onClose={onClose} title="Log a catch-up" closable>
      <Field label="When">
        {(id) => <Input id={id} type="date" required max={today} value={date} onChange={(e) => setDate(e.target.value)} />}
      </Field>
      <PillChoice label="How" options={HOW} value={medium} onChange={setMedium} />
      {log.error && <Notice tone="amber">{errorMessage(log.error)}</Notice>}
      <SheetActions confirm="Log it" icon="check" onConfirm={() => date && log.mutate()} onCancel={onClose} busy={log.isPending} />
    </Sheet>
  );
}

export default function PersonPage() {
  const { id = "" } = useParams();
  const person = usePerson(id);
  const me = useMe();
  const refresh = useRefresh();
  const toast = useToast();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const [sheet, setSheet] = useState<"remove" | "log" | null>(null);
  const welcome = params.get("welcome") === "1";

  const act = useMutation({
    mutationFn: ({ path, body }: { path: string; body?: object }) => api.post(path, body ?? {}),
    onSuccess: () => refresh(),
    onError: (e) => toast(errorMessage(e)),
  });
  const remove = useMutation({
    mutationFn: () => api.del(`/api/people/${id}`),
    onSuccess: () => {
      void refresh();
      navigate("/people", { replace: true });
    },
  });

  if (person.isPending) return <Screen glow="meadow" nav><Spinner /></Screen>;
  const missing = person.error instanceof ApiError && person.error.status === 404;
  if (missing || !person.data) {
    return (
      <Screen glow="meadow" nav>
        <BackLink to="/people">People</BackLink>
        {missing ? <p className="py-16 text-center text-muted">This person isn't in your circle.</p> : <LoadError error={person.error} onRetry={() => void person.refetch()} />}
      </Screen>
    );
  }
  const p = person.data;
  const name = firstName(p.display_name);
  if (params.get("edit") === "1") return <EditPerson person={p} onDone={() => setParams({}, { replace: true })} />;

  return (
    <Screen glow={p.shared ? "dawn" : "meadow"} nav>
      <BackLink to="/people">People</BackLink>

      <header className="mt-1 flex items-center gap-4">
        <Avatar name={p.display_name} size="xl" />
        <div className="flex min-w-0 flex-col gap-1">
          <h1 className="headline text-[2.125rem] break-words">{p.display_name}</h1>
          <p className="text-row text-muted">{p.layer_label} · {sentence(p.cadence_description)}</p>
          {p.shared && (
            <p className="flex items-center gap-1.5 text-small font-semibold text-sage">
              <Rings size={16} stroke={3} />
              <span className="min-w-0 break-words">Staying close together{p.friend_name && firstName(p.friend_name) !== name ? ` with ${p.friend_name}` : ""}</span>
            </p>
          )}
        </div>
      </header>

      {welcome && (
        <Card tone="sage">
          <h2 className="text-title font-bold">You're now staying close with {name}</h2>
          <p className="mt-1.5 text-body text-muted">We'll gently remind you both, at the slower of your two rhythms. Neither of you can see the other's notes.</p>
        </Card>
      )}
      {welcome && me.data?.is_guest && <SaveAccountCard />}

      {p.connection?.goodbye_note && (
        <Card>
          <h2 className="text-over text-faint uppercase">{name} left a note</h2>
          <p className="mt-2 font-serif text-[1.375rem] leading-[1.35] break-words italic">“{p.connection.goodbye_note}”</p>
        </Card>
      )}

      {p.resting && (
        <Banner
          icon="pause"
          action={
            p.connection?.paused_by_me ? (
              <Button size="sm" variant="glass" disabled={act.isPending} onClick={() => act.mutate({ path: `/api/connections/${p.connection!.id}/resume` })}>Resume</Button>
            ) : undefined
          }
        >
          {p.resting.label}
          {p.resting.by_me && !p.connection?.paused_by_me && <>. <Link to="/status" className="font-bold text-amber underline">Change</Link></>}
        </Banner>
      )}

      {p.pending_catch_up_id && (
        <Card padding="px-4.5 py-4">
          <h2 className="text-title font-bold">Did you and {name} catch up?</h2>
          <div className="mt-2.5 flex gap-1.5">
            <Button size="sm" disabled={act.isPending} onClick={() => act.mutate({ path: `/api/catch-ups/${p.pending_catch_up_id}/confirm` })}><Icon name="check" size={16} /> Yes, we did</Button>
            <Button size="sm" variant="text" disabled={act.isPending} onClick={() => act.mutate({ path: `/api/catch-ups/${p.pending_catch_up_id}/dismiss` })}>Not yet</Button>
          </div>
        </Card>
      )}

      {!p.resting && (
        <Card>
          <div className="flex flex-col gap-3">
            <FriendStatus person={p} stacked />
            <p className="text-action font-semibold">
              {p.state === "due" ? `${name} might enjoy hearing from you this week.` : `Next gentle nudge around ${formatWeekday(p.next_around)}.`}
            </p>
            <ReachButtons person={p} />
            <CatchUpButtons person={p} />
            <TextAction onClick={() => setSheet("log")}>Log an earlier catch-up</TextAction>
          </div>
        </Card>
      )}

      {p.suggest_slower && (
        <Card tone="sage" padding="px-4.5 py-4">
          <h2 className="text-title font-bold">Want to make the rhythm with {name} a little slower?</h2>
          <div className="mt-2.5 flex gap-1.5">
            <Button size="sm" disabled={act.isPending} onClick={() => act.mutate({ path: `/api/people/${id}/slower`, body: { accept: true } })}>Yes, slower</Button>
            <Button size="sm" variant="text" disabled={act.isPending} onClick={() => act.mutate({ path: `/api/people/${id}/slower`, body: { accept: false } })}>Keep it</Button>
          </div>
        </Card>
      )}

      <SectionTitle action={<Button variant="text" size="sm" onClick={() => setParams({ edit: "1" })}><Icon name="pencil" size={16} /> Edit</Button>}>
        Private notes
      </SectionTitle>
      <Card>
        <div className="flex flex-col gap-2.5">
          {p.notes ? <p className="text-lead break-words whitespace-pre-wrap">{p.notes}</p> : <p className="text-lead text-muted">Nothing yet. Jot down what to ask {name} about next time.</p>}
          <p className="flex items-start gap-1.5 text-chip text-faint">
            <Icon name="lock" size={14} className="mt-0.5" /> Only you can see these.{p.shared && ` ${name} can't, even now you're connected.`}
          </p>
        </div>
      </Card>

      {p.history.length > 0 && (
        <>
          <SectionTitle>Catch-ups</SectionTitle>
          <ListCard>
            {p.history.map((h) => (
              <li key={h.id} className="flex min-h-19 items-center gap-3 py-2">
                <span className="flex-1 text-row">{formatLongDay(h.occurred_on)}</span>
                <span className="text-right text-small text-faint">
                  {h.medium ? MEDIUM_LABELS[h.medium] : "Caught up"}
                  {h.both_logged ? " · you both logged it" : h.logged_by_me ? "" : ` · logged by ${name}`}
                </span>
              </li>
            ))}
          </ListCard>
        </>
      )}

      {p.connection ? <ConnectionPanel person={p} /> : <InviteOffer person={p} />}

      <Button variant="text" size="sm" className="self-center" onClick={() => setSheet("remove")}>Remove {name} from my circle</Button>

      <LogSheet key={sheet === "log" ? "open" : "closed"} person={p} open={sheet === "log"} onClose={() => setSheet(null)} />
      <Sheet open={sheet === "remove"} onClose={() => setSheet(null)} title={`Remove ${name}?`}>
        <p className="text-body text-muted">
          This deletes {name} and your notes{p.shared ? ", and quietly ends the shared connection" : ""}. {name} isn't notified.
        </p>
        {remove.error && <Notice tone="amber">{errorMessage(remove.error)}</Notice>}
        <SheetActions confirm="Remove" icon="trash" onConfirm={() => remove.mutate()} onCancel={() => setSheet(null)} busy={remove.isPending} />
      </Sheet>
    </Screen>
  );
}
