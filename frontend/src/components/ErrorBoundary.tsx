import { Component, type ReactNode } from "react";
import { Screen } from "./Layout";
import { Brand, Button } from "./ui";

/** The last resort: if a screen breaks, say so and offer a way on, rather than leave a blank page. */
export class ErrorBoundary extends Component<{ children: ReactNode }, { broken: boolean }> {
  state = { broken: false };

  static getDerivedStateFromError() {
    return { broken: true };
  }

  render() {
    if (!this.state.broken) return this.props.children;
    return (
      <Screen glow="hearth">
        <Brand />
        <header className="mt-12 flex flex-col gap-2">
          <h1 className="headline text-[2.75rem]">Something went wrong</h1>
          <p className="text-lead text-muted">That's on us. Everything you saved is still there.</p>
        </header>
        <div className="flex flex-wrap gap-1.5">
          <Button size="lg" onClick={() => window.location.reload()}>Load it again</Button>
          <Button size="lg" variant="text" onClick={() => window.location.assign("/today")}>Go to Today</Button>
        </div>
      </Screen>
    );
  }
}
