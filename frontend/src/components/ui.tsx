import {
  type ButtonHTMLAttributes,
  type InputHTMLAttributes,
  type ReactNode,
  type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
  useEffect,
  useId,
  useRef,
} from "react";
import { Link, type LinkProps } from "react-router";
import { errorMessage } from "../lib/api";
import { cx } from "../lib/cx";
import { avatarTone, initials } from "../lib/format";
import { Icon, type IconName, Rings } from "./icons";

/* --- Buttons ---------------------------------------------------------------------------- */

type Variant = "primary" | "tonal" | "glass" | "text" | "rose";
type Size = "sm" | "md" | "lg";

const VARIANTS: Record<Variant, string> = {
  primary: "bg-primary text-white shadow-lift hover:bg-primary-hover",
  tonal: "bg-sage-tint text-sage-deep hover:brightness-95",
  glass: "glass text-ink hover:brightness-[0.98]",
  text: "text-muted hover:bg-wash hover:text-ink",
  rose: "bg-rose-tint text-rose hover:brightness-95",
};
const SIZES: Record<Size, string> = {
  sm: "min-h-9.5 text-note",
  md: "min-h-11.5 text-row",
  lg: "min-h-13.5 text-action",
};
const PADDING: Record<Size, string> = { sm: "px-3.5", md: "px-4.5", lg: "px-5.5" };

interface Look {
  variant?: Variant;
  size?: Size;
}

function buttonClass({ variant = "primary", size = "md" }: Look, className?: string): string {
  return cx(
    "inline-flex items-center justify-center gap-2 rounded-full font-semibold tracking-[-0.005em] wrap-anywhere transition select-none",
    "cursor-pointer disabled:cursor-not-allowed disabled:opacity-55",
    SIZES[size],
    variant === "text" ? "px-2.5" : PADDING[size],
    VARIANTS[variant],
    className,
  );
}

function Busy() {
  return <span aria-hidden className="size-4 shrink-0 animate-spin-slow rounded-full border-2 border-current border-r-transparent" />;
}

export function Button({ variant, size, busy = false, className, children, disabled, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & Look & { busy?: boolean }) {
  return (
    <button type="button" {...rest} disabled={disabled || busy} aria-busy={busy || undefined} className={buttonClass({ variant, size }, className)}>
      {busy && <Busy />}
      {children}
    </button>
  );
}

/** A link that looks like a button: for anything that takes you somewhere. */
export function ButtonLink({ variant, size, className, ...rest }: LinkProps & Look & { className?: string }) {
  return <Link {...rest} className={buttonClass({ variant, size }, className)} />;
}

/** A round, icon-only button. The label is its name for screen readers and its tooltip. */
export function IconButton({ icon, label, size = "md", className, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { icon: IconName; label: string; size?: "sm" | "md" }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      {...rest}
      className={cx(
        "glass inline-flex shrink-0 cursor-pointer items-center justify-center rounded-full transition hover:brightness-[0.98] disabled:opacity-55",
        size === "md" ? "size-11.5 text-sage-deep" : "size-9.5 text-ink",
        className,
      )}
    >
      <Icon name={icon} size={size === "md" ? 18 : 16} />
    </button>
  );
}

/** Text that behaves like a link: the quiet action at the end of a card. */
export function TextAction({ className, ...rest }: ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button
      type="button"
      {...rest}
      className={cx("cursor-pointer self-start text-small font-semibold text-muted underline underline-offset-3 hover:text-ink", className)}
    />
  );
}

/* --- Surfaces --------------------------------------------------------------------------- */

export type Tone = "plain" | "sage" | "rose" | "amber";

const TINTS: Record<Tone, string> = { plain: "", sage: "tint-sage", rose: "tint-rose", amber: "tint-amber" };

export function Card({ tone = "plain", radius = "rounded-card", padding = "p-4.5", className, children }: { tone?: Tone; radius?: string; padding?: string; className?: string; children: ReactNode }) {
  return <div className={cx("glass", TINTS[tone], radius, padding, className)}>{children}</div>;
}

/** Rows in one pane, hairlines between them. */
export function ListCard({ children }: { children: ReactNode }) {
  return <ul className="glass divide-y divide-line rounded-list px-4 py-1">{children}</ul>;
}

