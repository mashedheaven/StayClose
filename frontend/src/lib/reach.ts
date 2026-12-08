import { api } from "./api";
import type { InviteCreated, Person, ReachAction } from "./types";

/**
 * Open a conversation on the user's own device and log the tap as a *pending* catch-up.
 * Everything happens synchronously inside the tap, so mobile browsers keep the user gesture
 * and hand off to WhatsApp, the dialer and so on. The log request uses keepalive so it still
 * completes while the page goes to the background.
 */
export function reachOut(person: Person, action: ReachAction): void {
  void api
    .post(`/api/people/${person.id}/reach-out`, { medium: action.medium }, { keepalive: true })
    .catch(() => undefined);
  if (action.url.startsWith("http")) {
    window.open(action.url, "_blank", "noopener,noreferrer");
  } else {
    window.location.href = action.url;
  }
}

export function whatsappShareUrl(text: string, phone?: string | null): string {
  const digits = phone?.replace(/\D/g, "");
  return `https://wa.me/${digits ?? ""}?text=${encodeURIComponent(text)}`;
}

export function telegramShareUrl(url: string, text: string): string {
  const message = text.replace(url, "").trim();
  return `https://t.me/share/url?url=${encodeURIComponent(url)}&text=${encodeURIComponent(message)}`;
}

/** The user sends the invite themselves. StayClose never messages anyone who hasn't signed up. */
export async function shareInvite(invite: InviteCreated): Promise<"shared" | "cancelled" | "unsupported"> {
  if (typeof navigator.share !== "function") return "unsupported";
  try {
    await navigator.share({ text: invite.share_text });
    return "shared";
  } catch (error) {
    return error instanceof DOMException && error.name === "AbortError" ? "cancelled" : "unsupported";
  }
}
