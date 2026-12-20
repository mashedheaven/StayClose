import type { CSSProperties, ReactNode } from "react";
import { NavLink, Outlet } from "react-router";
import { cx } from "../lib/cx";
import { Icon, type IconName } from "./icons";

const TABS: { to: string; label: string; icon: IconName }[] = [
  { to: "/today", label: "Today", icon: "sun" },
  { to: "/people", label: "People", icon: "people" },
  { to: "/status", label: "You", icon: "heart" },
  { to: "/settings", label: "Settings", icon: "settings" },
];

interface Blob {
  hue: "sage" | "peach" | "rose";
  strength: number;
  size: number;
  at: CSSProperties;
}

/** The four light arrangements in the design. Glass only looks like glass with colour behind it. */
const GLOWS = {
  meadow: [
    { hue: "sage", strength: 0.55, size: 360, at: { top: -90, left: -70 } },
    { hue: "peach", strength: 0.5, size: 380, at: { bottom: -120, right: 120 } },
  ],
  dawn: [
    { hue: "sage", strength: 0.5, size: 340, at: { top: -80, right: -90 } },
    { hue: "rose", strength: 0.4, size: 320, at: { bottom: 200, left: -120 } },
  ],
  hearth: [
    { hue: "peach", strength: 0.5, size: 340, at: { bottom: -60, left: -110 } },
    { hue: "sage", strength: 0.45, size: 360, at: { top: 380, right: -120 } },
  ],
  dusk: [
    { hue: "peach", strength: 0.5, size: 320, at: { top: -60, left: -100 } },
    { hue: "sage", strength: 0.45, size: 360, at: { bottom: -80, right: -80 } },
  ],
} satisfies Record<string, Blob[]>;

export type GlowName = keyof typeof GLOWS;

function GlowBlob({ hue, strength, size, at, className }: Blob & { className?: string }) {
  return (
    <span
      className={cx("absolute rounded-full", className)}
      style={{
        ...at,
        width: size,
        height: size,
        background: `radial-gradient(circle, rgb(var(--glow-${hue}) / calc(${strength} * var(--glow-strength))), transparent 68%)`,
      }}
    />
  );
}

function Glow({ name }: { name: GlowName }) {
  return (
    <div aria-hidden className="pointer-events-none absolute inset-0 -z-10 overflow-hidden">
      {/* Anchored to the column, not the window, so wide screens keep light behind the cards. */}
      <div className="absolute inset-y-0 left-1/2 w-full max-w-[30rem] -translate-x-1/2 [container-type:size]">
        {GLOWS[name].map((blob, i) => <GlowBlob key={i} {...blob} />)}
        {/* Long pages get a third one half-way down. */}
        <GlowBlob hue="peach" strength={0.42} size={380} at={{ top: "50%", left: -140 }} className="hidden [@container(height>68rem)]:block" />
      </div>
    </div>
  );
}

/** One screen: the light, then a single phone-width column. */
export function Screen({ glow, nav = false, children }: { glow: GlowName; nav?: boolean; children: ReactNode }) {
  return (
    <div className="relative isolate min-h-dvh overflow-x-clip">
      <Glow name={glow} />
      <main
        className={cx(
          "mx-auto flex w-full max-w-[30rem] flex-col gap-4 px-5 pt-[max(2.25rem,calc(env(safe-area-inset-top)+0.75rem))]",
          nav ? "pb-[calc(max(1.375rem,env(safe-area-inset-bottom))+6.25rem)]" : "pb-10",
        )}
      >
        {children}
      </main>
    </div>
  );
}

/** Signed-in pages: whatever the route renders, with the tab bar floating above it. */
export function AppLayout() {
  return (
    <>
      <Outlet />
      <nav
        aria-label="Main"
        className="glass tint-nav fixed inset-x-4 bottom-[max(1.375rem,env(safe-area-inset-bottom))] z-40 mx-auto flex max-w-[27.5rem] gap-1 rounded-hero p-1.5"
      >
        {TABS.map(({ to, label, icon }) => (
          <NavLink
            key={to}
            to={to}
            className={({ isActive }) =>
              cx(
                "flex h-14 flex-1 flex-col items-center justify-center gap-[3px] rounded-option text-[0.71875rem] font-bold transition",
                isActive ? "bg-sage/13 text-sage-deep" : "text-muted hover:text-ink",
              )
            }
          >
            <Icon name={icon} size={22} stroke={1.9} />
            {label}
          </NavLink>
        ))}
      </nav>
    </>
  );
}
