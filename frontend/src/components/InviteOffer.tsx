import { useMutation } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import { api, errorMessage } from "../lib/api";
import { firstName, formatLongDay } from "../lib/format";
import { useRefresh } from "../lib/queries";
import type { InviteCreated, PersonDetail } from "../lib/types";
import { Icon, Rings } from "./icons";
import { Button, Card, Notice } from "./ui";

/** The optional mutual upgrade. Creating an invite opens the page where the user sends it. */
export function InviteOffer({ person }: { person: PersonDetail }) {
  const name = firstName(person.display_name);
  const refresh = useRefresh();
  const navigate = useNavigate();
  const create = useMutation({
    mutationFn: () => api.post<InviteCreated>(`/api/people/${person.id}/invite`),
    onSuccess: (invite) => {
      void refresh();
      // Only the link's hash is kept on the server, so the link travels in this tab's history.
      navigate(`/people/${person.id}/invite`, { state: { invite } });
    },
  });
  const cancel = useMutation({ mutationFn: () => api.del(`/api/people/${person.id}/invite`), onSuccess: () => void refresh() });
  const problem = create.error ?? cancel.error;

  return (
    <Card tone="sage" className="mt-2.5">
      <div className="flex flex-col items-start gap-2">
        <h2 className="flex items-center gap-2 text-title font-bold"><Rings size={24} className="text-sage" /> Stay close together</h2>
        {person.invite.state === "sent" ? (
          <>
            <p className="text-body text-muted">
              Invite sent. If {name} says yes, you'll both get gentle reminders. The link expires on{" "}
              {formatLongDay(person.invite.expires_at)}.
            </p>
            <Button variant="text" size="sm" className="-ml-2.5" onClick={() => cancel.mutate()} busy={cancel.isPending}>Cancel the invite</Button>
          </>
        ) : person.invite.state === "cooldown" ? (
          <p className="text-body text-muted">
            You can invite {name} again from {formatLongDay(person.invite.can_invite_after)}. Invites are spaced out so nobody feels pressed.
          </p>
        ) : (
          <>
            <p className="text-body text-muted">
              Invite {name} so you both get gentle reminders, and can see when the other is “Slow to reply”. Your notes stay
              private, and either of you can pause or leave without the other being told.
            </p>
            <Button className="mt-1" onClick={() => create.mutate()} busy={create.isPending}>
              {!create.isPending && <Icon name="send" />} Invite {name}
            </Button>
          </>
        )}
        {problem && <Notice tone="amber">{errorMessage(problem)}</Notice>}
      </div>
    </Card>
  );
}
