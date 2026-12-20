import { browserSupportsWebAuthn } from "@simplewebauthn/browser";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { Icon } from "../components/icons";
import { Screen } from "../components/Layout";
import { Brand, Button, Card, Chip, Field, Input, Notice, Rule } from "../components/ui";
import { api, errorMessage } from "../lib/api";
import { passkeyError, signInWithPasskey } from "../lib/passkeys";
import { keys, useConfig, useMe } from "../lib/queries";

/** Server-rendered invite pages need a full page load; app routes use the router. */
export function useGoNext() {
  const navigate = useNavigate();
  return (next: string | null | undefined, fallback = "/today") => {
    if (next?.startsWith("/i/")) window.location.assign(next);
    else navigate(next || fallback, { replace: true });
  };
}

function LinkSent({ email, onReset }: { email: string; onReset: () => void }) {
  const config = useConfig();
  return (
    <>
      <Card tone="sage" padding="p-5.5" className="mt-2.5">
        <div className="flex flex-col items-start gap-3" role="status">
          <span className="flex size-13 items-center justify-center rounded-[1.125rem] bg-tile text-sage">
            <Icon name="mail" size={26} />
          </span>
          <h2 className="text-sheet font-bold">Check your inbox</h2>
          <p className="text-lead text-muted">
            We sent a sign-in link to <strong className="break-words text-ink">{email}</strong>. It works once and expires in
            15 minutes.
          </p>
          <div className="flex flex-wrap gap-2">
            <Chip tone="sage" icon="clock">Expires in 15 min</Chip>
            <Chip tone="sage" icon="lock">Single use</Chip>
          </div>
          <Button variant="text" className="-ml-2.5" onClick={onReset}>Use a different email</Button>
        </div>
      </Card>
      <p className="mt-1.5 text-note text-muted">
        {config.data?.env === "development" ? (
          <>
            This server doesn't send real email.{" "}
            <Link to="/dev/inbox" className="font-semibold text-sage-deep underline">Open the development inbox</Link>.
          </>
        ) : (
          "Opened it on another device? You'll be signed in there instead of here."
        )}
      </p>
    </>
  );
}

export default function Login() {
  const [params] = useSearchParams();
  const next = params.get("next");
  const client = useQueryClient();
  const goNext = useGoNext();
  const me = useMe();
  const [email, setEmail] = useState("");
  const [sentTo, setSentTo] = useState<string | null>(null);
  const signedIn = Boolean(me.data);
  useEffect(() => {
    if (signedIn) goNext(next);
    // Only when sign-in state changes: goNext is a new function on every render.
  }, [signedIn]);

  const magicLink = useMutation({
    mutationFn: () => api.post("/api/auth/magic-link", { email: email.trim(), next }),
    onSuccess: () => setSentTo(email.trim()),
  });
  const passkey = useMutation({
    mutationFn: signInWithPasskey,
    onSuccess: async (user) => {
      client.setQueryData(keys.me, user);
      await client.invalidateQueries();
      goNext(next);
    },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    if (email.trim()) magicLink.mutate();
  }

  return (
    <Screen glow="hearth">
      <Link to="/" className="self-start"><Brand /></Link>
      <header className="mt-10 flex flex-col gap-2">
        <h1 className="headline text-[2.75rem]">Welcome</h1>
        <p className="text-lead text-muted">Sign in or create an account. No password needed.</p>
      </header>

      {sentTo ? (
        <LinkSent email={sentTo} onReset={() => setSentTo(null)} />
      ) : (
        <>
          <Card padding="p-5" className="mt-2.5">
            <form onSubmit={submit} className="flex flex-col gap-3.5">
              <Field label="Email">
                {(id) => (
                  <Input id={id} type="email" autoComplete="email webauthn" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" />
                )}
              </Field>
              {magicLink.error && <Notice tone="amber">{errorMessage(magicLink.error)}</Notice>}
              <Button type="submit" size="lg" className="w-full" busy={magicLink.isPending}>
                {!magicLink.isPending && <Icon name="mail" />} Email me a sign-in link
              </Button>
            </form>
          </Card>

          {browserSupportsWebAuthn() && (
            <>
              <div className="my-1 flex items-center gap-3 text-fine text-muted">
                <Rule className="flex-1" /> or <Rule className="flex-1" />
              </div>
              <Button variant="glass" size="lg" className="w-full" onClick={() => passkey.mutate()} busy={passkey.isPending}>
                {!passkey.isPending && <Icon name="key" />} Sign in with a passkey
              </Button>
              {passkey.error && <Notice tone="amber">{passkeyError(passkey.error)}</Notice>}
            </>
          )}

          <p className="mt-3 text-small text-muted">
            By continuing you agree to our <Link to="/privacy" className="font-semibold text-sage-deep underline">privacy policy</Link>. We
            only use your email to sign you in and, if you choose, to send your reminders.
          </p>
        </>
      )}
    </Screen>
  );
}
