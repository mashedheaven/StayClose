import type { Medium, Person, ReachKind } from "./types";

export function formatDay(iso: string | null | undefined): string {
  if (!iso) return "";
  const date = iso.length === 10 ? new Date(`${iso}T12:00:00`) : new Date(iso);
  return date.toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "";
  const date = iso.length === 10 ? new Date(`${iso}T12:00:00`) : new Date(iso);
  return date.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

/** Warm, guilt-free timing words. Never a day count, never "overdue". */
export function timingLabel(person: Person): string {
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
  { value: "phone", label: "Phone call", placeholder: "+65 9123 4567" },
  { value: "facetime", label: "FaceTime", placeholder: "Phone number or Apple ID email" },
  { value: "email", label: "Email", placeholder: "name@example.com" },
];

export const RHYTHMS: { days: number; label: string }[] = [
  { days: 7, label: "About once a week" },
  { days: 14, label: "Every couple of weeks" },
  { days: 30, label: "About once a month" },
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

export function plural(count: number, one: string, many = `${one}s`): string {
  return `${count} ${count === 1 ? one : many}`;
}
