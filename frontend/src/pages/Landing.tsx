import { Link, Navigate } from "react-router";
import { SampleCircle } from "../components/Circle";
import { Icon, type IconName } from "../components/icons";
import { Screen } from "../components/Layout";
import { Brand, ButtonLink, Card } from "../components/ui";
import { useMe } from "../lib/queries";

const PRINCIPLES: { icon: IconName; title: string; body: string }[] = [
  { icon: "lock", title: "Private reminders are just for you", body: "Add the people you don't want to drift from. They're never notified." },
  { icon: "heart", title: "Shared connections need both of you", body: "Either of you can pause, leave or block at any time, and the other is never told." },
  { icon: "leaf", title: "Made to be opened rarely", body: "At most one gentle message a day. No feeds, no streaks, no red badges." },
];

export default function Landing() {
  const me = useMe();
  if (me.data) return <Navigate to="/today" replace />;
  return (
    <Screen glow="meadow">
      <header className="flex items-center justify-between">
        <Brand />
        <Link to="/login" className="text-body font-semibold text-sage">Sign in</Link>
      </header>

      <Card radius="rounded-hero" padding="px-4 pt-4.5" className="mt-1.5 overflow-hidden">
        <SampleCircle />
      </Card>

      <section className="mt-2 flex flex-col gap-3">
        <p className="text-over text-sage uppercase">Gentle reminders, not a feed</p>
        <h1 className="headline text-[2.75rem]">Stay close to the people who matter.</h1>
        <p className="text-action text-muted">
          Every so often, StayClose suggests a voice note or a call to someone you love, then gets out of the way. The
          conversation stays where it already lives: WhatsApp, Telegram, the phone.
        </p>
      </section>

      <div className="mt-1.5 flex flex-col gap-1.5">
        <ButtonLink to="/login" size="lg" className="w-full">Get started</ButtonLink>
        <ButtonLink to="/login" variant="text" className="w-full text-sage-deep">I already have an account</ButtonLink>
      </div>

      <section aria-label="How it works" className="mt-3.5 flex flex-col gap-2.5">
        {PRINCIPLES.map(({ icon, title, body }) => (
          <Card key={title} radius="rounded-option" padding="p-4">
            <div className="flex items-start gap-3.5">
              <span className="flex size-10 shrink-0 items-center justify-center rounded-[0.875rem] bg-sage-soft text-sage">
                <Icon name={icon} size={20} />
              </span>
              <div className="flex min-w-0 flex-col gap-[3px]">
                <h2 className="text-row leading-[1.3] font-bold tracking-[-0.01em]">{title}</h2>
                <p className="text-note text-muted">{body}</p>
              </div>
            </div>
          </Card>
        ))}
      </section>

      <p className="mt-2 text-fine text-muted">
        People underestimate how much others appreciate being reached out to (Liu, Rim, Min &amp; Min, 2022), and a voice
        builds more connection than text (Kumar &amp; Epley, 2021).
      </p>
      <footer className="flex gap-4.5 text-fine font-semibold text-muted">
        <Link to="/privacy" className="hover:text-ink">Privacy</Link>
        <Link to="/dpo" className="hover:text-ink">Data Protection Officer</Link>
      </footer>
    </Screen>
  );
}
