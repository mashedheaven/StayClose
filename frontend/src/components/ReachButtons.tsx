import { useMutation } from "@tanstack/react-query";
import { Check, Mail, MessageCircle, Mic, Phone, Plus, Video } from "lucide-react";
import { Link } from "react-router";
import { api, errorMessage } from "../lib/api";
import { firstName } from "../lib/format";
import { useRefresh } from "../lib/queries";
import { reachOut } from "../lib/reach";
import type { Medium, Person } from "../lib/types";
import { useToast } from "./toast";
import { Avatar, Button, Card, Chip } from "./ui";

const ICONS: Partial<Record<Medium, typeof Mic>> = { voice_note: Mic, call: Phone, video: Video, text: MessageCircle };

export function ReachButtons({ person, compact = false }: { person: Person; compact?: boolean }) {
  const actions = person.reach?.actions ?? [];
  if (actions.length === 0) {
    return (
      <Link
        to={`/people/${person.id}?edit=1`}
        className="mt-4 inline-flex items-center gap-1.5 text-sm font-semibold text-sage"
      >
        <Plus className="size-4" aria-hidden /> Add how you reach {firstName(person.display_name)}
      </Link>
    );
  }
  return (
    <div className="mt-4 flex flex-wrap gap-2">
      {actions.map((action, index) => {
        const Icon = person.reach?.kind === "email" ? Mail : ICONS[action.medium] ?? MessageCircle;
        return (
          <Button
            key={action.label}
            variant={index === 0 ? "primary" : "quiet"}
            size={compact ? "sm" : "md"}
            onClick={() => reachOut(person, action)}
          >
            <Icon className="size-4" aria-hidden />
            {action.label}
          </Button>
        );
      })}
    </div>
  );
}

export function CatchUpButtons({ person }: { person: Person }) {
  const refresh = useRefresh();
  const toast = useToast();
  const caughtUp = useMutation({
    mutationFn: () => api.post(`/api/people/${person.id}/catch-ups`, {}),
    onSuccess: () => {
      toast(`Lovely. Logged your catch-up with ${firstName(person.display_name)} 🌱`);
      void refresh();
    },
    onError: (e) => toast(errorMessage(e)),
  });
  const notThisWeek = useMutation({
    mutationFn: () => api.post(`/api/people/${person.id}/not-this-week`),
    onSuccess: () => {
      toast("No problem. We'll check back next week.");
      void refresh();
    },
    onError: (e) => toast(errorMessage(e)),
  });
  return (
    <div className="mt-3 flex flex-wrap gap-1">
      <Button variant="secondary" size="sm" onClick={() => caughtUp.mutate()} busy={caughtUp.isPending}>
        <Check className="size-4" aria-hidden /> We caught up
      </Button>
      {person.state === "due" && (
        <Button variant="ghost" size="sm" onClick={() => notThisWeek.mutate()} busy={notThisWeek.isPending}>
          Not this week
        </Button>
      )}
    </div>
  );
}

export function FriendStatusLine({ person }: { person: Person }) {
  if (!person.friend_status) return null;
  const { availability, life_update } = person.friend_status;
  return (
    <div className="mt-2 space-y-1">
      {availability === "slow" ? <Chip tone="warm">⏳ Slow to reply right now</Chip> : <Chip tone="sage">Open to hearing from you</Chip>}
      {life_update && <p className="text-sm text-muted italic">“{life_update}”</p>}
    </div>
  );
}

export function DuePersonCard({ person }: { person: Person }) {
  return (
    <Card>
      <div className="flex items-start gap-3">
        <Avatar name={person.display_name} />
        <div className="min-w-0 flex-1">
          <Link to={`/people/${person.id}`} className="text-lg font-semibold hover:underline">
            {person.display_name}
          </Link>
          <p className="text-[0.95rem] text-muted">{firstName(person.display_name)} might enjoy hearing from you this week.</p>
          <FriendStatusLine person={person} />
        </div>
      </div>
      <ReachButtons person={person} />
      <CatchUpButtons person={person} />
    </Card>
  );
}
