import { browserSupportsWebAuthn } from "@simplewebauthn/browser";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Fingerprint, MailCheck } from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { PlainLayout } from "../components/Layout";
import { Brand, Button, Field, Input, Notice } from "../components/ui";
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

export default function Login() {
  const [params] = useSearchParams();
  const next = params.get("next");
  const config = useConfig();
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
    <PlainLayout>
      <Link to="/">
        <Brand />
      </Link>
      <div className="rise mt-12">
        <h1 className="font-serif text-4xl font-semibold tracking-tight">Welcome</h1>
        <p className="mt-2 text-muted">Sign in or create an account. No password needed.</p>

        {sentTo ? (
          <div className="mt-8 rounded-3xl bg-sage-soft p-6">
            <MailCheck className="size-7 text-sage" aria-hidden />
            <h2 className="mt-3 text-xl font-semibold">Check your inbox</h2>
            <p className="mt-1 text-muted">
              We've sent a sign-in link to <strong className="text-ink">{sentTo}</strong>. It works once and expires in 15
              minutes.
            </p>
            {config.data?.env === "development" && (
              <Link to="/dev/inbox" className="mt-4 inline-block font-semibold text-sage underline">
                Open the development inbox
              </Link>
            )}
            <button type="button" onClick={() => setSentTo(null)} className="mt-4 block text-sm text-muted underline">
              Use a different email
            </button>
          </div>
        ) : (
          <form onSubmit={submit} className="mt-6">
            <Field label="Email">
              {(id) => (
                <Input
                  id={id}
                  type="email"
                  autoComplete="email webauthn"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="you@example.com"
                />
              )}
            </Field>
            {magicLink.error && <div className="mt-3"><Notice tone="warm">{errorMessage(magicLink.error)}</Notice></div>}
            <Button type="submit" size="lg" className="mt-5" busy={magicLink.isPending}>
              Email me a sign-in link
            </Button>
          </form>
        )}

        {browserSupportsWebAuthn() && (
          <div className="mt-8 border-t border-line pt-6">
            <Button variant="quiet" size="lg" onClick={() => passkey.mutate()} busy={passkey.isPending}>
              <Fingerprint className="size-5" aria-hidden /> Sign in with a passkey
            </Button>
            {passkey.error && <div className="mt-3"><Notice tone="warm">{passkeyError(passkey.error)}</Notice></div>}
          </div>
        )}
        <p className="mt-8 text-sm text-faint">
          By continuing you agree to our <Link to="/privacy" className="underline">privacy policy</Link>. We only use your
          email to sign you in and, if you choose, to send your reminders.
        </p>
      </div>
    </PlainLayout>
  );
}
