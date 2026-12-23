import { useMutation, useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { useSearchParams } from "react-router";
import { Icon, type IconName } from "../components/icons";
import { Screen } from "../components/Layout";
import { Brand, Button, ButtonLink, Card, LoadError, Notice, Spinner } from "../components/ui";
import { api, errorMessage } from "../lib/api";
import { startSession } from "../lib/queries";
import type { Me } from "../lib/types";
import { useGoNext } from "./Login";

function Panel({ icon, title, children }: { icon: IconName; title: string; children: ReactNode }) {
  return (
    <Card radius="rounded-[2rem]" padding="p-6.5" className="mt-[12vh]">
      <div className="flex flex-col items-start gap-3.5">
        <span className="flex size-16 items-center justify-center rounded-option bg-sage-soft text-sage">
          <Icon name={icon} size={30} />
        </span>
        <h1 className="headline text-4xl leading-[1.04]">{title}</h1>
        {children}
      </div>
    </Card>
  );
}

/** The emailed link lands here; the token is redeemed with a POST when the person taps the
 * button, so link scanners that pre-fetch URLs can't use it up. */
export default function Verify() {
  const [params] = useSearchParams();
  const token = params.get("token") ?? "";
  const goNext = useGoNext();

  const peek = useQuery({
    queryKey: ["magic-link", token],
    queryFn: () => api.get<{ valid: boolean; email?: string; purpose?: string }>(`/api/auth/magic-link/${token}`),
    enabled: Boolean(token),
    retry: false,
  });
  const verify = useMutation({
    mutationFn: () => api.post<{ user: Me; is_new: boolean; next: string | null }>("/api/auth/magic-link/verify", { token }),
    onSuccess: ({ user, next }) => {
      startSession(user);
      goNext(next, user.onboarded ? "/today" : "/welcome");
    },
  });
  const confirming = peek.data?.purpose === "verify_email";

  return (
    <Screen glow="dusk">
      <Brand />
      {peek.isPending && token ? (
        <Spinner />
      ) : peek.error ? (
        <LoadError error={peek.error} onRetry={() => void peek.refetch()} />
      ) : peek.data?.valid ? (
        <Panel icon="shield" title={confirming ? "Confirm your email" : "Sign in to StayClose"}>
          <p className="text-base leading-normal text-muted">
            Continue as <strong className="break-words text-ink">{peek.data.email}</strong>.
          </p>
          <Button size="lg" className="mt-2 w-full" onClick={() => verify.mutate()} busy={verify.isPending}>
            {confirming ? "Confirm email" : "Sign in"}
          </Button>
          {verify.error && <Notice tone="amber">{errorMessage(verify.error)}</Notice>}
          <p className="text-small text-faint">
            You tap to {confirming ? "confirm" : "sign in"}, so email scanners that open links early can't use it up.
          </p>
        </Panel>
      ) : (
        <Panel icon="clock" title="This link has expired">
          <p className="text-base leading-normal text-muted">Sign-in links work once and last 15 minutes. You can ask for a fresh one.</p>
          <ButtonLink to="/login" size="lg" className="mt-2 w-full">Get a new link</ButtonLink>
        </Panel>
      )}
    </Screen>
  );
}
