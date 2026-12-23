import type { Me } from "./types";

/* When reminders really arrive. The rules are the server's (backend/stayclose/scheduling.py), kept
 * here so the settings can tell the truth about them. Times are "HH:MM", so they compare as text. */

const WEEKDAYS = ["Mondays", "Tuesdays", "Wednesdays", "Thursdays", "Fridays", "Saturdays", "Sundays"];

/** Quiet hours need two different ends: with one missing, or both the same, there are none. */
export function inQuietHours(time: string, start: string | null, end: string | null): boolean {
  if (!start || !end || start === end) return false;
  return start < end ? time >= start && time < end : time >= start || time < end;
}

/** "at 09:00", or "Fridays at 09:00". A time inside quiet hours waits until they end. */
export function arrival({ digest, quiet_hours: quiet }: Pick<Me, "digest" | "quiet_hours">): string {
  const waits = inQuietHours(digest.time, quiet.start, quiet.end);
  const time = waits ? quiet.end! : digest.time;
  if (digest.frequency === "daily") return `at ${time}`;
  const nextDay = waits && time <= digest.time;
  return `${WEEKDAYS[(digest.weekday + (nextDay ? 1 : 0)) % 7]} at ${time}`;
}

/** The end that goes with a newly chosen start: the current one, unless that would leave no
 * quiet hours at all. Then it's eight hours later. */
export function quietEnd(start: string, end: string): string {
  if (!start) return "";
  const wanted = end || "08:00";
  return wanted === start ? `${String((Number(start.slice(0, 2)) + 8) % 24).padStart(2, "0")}:00` : wanted;
}
