import { Link } from "react-router";
import { Icon, type IconName } from "../components/icons";
import { Screen } from "../components/Layout";
import { Brand, ButtonLink, Card } from "../components/ui";
import { isIOS, isStandalone } from "../lib/device";

const LAST: { icon: IconName; text: string } = {
  icon: "bell",
  text: "Open StayClose from your Home Screen and turn on notifications in Settings.",
};

/** iPhones only allow web push for web apps added to the Home Screen. This coach screen
 * explains the three taps it takes. */
export default function Install() {
  const installed = isStandalone();
  const steps: { icon: IconName; text: string }[] = isIOS()
    ? [
        { icon: "share", text: "Tap the Share button in Safari's toolbar." },
        { icon: "homescreen", text: "Choose “Add to Home Screen”, then “Add”." },
        LAST,
      ]
    : [{ icon: "homescreen", text: "Open your browser's menu and choose “Install app” or “Add to Home screen”." }, LAST];
  return (
    <Screen glow="meadow">
      <Link to="/today" className="self-start"><Brand /></Link>
      <header className="mt-9 flex flex-col gap-2.5">
        <h1 className="headline text-[2.5rem]">Add StayClose to your Home Screen</h1>
        <p className="text-lead text-muted">
          {installed
            ? "You're already using the installed app. You can turn on notifications in Settings."
            : "It takes a few seconds, opens like an app, and lets reminders arrive as notifications. Prefer not to? Telegram or email work just as well."}
        </p>
      </header>
      {!installed && (
        <ol className="mt-2 flex flex-col gap-2.5">
          {steps.map(({ icon, text }, index) => (
            <li key={text}>
              <Card radius="rounded-option" padding="px-4 py-3.5">
                <div className="flex items-center gap-3.5">
                  <span aria-hidden className="flex size-10 shrink-0 items-center justify-center rounded-full bg-sage-soft font-bold text-sage-deep">{index + 1}</span>
                  <p className="flex-1 text-row">{text}</p>
                  <Icon name={icon} size={22} className="text-sage" />
                </div>
              </Card>
            </li>
          ))}
        </ol>
      )}
      <ButtonLink to="/settings" variant="text" className="-ml-2.5 self-start text-sage-deep">
        <Icon name="back" /> Back to settings
      </ButtonLink>
    </Screen>
  );
}
