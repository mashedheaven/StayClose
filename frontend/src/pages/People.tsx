import { Plus, Users } from "lucide-react";
import { Link, useNavigate } from "react-router";
import { Avatar, Button, Chip, EmptyState, PageTitle, SectionTitle, Spinner } from "../components/ui";
import { errorMessage } from "../lib/api";
import { timingLabel } from "../lib/format";
import { usePeople } from "../lib/queries";
import type { Person } from "../lib/types";

function TimingChip({ person }: { person: Person }) {
  const label = timingLabel(person);
  if (person.state === "due") return <Chip tone="warm">{label}</Chip>;
  if (person.state === "soon") return <Chip tone="sage">{label}</Chip>;
  return <Chip>{label}</Chip>;
}

function SharedMark() {
  return (
    <svg viewBox="0 0 32 32" className="inline size-4 text-sage" aria-label="Staying close together" role="img">
      <circle cx="12" cy="16" r="8" fill="none" stroke="currentColor" strokeWidth="3" />
      <circle cx="20" cy="16" r="8" fill="none" stroke="currentColor" strokeWidth="3" />
    </svg>
  );
}

export default function People() {
  const people = usePeople();
  const navigate = useNavigate();
  if (people.isPending) return <Spinner />;
  if (people.error) return <p className="py-16 text-center text-muted">{errorMessage(people.error)}</p>;
  const { people: list, layers, limit } = people.data;
  const full = limit > 0 && list.length >= limit;

  return (
    <div>
      <PageTitle
        subtitle={limit > 0 ? `${list.length} of ${limit} in your circle` : `${list.length} in your circle`}
        action={
          <Button size="sm" onClick={() => navigate("/people/new")} disabled={full} className="mt-2">
            <Plus className="size-4" aria-hidden /> Add
          </Button>
        }
      >
        People
      </PageTitle>

      {list.length === 0 ? (
        <EmptyState icon={<Users className="size-6" />} title="Your circle is empty" action={<Button onClick={() => navigate("/people/new")}>Add someone</Button>}>
          Start with the few people you'd hate to drift from.
        </EmptyState>
      ) : (
        layers.map((layer) => {
          const members = list.filter((p) => p.layer === layer.size);
          if (members.length === 0) return null;
          return (
            <section key={layer.size}>
              <SectionTitle>{layer.label}</SectionTitle>
              <ul className="divide-y divide-line rounded-3xl border border-line bg-surface px-4">
                {members.map((p) => (
                  <li key={p.id}>
                    <Link to={`/people/${p.id}`} className="flex items-center gap-3 py-3.5">
                      <Avatar name={p.display_name} size="sm" />
                      <span className="min-w-0 flex-1">
                        <span className="flex items-center gap-1.5 font-medium">
                          <span className="truncate">{p.display_name}</span>
                          {p.shared && <SharedMark />}
                        </span>
                        {p.invite.state === "sent" && <span className="text-xs text-faint">Invite sent</span>}
                        {p.pending_catch_up_id && <span className="text-xs text-faint">Did you catch up?</span>}
                      </span>
                      <TimingChip person={p} />
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          );
        })
      )}

      {full && (
        <p className="mt-6 text-sm text-muted">
          Your circle is full. Fifteen is about the number of people research suggests we can keep close (Dunbar, 2025).
        </p>
      )}
    </div>
  );
}
