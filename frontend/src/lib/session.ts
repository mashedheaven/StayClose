import { api } from "./api";
import { currentPushSubscription } from "./device";

/**
 * Where to go after signing in, if it's a page of ours. The address bar is anyone's to write, so
 * `next` can't be trusted to stay on this site. The server applies the same rule (`safe_next_path`).
 */
export function safeNext(next: string | null | undefined): string | null {
  return next && /^\/(?!\/)[^\\\s]*$/.test(next) ? next : null;
}

/**
 * Sign out of this browser. On a shared device the next person must not keep receiving your
 * reminders, so this browser's push subscription is removed from your account and cancelled.
 */
export async function signOut(): Promise<void> {
  const subscription = await currentPushSubscription();
  await api.post("/api/auth/logout", { push_endpoint: subscription?.endpoint ?? null });
  await subscription?.unsubscribe().catch(() => undefined);
}
