import { useQuery } from "@tanstack/react-query";
import { Inbox } from "lucide-react";
import { Link } from "react-router";
import { PlainLayout } from "../components/Layout";
import { Card, EmptyState, Spinner } from "../components/ui";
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
    <PlainLayout>
      <h1 className="font-serif text-3xl font-semibold">Development inbox</h1>
      <p className="mt-1 text-muted">Messages the server would have sent. Refreshes every few seconds.</p>
      {inbox.isPending ? (
        <Spinner />
      ) : inbox.error ? (
        <p className="mt-6 text-muted">The inbox is only available when the server runs in development mode.</p>
      ) : inbox.data.messages.length === 0 ? (
        <EmptyState icon={<Inbox className="size-6" />} title="Nothing yet">Request a sign-in link and it will appear here.</EmptyState>
      ) : (
        <div className="mt-6 space-y-3">
          {inbox.data.messages.map((m) => (
            <Card key={m.id}>
              <p className="text-xs font-semibold uppercase tracking-wide text-faint">
                {m.channel} · to {m.to} · {new Date(m.at).toLocaleTimeString()}
              </p>
              {m.subject && <p className="mt-1 font-semibold">{m.subject}</p>}
              {m.link ? (
                <a href={m.link} className="mt-3 inline-block rounded-full bg-sage px-4 py-2 font-semibold text-sage-ink">
                  Open sign-in link
                </a>
              ) : (
                <pre className="mt-2 whitespace-pre-wrap font-sans text-sm text-muted">{m.body}</pre>
              )}
            </Card>
          ))}
        </div>
      )}
      <Link to="/login" className="mt-8 inline-block text-sage underline">Back to sign in</Link>
    </PlainLayout>
  );
}