export function Rule({ className }: { className?: string }) {
  return <hr className={cx("h-px border-0 bg-rule", className)} />;
}

/** A soft amber strip: something is resting, and nothing is wrong. */
export function Banner({ icon, children, action }: { icon: IconName; children: ReactNode; action?: ReactNode }) {
  return (
    <Card tone="amber" padding="px-4 py-3.5">
      <div className="flex items-center gap-2.5">
        <Icon name={icon} size={20} className="text-amber" />
        <p className="min-w-0 flex-1 text-body">{children}</p>
        {action}
      </div>
    </Card>
  );
}

export function IconTile({ icon, className }: { icon: IconName; className?: string }) {
  return (
    <span className={cx("flex size-9.5 shrink-0 items-center justify-center rounded-tile bg-tile text-sage", className)}>
      <Icon name={icon} size={19} />
    </span>
  );
}

/* --- Titles ----------------------------------------------------------------------------- */

export function Brand() {
  return (
    <span className="inline-flex items-center gap-2 text-title font-bold text-ink">
      <Rings className="text-sage" /> StayClose
    </span>
  );
}

export function BackLink({ to, children }: { to: string; children: ReactNode }) {
  return (
    <Link to={to} className="glass inline-flex h-9.5 max-w-full items-center gap-1 self-start rounded-full pr-3.5 pl-2 text-note font-semibold text-ink">
      <Icon name="back" />
      <span className="truncate">{children}</span>
    </Link>
  );
}

export function SectionTitle({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div className="mt-2.5 flex min-h-7 items-center justify-between gap-3">
      <h2 className="text-over text-muted uppercase">{children}</h2>
      {action}
    </div>
  );
}

/* --- Forms ------------------------------------------------------------------------------ */

const FIELD =
  "w-full min-h-12.5 rounded-field border border-field-line bg-field px-4 text-base text-ink shadow-well " +
  "focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-sage/45 disabled:opacity-55";

export function Field({ label, hint, children, className }: { label: string; hint?: ReactNode; children: (id: string) => ReactNode; className?: string }) {
  const id = useId();
  return (
    <div className={cx("flex min-w-0 flex-col gap-[0.4375rem]", className)}>
      <label htmlFor={id} className="text-note font-semibold">{label}</label>
      {children(id)}
      {hint && <p className="text-fine leading-[1.45] text-faint">{hint}</p>}
    </div>
  );
}

export function Input({ className, ...rest }: InputHTMLAttributes<HTMLInputElement>) {
  return <input {...rest} className={cx(FIELD, className)} />;
}

export function Select({ className, ...rest }: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <span className={cx("relative block", className)}>
      <select {...rest} className={cx(FIELD, "cursor-pointer appearance-none truncate pr-11")} />
      <Icon name="down" className="pointer-events-none absolute top-1/2 right-3.5 -translate-y-1/2 text-muted" />
    </span>
  );
}

export function Textarea({ className, ...rest }: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea {...rest} className={cx(FIELD, "block resize-none py-3.5 leading-normal", className)} />;
}

/** A labelled on/off switch. */
export function Toggle({ checked, onChange, label, description, disabled }: { checked: boolean; onChange: (value: boolean) => void; label: string; description?: ReactNode; disabled?: boolean }) {
  const id = useId();
  return (
    <div className="flex items-start gap-3.5 py-3">
      <label htmlFor={id} className="flex min-w-0 flex-1 cursor-pointer flex-col gap-[3px]">
        <span className="text-lead font-semibold">{label}</span>
        {description && <span className="text-small leading-[1.45] text-faint">{description}</span>}
      </label>
      <button
        id={id}
        type="button"
        role="switch"
        aria-checked={checked}
        disabled={disabled}
        onClick={() => onChange(!checked)}
        className={cx("relative h-7.5 w-12.5 shrink-0 cursor-pointer rounded-full transition disabled:opacity-50", checked ? "bg-sage" : "bg-ink/20")}
      >
        <span className={cx("absolute top-0.5 left-0.5 size-6.5 rounded-full bg-white shadow-[0_2px_6px_rgb(0_0_0/0.18)] transition", checked && "translate-x-5")} />
      </button>
    </div>
  );
}

