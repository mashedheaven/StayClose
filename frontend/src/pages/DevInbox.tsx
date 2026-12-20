import { useQuery } from "@tanstack/react-query";
import { Screen } from "../components/Layout";
import { BackLink, Card, EmptyState, Spinner } from "../components/ui";
import { api } from "../lib/api";

interface OutboxMessage {
  id: number;
  channel: string;
  to: string;
  subject: string | null;
  body: string;
  link: string | null;
  at: string;
}

/** Development only: emails, Telegram messages and pushes captured by the console backends. */
export default function DevInbox() {
  const inbox = useQuery({
    queryKey: ["dev-outbox"],
    queryFn: () => api.get<{ messages: OutboxMessage[] }>("/api/dev/outbox"),
    refetchInterval: 3000,
    retry: false,
  });
  return (
    <Screen glow="hearth">
      <BackLink to="/login">Sign in</BackLink>
      <header className="flex flex-col gap-1.5">
        <h1 className="headline text-[2.5rem]">Development inbox</h1>
        <p className="text-body text-muted">Messages this server would have sent. Refreshes every few seconds.</p>
      </header>
      {inbox.isPending ? (
        <Spinner />
      ) : inbox.error ? (
        <p className="text-body text-muted">The inbox is only available when the server runs in development mode.</p>
      ) : inbox.data.messages.length === 0 ? (
        <EmptyState icon="mail" title="Nothing yet">Request a sign-in link and it will appear here.</EmptyState>
      ) : (
        <ul className="flex flex-col gap-2.5">
          {inbox.data.messages.map((m) => (
            <li key={m.id}>
              <Card>
                <p className="text-chip text-faint">{m.channel} to {m.to}, {new Date(m.at).toLocaleTimeString("en-SG", { hour12: false })}</p>
                {m.subject && <p className="mt-1 text-row font-bold">{m.subject}</p>}
                {m.link ? (
                  <a href={m.link} className="mt-2.5 inline-flex min-h-9.5 items-center rounded-full bg-primary px-3.5 text-note font-semibold text-white shadow-lift">Open sign-in link</a>
                ) : (
                  <pre className="mt-2 font-sans text-small break-words whitespace-pre-wrap text-muted">{m.body}</pre>
                )}
              </Card>
            </li>
          ))}
        </ul>
      )}
    </Screen>
  );
}
