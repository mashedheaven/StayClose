import { Loader2 } from "lucide-react";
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

function cx(...parts: (string | false | null | undefined)[]): string {
  return parts.filter(Boolean).join(" ");
}

type Variant = "primary" | "secondary" | "quiet" | "ghost";

const VARIANTS: Record<Variant, string> = {
  primary: "bg-sage text-sage-ink hover:bg-sage-strong shadow-sm",
  secondary: "bg-sage-soft text-ink hover:brightness-95",
  quiet: "bg-surface text-ink border border-line hover:bg-sunken",
  ghost: "text-muted hover:text-ink hover:bg-sunken",
};

export function Button({
  variant = "primary",
  size = "md",
  busy = false,
  className,
  children,
  disabled,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: "sm" | "md" | "lg"; busy?: boolean }) {
  return (
    <button
      type="button"
      {...rest}
      disabled={disabled || busy}
      className={cx(
        "inline-flex items-center justify-center gap-2 rounded-full font-semibold transition select-none",
        "disabled:opacity-55 disabled:cursor-not-allowed cursor-pointer",
        size === "sm" && "min-h-9 px-3.5 text-sm",
        size === "md" && "min-h-11 px-5 text-[0.95rem]",
        size === "lg" && "min-h-13 px-6 text-base w-full",
        VARIANTS[variant],
        className,
      )}
    >
      {busy && <Loader2 className="size-4 animate-spin" aria-hidden />}
      {children}
    </button>
  );
}

export function Card({ className, children, tone = "plain" }: { className?: string; children: ReactNode; tone?: "plain" | "sage" | "warm" | "heart" }) {
  return (
    <div
      className={cx(
        "rounded-3xl p-5 rise",
        tone === "plain" && "bg-surface border border-line",
        tone === "sage" && "bg-sage-soft",
        tone === "warm" && "bg-warm-soft",
        tone === "heart" && "bg-heart-soft",
        className,
      )}
    >
      {children}
    </div>
  );
}

export function SectionTitle({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div className="mt-8 mb-3 flex items-center justify-between gap-3">
      <h2 className="text-sm font-semibold uppercase tracking-wide text-faint">{children}</h2>
      {action}
    </div>
  );
}

export function PageTitle({ children, subtitle, action }: { children: ReactNode; subtitle?: ReactNode; action?: ReactNode }) {
  return (
    <header className="mb-6 flex items-start justify-between gap-4">
      <div>
        <h1 className="font-serif text-[2rem] leading-tight font-semibold tracking-tight">{children}</h1>
        {subtitle && <p className="mt-1 text-muted">{subtitle}</p>}
      </div>
      {action}
    </header>
  );
}

const FIELD = "w-full rounded-2xl border border-line bg-paper px-4 py-3 text-ink placeholder:text-faint min-h-12 focus:border-sage focus:outline-none focus:ring-4 focus:ring-sage-soft";