// A 1.5px outline whose extra half-pixel is drawn inside, so picking something never moves its text.
const PICKED = "bg-sage-pick border border-sage inset-ring-[0.5px] inset-ring-sage";
const KEYBOARD_FOCUS = "has-[:focus-visible]:outline-3 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-sage/45";

/** One choice in a list of radio cards. */
export function OptionCard({ name, value, checked, onChange, icon, title, detail, disabled }: { name: string; value: string; checked: boolean; onChange: () => void; icon?: IconName; title: string; detail: string; disabled?: boolean }) {
  return (
    <label className={cx("flex cursor-pointer items-start gap-3 rounded-option p-3.5 transition", checked ? cx(PICKED, "shadow-picked") : "glass", KEYBOARD_FOCUS)}>
      <input type="radio" name={name} value={value} checked={checked} onChange={onChange} disabled={disabled} className="sr-only" />
      {icon && (
        <span className={cx("flex size-9 shrink-0 items-center justify-center rounded-xl bg-tile", checked ? "text-sage" : "text-faint")}>
          <Icon name={icon} size={19} />
        </span>
      )}
      <span className="flex min-w-0 flex-1 flex-col gap-0.5">
        <span className="text-lead leading-[1.3] font-semibold">{title}</span>
        <span className="text-small leading-[1.45] text-muted">{detail}</span>
      </span>
      <span aria-hidden className={cx("mt-px flex size-5.75 shrink-0 items-center justify-center rounded-full border-[1.5px]", checked ? "border-sage" : "border-ink/25")}>
        {checked && <span className="size-2.5 rounded-full bg-sage" />}
      </span>
    </label>
  );
}

/** A tile in a small grid of choices. */
export function TileOption({ name, value, checked, onChange, title, detail, note }: { name: string; value: string; checked: boolean; onChange: () => void; title: string; detail: string; note: string }) {
  return (
    <label className={cx("flex cursor-pointer flex-col gap-1 rounded-[1.25rem] p-3.5 transition", checked ? PICKED : "glass", KEYBOARD_FOCUS)}>
      <input type="radio" name={name} value={value} checked={checked} onChange={onChange} className="sr-only" />
      <span className="text-row leading-[1.3] font-bold">{title}</span>
      <span className="text-chip leading-[1.4] text-muted">{detail}</span>
      <span className={cx("mt-1 text-xs font-bold", checked ? "text-sage-deep" : "text-faint")}>{note}</span>
    </label>
  );
}

/** Pick one of a few short answers. */
export function PillChoice<T extends string>({ label, options, value, onChange }: { label: string; options: { value: T; label: string }[]; value: T; onChange: (value: T) => void }) {
  const id = useId();
  return (
    <div role="group" aria-labelledby={id} className="flex flex-col gap-2">
      <p id={id} className="text-note font-semibold">{label}</p>
      <div className="flex flex-wrap gap-2">
        {options.map((option) => (
          <button
            key={option.value}
            type="button"
            aria-pressed={value === option.value}
            onClick={() => onChange(option.value)}
            className={cx(
              "min-h-10 cursor-pointer rounded-full px-[0.9375rem] text-note font-semibold transition",
              value === option.value ? "border border-sage bg-sage-soft text-sage-deep inset-ring-[0.5px] inset-ring-sage" : "glass text-ink",
            )}
          >
            {option.label}
          </button>
        ))}
      </div>
    </div>
  );
}

/* --- Small pieces ----------------------------------------------------------------------- */

const CHIPS = {
  plain: "bg-wash text-muted",
  sage: "bg-sage-soft text-sage-deep",
  amber: "bg-amber-soft text-amber",
} as const;

export type ChipTone = keyof typeof CHIPS;
export const chipClass = (tone: ChipTone = "plain") =>
  cx("inline-flex h-6.5 shrink-0 items-center gap-[5px] rounded-full px-2.5 text-chip font-semibold whitespace-nowrap", CHIPS[tone]);

