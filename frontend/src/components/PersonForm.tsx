import { Lock } from "lucide-react";
import { type FormEvent, useState } from "react";
import { REACH_KINDS, rhythmOptions } from "../lib/format";
import type { Layer, LayerInfo, ReachKind } from "../lib/types";
import { Button, Field, Input, Notice, Select, Textarea } from "./ui";

export interface PersonValues {
  display_name: string;
  layer: Layer;
  cadence_days: number;
  reach_kind: ReachKind | "";
  reach_handle: string;
  notes: string;
  last_caught_up?: string;
}

const LAST_CAUGHT_UP = [
  { value: "recently", label: "In the last week" },
  { value: "this_month", label: "This month" },
  { value: "few_months", label: "A few months ago" },
  { value: "long_ago", label: "Longer, or not sure" },
];

export function PersonForm({
  layers,
  initial,
  mode,
  submitting,
  error,
  onSubmit,
  onCancel,
}: {
  layers: LayerInfo[];
  initial?: Partial<PersonValues>;
  mode: "create" | "edit";
  submitting: boolean;
  error: string | null;
  onSubmit: (values: PersonValues) => void;
  onCancel?: () => void;
}) {
  const defaultFor = (layer: Layer) => layers.find((l) => l.size === layer)?.default_cadence_days ?? 30;
  const [values, setValues] = useState<PersonValues>({
    display_name: initial?.display_name ?? "",
    layer: initial?.layer ?? 15,
    cadence_days: initial?.cadence_days ?? defaultFor(initial?.layer ?? 15),
    reach_kind: initial?.reach_kind ?? "",
    reach_handle: initial?.reach_handle ?? "",
    notes: initial?.notes ?? "",
    last_caught_up: mode === "create" ? "long_ago" : undefined,
  });
  const set = <K extends keyof PersonValues>(key: K, value: PersonValues[K]) => setValues((v) => ({ ...v, [key]: value }));
  const name = values.display_name.trim().split(/\s+/)[0] || "them";
  const rhythms = rhythmOptions(values.cadence_days);

  function submit(event: FormEvent) {
    event.preventDefault();
    onSubmit(values);
  }

  return (
    <form onSubmit={submit}>
      <Field label="Name">
        {(id) => (
          <Input id={id} required maxLength={80} autoComplete="off" value={values.display_name} onChange={(e) => set("display_name", e.target.value)} placeholder="Who do you want to stay close to?" />
        )}
      </Field>

      <fieldset className="mt-6">
        <legend className="mb-2 text-[0.95rem] font-semibold">How close are you?</legend>
        <div className="grid gap-2">
          {layers.map((layer) => {
            const selected = values.layer === layer.size;
            return (
              <label
                key={layer.size}
                className={`flex cursor-pointer items-start gap-3 rounded-2xl border p-4 transition ${selected ? "border-sage bg-sage-soft" : "border-line bg-surface hover:bg-sunken"}`}
              >
                <input
                  type="radio"
                  name="layer"
                  value={layer.size}
                  aria-label={`${layer.label}: ${layer.description}`}
                  className="mt-1 accent-[var(--color-sage)]"
                  checked={selected}
                  onChange={() => setValues((v) => ({ ...v, layer: layer.size, cadence_days: layer.default_cadence_days }))}
                />
                <span>
                  <span className="block font-semibold">{layer.label}</span>
                  <span className="block text-sm text-muted">{layer.description}</span>
                </span>
              </label>
            );
          })}
        </div>
      </fieldset>

      <Field label="Rhythm" hint="A gentle suggestion, never a deadline. You can change it any time.">
        {(id) => (
          <Select id={id} value={values.cadence_days} onChange={(e) => set("cadence_days", Number(e.target.value))}>
            {rhythms.map((r) => <option key={r.days} value={r.days}>{r.label}</option>)}
          </Select>
        )}
      </Field>

      {mode === "create" && (
        <fieldset className="mt-6">
          <legend className="mb-2 text-[0.95rem] font-semibold">When did you last catch up?</legend>
          <div className="flex flex-wrap gap-2">
            {LAST_CAUGHT_UP.map((option) => (
              <button
                key={option.value}
                type="button"
                aria-pressed={values.last_caught_up === option.value}
                onClick={() => set("last_caught_up", option.value)}
                className={`min-h-10 rounded-full border px-4 text-sm font-medium transition cursor-pointer ${values.last_caught_up === option.value ? "border-sage bg-sage-soft text-ink" : "border-line bg-surface text-muted hover:bg-sunken"}`}
              >
                {option.label}
              </button>
            ))}
          </div>
        </fieldset>
      )}

      <Field label="How do you usually reach them?" hint="Optional. Used only for one-tap buttons on your own phone.">
        {(id) => (
          <Select id={id} value={values.reach_kind} onChange={(e) => set("reach_kind", e.target.value as ReachKind | "")}>
            <option value="">Skip for now</option>
            {REACH_KINDS.map((k) => <option key={k.value} value={k.value}>{k.label}</option>)}
          </Select>
        )}
      </Field>
      {values.reach_kind && (
        <Field label={values.reach_kind === "telegram" ? "Telegram username" : values.reach_kind === "email" ? "Email" : "Number"}>
          {(id) => (
            <Input
              id={id}
              value={values.reach_handle}
              onChange={(e) => set("reach_handle", e.target.value)}
              placeholder={REACH_KINDS.find((k) => k.value === values.reach_kind)?.placeholder}
              inputMode={["whatsapp", "signal", "sms", "phone"].includes(values.reach_kind) ? "tel" : "text"}
              autoComplete="off"
            />
          )}
        </Field>
      )}

      <Field label="Private notes" hint={`Things to ask ${name} about next time.`}>
        {(id) => (
          <Textarea id={id} maxLength={2000} value={values.notes} onChange={(e) => set("notes", e.target.value)} placeholder="New job, the marathon, her sister's wedding…" />
        )}
      </Field>

      <p className="mt-6 flex items-start gap-2 text-sm text-muted">
        <Lock className="mt-0.5 size-4 shrink-0 text-sage" aria-hidden />
        Only you can see this. {name === "them" ? "They aren't" : `${name} isn't`} notified, and nothing is shared unless you
        both choose to stay close together.
      </p>
      {error && <div className="mt-4"><Notice tone="warm">{error}</Notice></div>}
      <div className="mt-6 flex gap-2">
        <Button type="submit" size="lg" busy={submitting}>{mode === "create" ? "Add to my circle" : "Save"}</Button>
        {onCancel && <Button variant="ghost" onClick={onCancel}>Cancel</Button>}
      </div>
    </form>
  );
}
