import { HeartHandshake, Settings, Sun, Users } from "lucide-react";
import type { ReactNode } from "react";
import { NavLink, Outlet } from "react-router";

const TABS = [
  { to: "/today", label: "Today", icon: Sun },
  { to: "/people", label: "People", icon: Users },
  { to: "/status", label: "You", icon: HeartHandshake },
  { to: "/settings", label: "Settings", icon: Settings },
];

export function AppLayout() {
  return (
    <div className="min-h-dvh pb-[calc(env(safe-area-inset-bottom)+5.5rem)]">
      <main className="mx-auto w-full max-w-lg px-4 pt-[max(1.5rem,env(safe-area-inset-top))]">
        <Outlet />
      </main>
      <nav
        aria-label="Main"
        className="fixed inset-x-0 bottom-0 z-40 border-t border-line bg-paper/90 pb-[env(safe-area-inset-bottom)] backdrop-blur-md"
      >
        <ul className="mx-auto flex max-w-lg justify-around">
          {TABS.map(({ to, label, icon: Icon }) => (
            <li key={to} className="flex-1">
              <NavLink
                to={to}
                className={({ isActive }) =>
                  `flex min-h-16 flex-col items-center justify-center gap-0.5 text-xs font-semibold transition ${isActive ? "text-sage" : "text-faint hover:text-muted"}`
                }
              >
                <Icon className="size-6" aria-hidden />
                {label}
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>
    </div>
  );
}

export function PlainLayout({ children }: { children: ReactNode }) {
  return (
    <div className="min-h-dvh">
      <main className="mx-auto w-full max-w-lg px-4 pt-[max(1.5rem,env(safe-area-inset-top))] pb-16">{children}</main>
    </div>
  );
}
