import { useMutation, useQueryClient } from "@tanstack/react-query";
import { PlainLayout } from "../components/Layout";
import { Brand, Button, Notice } from "../components/ui";
import { api, errorMessage } from "../lib/api";
import { formatDate } from "../lib/format";
import { signOut } from "../lib/session";
import { keys } from "../lib/queries";
import type { Me } from "../lib/types";

export default function DeletedAccount({ me }: { me: Me }) {
  const client = useQueryClient();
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
    <PlainLayout>
      <Brand />
      <h1 className="mt-12 font-serif text-4xl font-semibold tracking-tight">Your account is being deleted</h1>
      <p className="mt-3 text-muted">
        Everything will be permanently erased on <strong className="text-ink">{formatDate(me.deletion_scheduled_for)}</strong>.
        Your shared connections have already ended. Until then you can restore your private reminders and notes.
      </p>
      <div className="mt-8 flex flex-col gap-3">
        <Button size="lg" onClick={() => restore.mutate()} busy={restore.isPending}>Restore my account</Button>
        <Button size="lg" variant="ghost" onClick={() => signOutHere.mutate()} busy={signOutHere.isPending}>Sign out</Button>
      </div>
      {restore.error && <div className="mt-4"><Notice tone="warm">{errorMessage(restore.error)}</Notice></div>}
    </PlainLayout>
  );
}
