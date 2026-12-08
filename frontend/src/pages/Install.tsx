import { Bell, Share, SquarePlus } from "lucide-react";
import { Link } from "react-router";
import { PlainLayout } from "../components/Layout";
import { Brand } from "../components/ui";
import { isIOS, isStandalone } from "../lib/device";

/** iPhones only allow web push for web apps added to the Home Screen. This coach screen
 * explains the three taps it takes. */
export default function Install() {
  const steps = isIOS()
    ? [
        { icon: Share, text: "Tap the Share button in Safari's toolbar." },
        { icon: SquarePlus, text: "Choose “Add to Home Screen”, then “Add”." },
        { icon: Bell, text: "Open StayClose from your Home Screen and turn on notifications in Settings." },
      ]
    : [
        { icon: SquarePlus, text: "Open your browser menu and choose “Install app” or “Add to Home screen”." },
        { icon: Bell, text: "Open StayClose from your home screen and turn on notifications in Settings." },
      ];
  return (
    <PlainLayout>
      <Link to="/today">
        <Brand />
      </Link>
      <div className="rise mt-10">
        <h1 className="font-serif text-4xl font-semibold tracking-tight">Add StayClose to your Home Screen</h1>
        {isStandalone() ? (
          <p className="mt-3 text-muted">You're already using the installed app. You can turn on notifications in Settings.</p>
        ) : (
          <>
            <p className="mt-3 text-muted">
              It takes a few seconds, opens like an app, and lets reminders arrive as notifications. Prefer not to? Telegram
              or email work just as well.
            </p>
            <ol className="mt-8 space-y-4">
              {steps.map(({ icon: Icon, text }, index) => (
                <li key={text} className="flex items-start gap-4 rounded-3xl border border-line bg-surface p-5">
                  <span className="flex size-10 shrink-0 items-center justify-center rounded-full bg-sage-soft font-semibold text-sage">
                    {index + 1}
                  </span>
                  <span className="pt-2">
                    <Icon className="mr-2 inline size-5 align-text-bottom text-sage" aria-hidden />
                    {text}
                  </span>
                </li>
              ))}
            </ol>
          </>
        )}
        <Link to="/settings" className="mt-8 inline-block font-semibold text-sage underline">
          Back to settings
        </Link>
      </div>
    </PlainLayout>
  );
}
