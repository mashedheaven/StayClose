import { Link } from "react-router";
import { EmptyCircle, YourCircle } from "../components/Circle";
import { Icon, Rings } from "../components/icons";
import { Screen } from "../components/Layout";
import { Avatar, ButtonLink, Card, Chip, type ChipTone, ListCard, SectionTitle, Spinner } from "../components/ui";
import { errorMessage } from "../lib/api";
import { RINGS } from "../lib/circle";
import { timingLabel } from "../lib/format";
import { usePeople } from "../lib/queries";
import type { Layer, Person } from "../lib/types";

const TONES: Partial<Record<Person["state"], ChipTone>> = { due: "amber", soon: "sage" };
const SHORT_NAMES: Record<Layer, string> = { 5: "Inner", 15: "Close", 50: "Wider", 150: "In touch" };

function PersonRow({ person }: { person: Person }) {
  const note = person.pending_catch_up_id ? "Did you catch up?" : person.invite.state === "sent" ? "Invite sent" : null;
  return (
    <li>
      <Link to={`/people/${person.id}`} className="flex min-h-19 items-center gap-3 py-2">
        <Avatar name={person.display_name} />
        <span className="flex min-w-0 flex-1 flex-col gap-px">
          <span className="flex min-w-0 items-center gap-1.5">
            <span className="truncate text-lead font-semibold">{person.display_name}</span>
            {person.shared && <Rings size={16} stroke={3} label="Staying close together" className="text-sage" />}
          </span>
          {note && <span className="text-chip text-faint">{note}</span>}
        </span>
        <Chip tone={TONES[person.state]}>{timingLabel(person)}</Chip>
      </Link>
    </li>
  );
}

export default function People() {
  const people = usePeople();
  if (people.isPending) return <Screen glow="dawn" nav><Spinner /></Screen>;
  if (people.error) return <Screen glow="dawn" nav><p className="py-16 text-center text-muted">{errorMessage(people.error)}</p></Screen>;
  const { people: list, layers, limit } = people.data;
  const full = limit > 0 && list.length >= limit;
  const inLayer = (layer: Layer) => list.filter((p) => p.layer === layer);

  return (
    <Screen glow="dawn" nav>
      <header className="flex items-end justify-between gap-2.5">
        <div className="flex flex-col gap-1">
          <h1 className="headline text-[2.625rem]">People</h1>
          <p className="text-body text-muted">{limit > 0 ? `${list.length} of ${limit} in your circle` : `${list.length} in your circle`}</p>
        </div>
        {!full && <ButtonLink to="/people/new" size="sm"><Icon name="plus" size={16} /> Add</ButtonLink>}
      </header>

      {list.length === 0 ? (
        <Card radius="rounded-hero" padding="px-4 pt-4" className="overflow-hidden">
          <div className="flex flex-col items-center gap-1.5 pb-2 text-center">
            <h2 className="text-[1.1875rem] leading-[1.3] font-bold tracking-[-0.01em]">Your circle is empty</h2>
            <p className="text-body text-muted">Start with the few people you'd hate to drift from.</p>
          </div>
          <EmptyCircle />
        </Card>
      ) : (
        <>
          <Card radius="rounded-hero" padding="px-4 pt-3.5 pb-3.5" className="overflow-hidden">
            <YourCircle people={list} />
            <ul aria-label="How many people are on each ring" className="mt-2.5 flex flex-wrap justify-center gap-x-3.5 gap-y-1">
              {RINGS.filter((ring) => inLayer(ring.layer).length > 0).map((ring) => (
                <li key={ring.layer} className="flex items-center gap-1.5 text-chip">
                  <span aria-hidden className="size-3.25 rounded-full border-[1.5px]" style={{ borderColor: `rgb(var(--ring) / ${ring.opacity})` }} />
                  <span className="text-muted">{SHORT_NAMES[ring.layer]}</span>
                  <span className="font-bold">{inLayer(ring.layer).length}</span>
                </li>
              ))}
            </ul>
          </Card>

          {layers.map((layer) => {
            const members = inLayer(layer.size);
            return members.length === 0 ? null : (
              <section key={layer.size} className="flex flex-col gap-4">
                <SectionTitle>{layer.label}</SectionTitle>
                <ListCard>{members.map((p) => <PersonRow key={p.id} person={p} />)}</ListCard>
              </section>
            );
          })}
        </>
      )}

      {full && (
        <p className="mt-2 text-small text-muted">
          Your circle is full. Fifteen is about the number of people research suggests we can keep close (Dunbar, 2025).
        </p>
      )}
    </Screen>
  );
}
