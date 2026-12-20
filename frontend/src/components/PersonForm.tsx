import { type FormEvent, useState } from "react";
import { firstName, REACH_KINDS, rhythmLabel, rhythmOptions } from "../lib/format";
import type { Layer, LayerInfo, ReachKind } from "../lib/types";
import { Icon } from "./icons";
import { Button, Card, Field, Input, Notice, PillChoice, Select, Textarea, TileOption } from "./ui";

export interface PersonValues {
  display_name: string;
  layer: Layer;
  cadence_days: number;
  reach_kind: ReachKind | "";
  reach_handle: string;
  notes: string;
  last_caught_up?: LastCaughtUp;
}

type LastCaughtUp = "recently" | "this_month" | "few_months" | "long_ago";

const LAST_CAUGHT_UP: { value: LastCaughtUp; label: string }[] = [
  { value: "recently", label: "In the last week" },
  { value: "this_month", label: "This month" },
  { value: "few_months", label: "A few months ago" },
  { value: "long_ago", label: "Longer, or not sure" },
];

export function PersonForm({ layers, initial, mode, submitting, error, onSubmit }: { layers: LayerInfo[]; initial?: Partial<PersonValues>; mode: "create" | "edit"; submitting: boolean; error: string | null; onSubmit: (values: PersonValues) => void }) {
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
  const name = values.display_name.trim() ? firstName(values.display_name) : "";
  const reach = REACH_KINDS.find((k) => k.value === values.reach_kind);

  function submit(event: FormEvent) {
    event.preventDefault();
    onSubmit(values);
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-4">
      <Card>
        <Field label="Name">
          {(id) => <Input id={id} required maxLength={80} autoComplete="off" value={values.display_name} onChange={(e) => set("display_name", e.target.value)} placeholder="Who do you want to stay close to?" />}
        </Field>
      </Card>

      <fieldset className="flex min-w-0 flex-col gap-2">
        <legend className="mb-2 text-note font-semibold">How close are you?</legend>
        <div className="grid grid-cols-2 gap-2.5">
          {layers.map((layer) => (
            <TileOption
              key={layer.size}
              name="layer"
              value={String(layer.size)}
              checked={values.layer === layer.size}
              onChange={() => setValues((v) => ({ ...v, layer: layer.size, cadence_days: layer.default_cadence_days }))}
              title={layer.label}
              detail={layer.description}
              note={rhythmLabel(layer.default_cadence_days)}
            />
          ))}
        </div>
      </fieldset>

      <Card padding="p-5">
        <div className="flex flex-col gap-4.5">
          <Field label="Rhythm" hint="A gentle suggestion, never a deadline. You can change it any time.">
            {(id) => (
              <Select id={id} value={values.cadence_days} onChange={(e) => set("cadence_days", Number(e.target.value))}>
                {rhythmOptions(values.cadence_days).map((r) => <option key={r.days} value={r.days}>{r.label}</option>)}
              </Select>
            )}
          </Field>

          {values.last_caught_up && (
            <PillChoice label="When did you last catch up?" options={LAST_CAUGHT_UP} value={values.last_caught_up} onChange={(value) => set("last_caught_up", value)} />
          )}

          <Field label="How do you usually reach them?" hint="Optional. Used only for one-tap buttons on your own phone.">
            {(id) => (
              <Select id={id} value={values.reach_kind} onChange={(e) => set("reach_kind", e.target.value as ReachKind | "")}>
                <option value="">Skip for now</option>
                {REACH_KINDS.map((k) => <option key={k.value} value={k.value}>{k.label}</option>)}
              </Select>
            )}
          </Field>
          {reach && (
            <Field label={reach.value === "telegram" ? "Telegram username" : reach.value === "email" ? "Email" : "Number"}>
              {(id) => (
                <Input
                  id={id}
                  value={values.reach_handle}
                  onChange={(e) => set("reach_handle", e.target.value)}
                  placeholder={reach.placeholder}
                  inputMode={["whatsapp", "signal", "sms", "phone"].includes(reach.value) ? "tel" : "text"}
                  autoComplete="off"
                />
              )}
            </Field>
          )}

          <Field label="Private notes" hint={`Things to ask ${name || "them"} about next time.`}>
            {(id) => <Textarea id={id} rows={3} maxLength={2000} value={values.notes} onChange={(e) => set("notes", e.target.value)} placeholder="New job, the marathon, her sister's wedding…" />}
          </Field>
        </div>
      </Card>

      {mode === "create" && (
        <p className="flex items-start gap-2 text-small text-muted">
          <Icon name="lock" size={16} className="mt-0.5 text-sage" />
          {name ? `${name} isn't` : "They aren't"} notified, and nothing about them is shared with anyone.
        </p>
      )}
      {error && <Notice tone="amber">{error}</Notice>}
      <Button type="submit" size="lg" className="w-full" busy={submitting}>
        {mode === "edit" ? "Save" : name ? `Add ${name}` : "Add to my circle"}
      </Button>
    </form>
  );
}
