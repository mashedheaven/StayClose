/** A small fetch wrapper. Same-origin cookies carry the session; errors arrive as
 * {"error": {"code", "message"}} with a message that is safe to show as-is. */

export class ApiError extends Error {
  status: number;
  code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function request<T>(method: string, path: string, body?: unknown, init: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      method,
      credentials: "same-origin",
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
      ...init,
    });
  } catch {
    throw new ApiError(0, "offline", "You seem to be offline. Try again when you're connected.");
  }
  if (response.status === 204) return undefined as T;
  const data = await response.json().catch(() => null);
  // Every answer is JSON. A page in its place (a Wi-Fi sign-in, a proxy) isn't ours, whatever its status.
  if (!response.ok || data === null) {
    const error = data?.error;
    throw new ApiError(response.status, error?.code ?? "error", error?.message ?? "Something went wrong. Please try again.");
  }
  return data as T;
}

export const api = {
  get: <T>(path: string) => request<T>("GET", path),
  post: <T>(path: string, body: unknown = {}, init?: RequestInit) => request<T>("POST", path, body, init),
  put: <T>(path: string, body: unknown) => request<T>("PUT", path, body),
  patch: <T>(path: string, body: unknown) => request<T>("PATCH", path, body),
  del: <T>(path: string) => request<T>("DELETE", path),
};

export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong. Please try again.";
}
