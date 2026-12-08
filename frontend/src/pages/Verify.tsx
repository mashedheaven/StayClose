import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router";
import { PlainLayout } from "../components/Layout";
import { Brand, Button, Notice, Spinner } from "../components/ui";
import { api, errorMessage } from "../lib/api";
import { keys } from "../lib/queries";
import type { Me } from "../lib/types";
import { useGoNext } from "./Login";

/** The emailed link lands here; the token is redeemed with a POST when the person taps the
 * button, so link scanners that pre-fetch URLs can't use it up. */
export default function Verify() {
  const [params] = useSearchParams();
  const token = params.get("token") ?? "";
  const client = useQueryClient();
  const goNext = useGoNext();

  const peek = useQuery({
    queryKey: ["magic-link", token],
    queryFn: () => api.get<{ valid: boolean; email?: string; purpose?: string }>(`/api/auth/magic-link/${token}`),
    enabled: Boolean(token),
    retry: false,
  });
  const verify = useMutation({
    mutationFn: () => api.post<{ user: Me; is_new: boolean; next: string | null }>("/api/auth/magic-link/verify", { token }),
    onSuccess: async ({ user, next }) => {
      client.setQueryData(keys.me, user);
      await client.invalidateQueries();
      goNext(next, user.onboarded ? "/today" : "/welcome");
    },
  });

  return (
    <PlainLayout>
      <Brand />
      <div className="rise mt-12">
        {peek.isPending && token ? (
          <Spinner />
        ) : peek.data?.valid ? (
          <>
            <h1 className="font-serif text-4xl font-semibold tracking-tight">
              {peek.data.purpose === "verify_email" ? "Confirm your email" : "Sign in to StayClose"}
            </h1>
            <p className="mt-2 text-muted">
              Continue as <strong className="text-ink">{peek.data.email}</strong>.
            </p>
            <Button size="lg" className="mt-8" onClick={() => verify.mutate()} busy={verify.isPending}>
              {peek.data.purpose === "verify_email" ? "Confirm email" : "Sign in"}
            </Button>
            {verify.error && <div className="mt-4"><Notice tone="warm">{errorMessage(verify.error)}</Notice></div>}
          </>
        ) : (
          <>
            <h1 className="font-serif text-4xl font-semibold tracking-tight">This link has expired</h1>
            <p className="mt-2 text-muted">Sign-in links work once and last 15 minutes. You can ask for a fresh one.</p>
            <Link to="/login" className="mt-8 inline-block font-semibold text-sage underline">
              Get a new link
            </Link>
          </>
        )}
      </div>
    </PlainLayout>
  );
}
