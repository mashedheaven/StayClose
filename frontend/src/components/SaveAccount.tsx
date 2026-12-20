import { browserSupportsWebAuthn } from "@simplewebauthn/browser";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { api, errorMessage } from "../lib/api";
import { passkeyError, registerPasskey } from "../lib/passkeys";
import { keys } from "../lib/queries";
import { Icon } from "./icons";
import { useToast } from "./toast";
import { Button, Card, Input, Notice } from "./ui";

/** Guests joined from an invite with only a name. Offer them a way to keep the account. */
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
    <Card tone="sage">
      <div className="flex flex-col gap-3">
        <h2 className="flex items-center gap-2 text-title font-bold"><Icon name="key" size={20} className="text-sage" /> Keep your account</h2>
        <p className="text-body text-muted">
          You joined with just your name. Add an email or a passkey so you can get back in if you switch phones or clear this
          browser.
        </p>
        {sent ? (
          <p className="text-body font-semibold" role="status">Check your inbox to confirm {email}.</p>
        ) : (
          <form onSubmit={submit} className="flex items-center gap-2">
            <Input type="email" required placeholder="you@example.com" value={email} onChange={(e) => setEmail(e.target.value)} aria-label="Email" autoComplete="email" />
            <Button type="submit" busy={addEmail.isPending}>Add</Button>
          </form>
        )}
        {browserSupportsWebAuthn() && (
          <Button variant="text" size="sm" className="-ml-2.5 self-start" onClick={() => passkey.mutate()} busy={passkey.isPending}>
            Create a passkey instead
          </Button>
        )}
        {(addEmail.error || passkey.error) && (
          <Notice tone="amber">{addEmail.error ? errorMessage(addEmail.error) : passkeyError(passkey.error)}</Notice>
        )}
      </div>
    </Card>
  );
}