export function Field({ label, hint, children, error }: { label: string; hint?: ReactNode; children: (id: string) => ReactNode; error?: string | null }) {
  const id = useId();
  return (
    <div className="mt-5">
      <label htmlFor={id} className="mb-1.5 block text-[0.95rem] font-semibold">
        {label}
      </label>
      {children(id)}
      {hint && !error && <p className="mt-1.5 text-sm text-faint">{hint}</p>}
      {error && (
        <p className="mt-1.5 text-sm text-warm" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}

export function Input(props: InputHTMLAttributes<HTMLInputElement>) {
  return <input {...props} className={cx(FIELD, props.className)} />;
}

export function Select(props: SelectHTMLAttributes<HTMLSelectElement>) {
  return <select {...props} className={cx(FIELD, "appearance-none bg-[length:12px] pr-10", props.className)} />;
}

export function Textarea(props: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea {...props} className={cx(FIELD, "min-h-24 resize-y leading-relaxed", props.className)} />;
}

export function Toggle({ checked, onChange, label, description, disabled }: { checked: boolean; onChange: (value: boolean) => void; label: string; description?: ReactNode; disabled?: boolean }) {
  const id = useId();
  return (
    <div className="flex items-start justify-between gap-4 py-3">
      <label htmlFor={id} className="cursor-pointer">
        <span className="block font-medium">{label}</span>
        {description && <span className="mt-0.5 block text-sm text-muted">{description}</span>}
      </label>
      <button
        id={id}
        type="button"
        role="switch"
        aria-checked={checked}
        disabled={disabled}
        onClick={() => onChange(!checked)}
        className={cx(
          "relative mt-0.5 h-7 w-12 shrink-0 rounded-full transition cursor-pointer disabled:opacity-50",
          checked ? "bg-sage" : "bg-line",
        )}
      >
        <span className={cx("absolute top-0.5 left-0.5 size-6 rounded-full bg-surface shadow transition", checked && "translate-x-5")} />
      </button>
    </div>
  );
}

export function Chip({ children, tone = "plain" }: { children: ReactNode; tone?: "plain" | "sage" | "warm" | "heart" }) {
  return (
    <span
      className={cx(
        "inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold whitespace-nowrap",
        tone === "plain" && "bg-sunken text-muted",
        tone === "sage" && "bg-sage-soft text-sage-strong",
        tone === "warm" && "bg-warm-soft text-warm",
        tone === "heart" && "bg-heart-soft text-heart",
      )}
    >
      {children}
    </span>
  );
}

const AVATAR_TONES = [
  "bg-[#e3ece6] text-[#3f6551]",
  "bg-[#f3e6d7] text-[#8a5a24]",
  "bg-[#e6e3f0] text-[#55508a]",
  "bg-[#f2e1e5] text-[#9a4458]",
  "bg-[#dfeaf0] text-[#3d6a80]",
  "bg-[#ece7dc] text-[#6b5d3f]",
];

export function Avatar({ name, size = "md" }: { name: string; size?: "sm" | "md" | "lg" }) {
  const initials = name.trim().split(/\s+/).slice(0, 2).map((w) => w[0]?.toUpperCase() ?? "").join("") || "?";
  let hash = 0;
  for (const ch of name) hash = (hash * 31 + ch.charCodeAt(0)) >>> 0;
  return (
    <span
      aria-hidden
      className={cx(
        "inline-flex shrink-0 items-center justify-center rounded-full font-semibold",
        size === "sm" && "size-9 text-sm",
        size === "md" && "size-11 text-base",
        size === "lg" && "size-16 text-xl",
        AVATAR_TONES[hash % AVATAR_TONES.length],
      )}
    >
      {initials}
    </span>
  );
}

export function Spinner({ label = "Loading" }: { label?: string }) {
  return (
    <div className="flex justify-center py-16 text-faint" role="status">
      <Loader2 className="size-6 animate-spin" aria-hidden />
      <span className="sr-only">{label}</span>
    </div>
  );
}

export function EmptyState({ icon, title, children, action }: { icon: ReactNode; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="rise flex flex-col items-center px-6 py-12 text-center">
      <div className="mb-4 flex size-14 items-center justify-center rounded-full bg-sage-soft text-sage">{icon}</div>
      <h2 className="font-serif text-xl font-semibold">{title}</h2>
      {children && <div className="mt-2 max-w-sm text-muted">{children}</div>}
      {action && <div className="mt-6">{action}</div>}
    </div>
  );
}

/** An accessible modal on top of <dialog>: focus is trapped and Escape closes it. */
export function Modal({ open, onClose, title, children }: { open: boolean; onClose: () => void; title: string; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);
  return (
    <dialog
      ref={ref}
      onClose={onClose}
      onClick={(e) => e.target === ref.current && onClose()}
      className="m-auto w-[min(92vw,28rem)] rounded-3xl bg-surface p-0 text-ink shadow-2xl"
    >
      {open && (
        <div className="p-6">
          <h2 className="font-serif text-2xl font-semibold">{title}</h2>
          <div className="mt-3">{children}</div>
        </div>
      )}
    </dialog>
  );
}

export function Notice({ children, tone = "sage" }: { children: ReactNode; tone?: "sage" | "warm" }) {
  return <p className={cx("rounded-2xl px-4 py-3 text-sm", tone === "sage" ? "bg-sage-soft" : "bg-warm-soft text-warm")} role="status">{children}</p>;
}

export function Brand({ className }: { className?: string }) {
  return (
    <span className={cx("inline-flex items-center gap-2 font-semibold text-sage", className)}>
      <svg viewBox="0 0 32 32" className="size-7" aria-hidden>
        <circle cx="12" cy="16" r="8" fill="none" stroke="currentColor" strokeWidth="2.5" />
        <circle cx="20" cy="16" r="8" fill="none" stroke="currentColor" strokeWidth="2.5" />
      </svg>
      StayClose
    </span>
  );
}
