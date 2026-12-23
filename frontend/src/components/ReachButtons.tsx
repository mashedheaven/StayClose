import { useMutation } from "@tanstack/react-query";
import { Link } from "react-router";
import { api, errorMessage } from "../lib/api";
import { firstName } from "../lib/format";
import { useRefresh } from "../lib/queries";
import { reachOut } from "../lib/reach";
import type { Medium, Person } from "../lib/types";
import { Icon, type IconName } from "./icons";
import { useToast } from "./toast";
import { Avatar, Button, ButtonLink, Card, Chip, IconButton } from "./ui";

const ICONS: Record<Medium, IconName> = { voice_note: "mic", call: "phone", video: "video", text: "chat", in_person: "people", other: "check" };

/** One obvious way to say hello, and the others as small round buttons beside it. */
export function ReachButtons({ person }: { person: Person }) {
  const [first, ...others] = person.reach?.actions ?? [];
  if (!first) {
    return (
      <ButtonLink to={`/people/${person.id}?edit=1`} variant="tonal" size="sm" className="self-start">
        <Icon name="plus" size={16} /> Add how you reach {firstName(person.display_name)}
      </ButtonLink>
    );
  }
  const icon = (medium: Medium): IconName => (person.reach?.kind === "email" ? "mail" : ICONS[medium]);
  return (
    <div className="flex flex-wrap gap-2">
      <Button className="min-w-32 flex-1" onClick={() => reachOut(person, first)}>
        <Icon name={icon(first.medium)} /> {first.label}
      </Button>
      {others.map((action) => (
        <IconButton key={action.label} icon={icon(action.medium)} label={action.label} onClick={() => reachOut(person, action)} />
      ))}
    </div>
  );
}

export function CatchUpButtons({ person }: { person: Person }) {
  const refresh = useRefresh();
  const toast = useToast();
  const onError = (e: unknown) => toast(errorMessage(e));
  const caughtUp = useMutation({
    mutationFn: () => api.post(`/api/people/${person.id}/catch-ups`, {}),
    onSuccess: () => {
      toast(`Lovely. Logged your catch-up with ${firstName(person.display_name)}.`);
      return refresh(); // busy until the page shows it, so a second tap can't log it twice
    },
    onError,
  });
  const notThisWeek = useMutation({
    mutationFn: () => api.post(`/api/people/${person.id}/not-this-week`),
    onSuccess: () => {
      toast("No problem. We'll check back next week.");
      return refresh();
    },
    onError,
  });
  return (
    <div className="flex flex-wrap gap-1.5">
      <Button variant="tonal" size="sm" onClick={() => caughtUp.mutate()} busy={caughtUp.isPending}>
        {!caughtUp.isPending && <Icon name="check" size={16} />} We caught up
      </Button>
      {person.state === "due" && (
        <Button variant="text" size="sm" onClick={() => notThisWeek.mutate()} busy={notThisWeek.isPending}>Not this week</Button>
      )}
    </div>
  );
}

/** What a friend chose to share: never more than this. */
export function FriendStatus({ person, stacked = false }: { person: Person; stacked?: boolean }) {
  if (!person.friend_status) return null;
  const { availability, life_update } = person.friend_status;
  return (
    <div className={stacked ? "flex flex-col items-start gap-2.5" : "flex flex-wrap items-center gap-2"}>
      {availability === "slow" ? <Chip tone="amber" icon="hourglass">Slow to reply right now</Chip> : <Chip tone="sage">Open to hearing from you</Chip>}
      {life_update && <p className={stacked ? "text-body text-muted italic" : "min-w-0 text-small break-words text-muted italic"}>“{life_update}”</p>}
    </div>
  );
}

export function DuePersonCard({ person }: { person: Person }) {
  return (
    <Card>
      <div className="flex flex-col gap-3">
        <div className="flex items-start gap-3">
          <Avatar name={person.display_name} size="md" />
          <div className="flex min-w-0 flex-1 flex-col gap-0.5">
            <Link to={`/people/${person.id}`} className="text-lg leading-[1.35] font-bold break-words hover:text-sage-deep">{person.display_name}</Link>
            <p className="text-body text-muted">{firstName(person.display_name)} might enjoy hearing from you this week.</p>
          </div>
        </div>
        <FriendStatus person={person} />
        <ReachButtons person={person} />
        <CatchUpButtons person={person} />
      </div>
    </Card>
  );
}
