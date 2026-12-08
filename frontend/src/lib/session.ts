import { api } from "./api";
import { currentPushSubscription } from "./device";

/**
 * Sign out of this browser. On a shared device the next person must not keep receiving your
 * reminders, so this browser's push subscription is removed from your account and cancelled.
 */
export async function signOut(): Promise<void> {
  const subscription = await currentPushSubscription();
  await api.post("/api/auth/logout", { push_endpoint: subscription?.endpoint ?? null });
  await subscription?.unsubscribe().catch(() => undefined);
}
