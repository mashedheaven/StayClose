import { browserSupportsWebAuthn } from "@simplewebauthn/browser";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { KeyRound } from "lucide-react";
import { type FormEvent, useState } from "react";
import { api, errorMessage } from "../lib/api";
import { passkeyError, registerPasskey } from "../lib/passkeys";
import { keys } from "../lib/queries";
import { useToast } from "./toast";
import { Button, Card, Input, Notice } from "./ui";

/** Guests joined from an invite with only a name. Nudge them, once, to keep the account. */
export function SaveAccountCard() {
  const client = useQueryClient();
  const toast = useToast();
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const addEmail = useMutation({
    mutationFn: () => api.post("/api/me/email", { email: email.trim() }),
    onSuccess: () => setSent(true),
  });
  const passkey = useMutation({
    mutationFn: () => registerPasskey("Passkey"),
    onSuccess: () => {
      toast("Passkey saved. You can sign in on any device that syncs it.");
      void client.invalidateQueries({ queryKey: keys.me });
    },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    if (email.trim()) addEmail.mutate();
  }

  return (
    <Card tone="sage" className="mb-4">
      <h2 className="flex items-center gap-2 font-semibold">
        <KeyRound className="size-5 text-sage" aria-hidden /> Keep your account
      </h2>
      <p className="mt-1 text-[0.95rem] text-muted">
        You joined with just your name. Add an email or a passkey so you can get back in if you switch phones or clear this
        browser.
      </p>
      {sent ? (
        <p className="mt-3 font-medium">Check your inbox to confirm {email}.</p>
      ) : (
        <form onSubmit={submit} className="mt-3 flex gap-2">
          <Input type="email" required placeholder="you@example.com" value={email} onChange={(e) => setEmail(e.target.value)} aria-label="Email" />
          <Button type="submit" busy={addEmail.isPending}>Add</Button>
        </form>
      )}
      {browserSupportsWebAuthn() && (
        <Button variant="quiet" size="sm" className="mt-3" onClick={() => passkey.mutate()} busy={passkey.isPending}>
          Create a passkey instead
        </Button>
      )}
      {(addEmail.error || passkey.error) && (
        <div className="mt-3">
          <Notice tone="warm">{addEmail.error ? errorMessage(addEmail.error) : passkeyError(passkey.error)}</Notice>
        </div>
      )}
    </Card>
  );
}
