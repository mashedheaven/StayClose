import type { Medium, Person, ReachKind } from "./types";

/* Dates read day first, like every label the server writes ("until 2 Jan"), so the two never
 * disagree on one screen. */
const LOCALE = "en-SG";

function toDate(iso: string): Date {
  // A bare date means that calendar day wherever the reader is, not midnight UTC.
  return iso.length === 10 ? new Date(`${iso}T12:00:00`) : new Date(iso);
}

/** "2 Jan" */
export function formatDay(iso: string | null | undefined): string {
  return iso ? toDate(iso).toLocaleDateString(LOCALE, { day: "numeric", month: "short" }) : "";
}

const ELEVEN_MONTHS = 335 * 86_400_000;

/** "12 December", with the year only when the date is far enough away to need one. */
export function formatLongDay(iso: string | null | undefined, now = new Date()): string {
  if (!iso) return "";
  const date = toDate(iso);
  const year = Math.abs(date.getTime() - now.getTime()) < ELEVEN_MONTHS ? undefined : "numeric";
  return date.toLocaleDateString(LOCALE, { day: "numeric", month: "long", year });
}

/** "18 January 2027" */
export function formatDate(iso: string | null | undefined): string {
  return iso ? toDate(iso).toLocaleDateString(LOCALE, { day: "numeric", month: "long", year: "numeric" }) : "";
}

/** "Friday 2 January" */
export function formatWeekday(iso: string | null | undefined): string {
  if (!iso) return "";
  const date = toDate(iso);
  return `${date.toLocaleDateString(LOCALE, { weekday: "long" })} ${date.toLocaleDateString(LOCALE, { day: "numeric", month: "long" })}`;
}

/** "Saturday, 19 December" */
export function formatToday(now = new Date()): string {
  return now.toLocaleDateString(LOCALE, { weekday: "long", day: "numeric", month: "long" });
}

/** A local calendar date as the API takes it. */
export function isoDate(date: Date): string {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}

/** Today's date where the user lives, which is the calendar the server goes by. Their phone may
 * be travelling, and already a day ahead. */
export function todayIn(timeZone: string | undefined, now = new Date()): string {
  try {
    const parts = new Intl.DateTimeFormat("en", { timeZone, year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(now);
    const part = (type: string) => parts.find((p) => p.type === type)!.value;
    return `${part("year")}-${part("month")}-${part("day")}`;
  } catch {
    return isoDate(now); // a zone this browser doesn't know
  }
}

export function inDays(days: number, from = new Date()): Date {
  return new Date(from.getFullYear(), from.getMonth(), from.getDate() + days);
}

/** Warm, guilt-free timing words. Never a day count, never "overdue". */
export function timingLabel(person: Pick<Person, "state" | "next_around">): string {
  switch (person.state) {
    case "due":
      return "This week";
    case "soon":
      return "In a few days";
    case "resting":
      return "Resting";
    default:
      return `Around ${formatDay(person.next_around)}`;
  }
}

export const MEDIUM_LABELS: Record<Medium, string> = {
  voice_note: "Voice note",
  call: "Call",
  video: "Video call",
  text: "Messages",
  in_person: "In person",
  other: "Other",
};

export const REACH_KINDS: { value: ReachKind; label: string; placeholder: string }[] = [
  { value: "whatsapp", label: "WhatsApp", placeholder: "+65 9123 4567" },
  { value: "telegram", label: "Telegram", placeholder: "@username" },
  { value: "signal", label: "Signal", placeholder: "+65 9123 4567" },
  { value: "sms", label: "Text message", placeholder: "+65 9123 4567" },
  { value: "phone", label: "Phone", placeholder: "+65 9123 4567" },
  { value: "facetime", label: "FaceTime", placeholder: "Phone number or Apple ID email" },
  { value: "email", label: "Email", placeholder: "name@example.com" },
];

export const RHYTHMS: { days: number; label: string }[] = [
  { days: 7, label: "About every week" },
  { days: 14, label: "Every two weeks" },
  { days: 30, label: "About every month" },
  { days: 60, label: "Every two months" },
  { days: 90, label: "Every few months" },
  { days: 180, label: "A couple of times a year" },
  { days: 365, label: "About once a year" },
  { days: 730, label: "Every couple of years" },
];

/** The offered rhythms, plus the current one if it isn't among them (so a select never lies). */
export function rhythmOptions(current: number): { days: number; label: string }[] {
  if (RHYTHMS.some((r) => r.days === current)) return RHYTHMS;
  return [...RHYTHMS, { days: current, label: `Every ${current} days` }].sort((a, b) => a.days - b.days);
}

export function rhythmLabel(days: number): string {
  return RHYTHMS.find((r) => r.days === days)?.label ?? `Every ${days} days`;
}

export function firstName(name: string): string {
  return name.trim().split(/\s+/)[0] || name;
}

export function initials(name: string): string {
  const letters = name.trim().split(/\s+/).slice(0, 2).map((word) => [...word][0]?.toUpperCase() ?? "");
  return letters.join("") || "?";
}

export const AVATAR_TONES = 6;

/** The same person keeps the same colour everywhere. */
export function avatarTone(name: string): number {
  let hash = 0;
  for (const ch of name) hash = (hash * 31 + (ch.codePointAt(0) ?? 0)) >>> 0;
  return hash % AVATAR_TONES;
}

export function sentence(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export function plural(count: number, one: string, many = `${one}s`): string {
  return `${count} ${count === 1 ? one : many}`;
}