export function Chip({ tone, icon, children }: { tone?: ChipTone; icon?: IconName; children: ReactNode }) {
  return (
    <span className={chipClass(tone)}>
      {icon && <Icon name={icon} size={13} stroke={2} />}
      {children}
    </span>
  );
}

const AVATARS = {
  xs: "size-8.5 text-xs",
  sm: "size-9.5 text-fine",
  md: "size-12 text-title tracking-normal",
  lg: "size-13 text-lg",
  xl: "size-18 text-[1.5625rem]",
} as const;

export function Avatar({ name, size = "sm" }: { name: string; size?: keyof typeof AVATARS }) {
  const tone = avatarTone(name);
  return (
    <span
      aria-hidden
      style={{ backgroundColor: `var(--av-${tone})`, color: `var(--av-${tone}-ink)` }}
      className={cx("flex shrink-0 items-center justify-center rounded-full font-bold shadow-[inset_0_0_0_1px_var(--avatar-inset)]", AVATARS[size])}
    >
      {initials(name)}
    </span>
  );
}

export function Spinner({ label = "Loading" }: { label?: string }) {
  return (
    <div className="flex justify-center py-20 text-faint" role="status">
      <span aria-hidden className="size-6 animate-spin-slow rounded-full border-2 border-current border-r-transparent" />
      <span className="sr-only">{label}</span>
    </div>
  );
}

/** Something that couldn't be loaded: why, and another go. */
export function LoadError({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  return (
    <div role="alert" className="flex flex-col items-center gap-3.5 py-16 text-center">
      <p className="text-muted">{errorMessage(error)}</p>
      <Button variant="tonal" size="sm" onClick={onRetry}>Try again</Button>
    </div>
  );
}

export function EmptyState({ icon, title, children, action }: { icon: IconName; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <Card radius="rounded-hero" padding="px-6 py-7.5">
      <div className="flex flex-col items-center gap-2.5 text-center">
        <span className="flex size-15 items-center justify-center rounded-full bg-sage-soft text-sage">
          <Icon name={icon} size={28} />
        </span>
        <h2 className="text-[1.1875rem] leading-[1.3] font-bold tracking-[-0.01em]">{title}</h2>
        {children && <div className="text-body text-muted">{children}</div>}
        {action && <div className="mt-2">{action}</div>}
      </div>
    </Card>
  );
}

/** A one-line message inside a card. Amber means "have another look", never "you failed". */
export function Notice({ children, tone = "sage" }: { children: ReactNode; tone?: "sage" | "amber" }) {
  return (
    <p role={tone === "amber" ? "alert" : "status"} className={cx("rounded-2xl px-4 py-3 text-small", tone === "sage" ? "bg-sage-soft text-ink" : "bg-amber-soft text-amber")}>
      {children}
    </p>
  );
}

/** A bottom sheet on top of <dialog>: focus stays inside and Escape closes it. */
export function Sheet({ open, onClose, title, closable = false, children }: { open: boolean; onClose: () => void; title: string; closable?: boolean; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);
  return (
    <dialog ref={ref} aria-labelledby={id} onClose={onClose} onClick={(e) => e.target === ref.current && onClose()} className="sheet">
      {open && (
        <div className="flex flex-col gap-4 px-5.5 pt-3 pb-7">
          <span aria-hidden className="h-[5px] w-10 self-center rounded-full bg-ink/20" />
          <div className="flex items-center gap-2">
            <h2 id={id} className="flex-1 text-sheet font-bold">{title}</h2>
            {closable && <IconButton icon="close" label="Close" size="sm" onClick={onClose} />}
          </div>
          {children}
        </div>
      )}
    </dialog>
  );
}

/** The pair of buttons that ends every sheet. */
export function SheetActions({ confirm, icon, onConfirm, onCancel, busy, cancel = "Cancel" }: { confirm: string; icon?: IconName; onConfirm: () => void; onCancel: () => void; busy?: boolean; cancel?: string }) {
  return (
    <div className="mt-1 flex gap-2">
      <Button size="lg" className="flex-1" onClick={onConfirm} busy={busy}>
        {icon && !busy && <Icon name={icon} />} {confirm}
      </Button>
      <Button size="lg" variant="text" onClick={onCancel}>{cancel}</Button>
    </div>
  );
}
