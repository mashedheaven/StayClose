import { startAuthentication, startRegistration, WebAuthnError } from "@simplewebauthn/browser";
import { api } from "./api";
import type { Me } from "./types";

type Options = { challenge_id: string; options: never };

export async function registerPasskey(name?: string): Promise<void> {
  const { challenge_id, options } = await api.post<Options>("/api/auth/passkeys/register/options");
  const credential = await startRegistration({ optionsJSON: options });
  await api.post("/api/auth/passkeys/register", { challenge_id, credential, name });
}

export async function signInWithPasskey(): Promise<Me> {
  const { challenge_id, options } = await api.post<Options>("/api/auth/passkeys/login/options");
  const credential = await startAuthentication({ optionsJSON: options });
  const { user } = await api.post<{ user: Me }>("/api/auth/passkeys/login", { challenge_id, credential });
  return user;
}

export function passkeyError(error: unknown): string {
  if (error instanceof WebAuthnError) {
    if (error.code === "ERROR_CEREMONY_ABORTED" || error.name === "NotAllowedError") {
      return "The passkey request was cancelled.";
    }
    if (error.code === "ERROR_AUTHENTICATOR_PREVIOUSLY_REGISTERED") return "This device already has a passkey for StayClose.";
  }
  if (error instanceof DOMException && error.name === "NotAllowedError") return "The passkey request was cancelled.";
  return error instanceof Error ? error.message : "That passkey didn't work. Please try again.";
}
