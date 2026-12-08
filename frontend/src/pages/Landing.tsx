import { HeartHandshake, Lock, Sprout } from "lucide-react";
import { Link, Navigate, useNavigate } from "react-router";
import { PlainLayout } from "../components/Layout";
import { Brand, Button } from "../components/ui";
import { useMe } from "../lib/queries";

const PRINCIPLES = [
  {
    icon: Lock,
    title: "Private reminders are just for you",
    body: "Add the people you don't want to drift from. They're never notified, and nothing about them is shared with anyone.",
  },
  {
    icon: HeartHandshake,
    title: "Shared connections need both of you to say yes",
    body: "Invite someone to stay close together. Either of you can pause, leave or block at any time, and the other is never told.",
  },
  {
    icon: Sprout,
    title: "Made to be opened rarely",
    body: "At most one gentle message a day. No feeds, no streaks, no red badges. We count catch-ups, not screen time.",
  },
];

export default function Landing() {
  const me = useMe();
  const navigate = useNavigate();
  if (me.data) return <Navigate to="/today" replace />;
  return (
    <PlainLayout>
      <Brand />
      <section className="rise mt-12">
        <h1 className="font-serif text-[2.6rem] leading-[1.1] font-semibold tracking-tight">
          Stay close to the people who matter.
        </h1>
        <p className="mt-5 text-lg leading-relaxed text-muted">
          Every so often, StayClose suggests a voice note or a call to someone you love, then gets out of the way. You keep
          the conversation where it already lives: WhatsApp, Telegram, the phone.
        </p>
        <div className="mt-8 flex flex-col gap-3">
          <Button size="lg" onClick={() => navigate("/login")}>
            Get started
          </Button>
          <Link to="/login" className="py-2 text-center font-semibold text-sage">
            I already have an account
          </Link>
        </div>
      </section>

      <section className="mt-12 space-y-3">
        {PRINCIPLES.map(({ icon: Icon, title, body }) => (
          <div key={title} className="flex gap-4 rounded-3xl border border-line bg-surface p-5">
            <div className="flex size-11 shrink-0 items-center justify-center rounded-full bg-sage-soft text-sage">
              <Icon className="size-5" aria-hidden />
            </div>
            <div>
              <h2 className="font-semibold">{title}</h2>
              <p className="mt-1 text-[0.95rem] text-muted">{body}</p>
            </div>
          </div>
        ))}
      </section>

      <p className="mt-10 text-sm leading-relaxed text-faint">
        People consistently underestimate how much others appreciate being reached out to (Liu, Rim, Min &amp; Min, 2022),
        and a voice builds more connection than text (Kumar &amp; Epley, 2021). StayClose is built on both findings.
      </p>
      <footer className="mt-10 flex gap-4 text-sm text-faint">
        <Link to="/privacy" className="hover:text-ink">Privacy</Link>
        <Link to="/dpo" className="hover:text-ink">Data Protection Officer</Link>
      </footer>
    </PlainLayout>
  );
}
