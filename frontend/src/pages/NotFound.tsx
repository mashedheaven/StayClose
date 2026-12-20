import { BareCircle } from "../components/Circle";
import { Icon } from "../components/icons";
import { Screen } from "../components/Layout";
import { Brand, ButtonLink } from "../components/ui";

export default function NotFound() {
  return (
    <Screen glow="hearth">
      <Brand />
      <div className="mt-12"><BareCircle /></div>
      <header className="flex flex-col gap-2">
        <h1 className="headline text-[2.75rem]">Nothing here</h1>
        <p className="text-lead text-muted">That page doesn't exist, or it moved.</p>
      </header>
      <ButtonLink to="/today" size="lg" className="self-start"><Icon name="forward" /> Go to Today</ButtonLink>
    </Screen>
  );
}
