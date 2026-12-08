import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Bell, Mail, Send, Smartphone, Trash2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { api, errorMessage } from "../lib/api";
import { currentPushSubscription, deviceLabel, endpointHash, pushSupport, subscribeToPush } from "../lib/device";
import { keys, useChannels, useConfig } from "../lib/queries";
import type { Channel } from "../lib/types";
import { useToast } from "./toast";
import { Button, Chip, Notice } from "./ui";

const KIND_ICON = { webpush: Smartphone, email: Mail, telegram: Send };
const KIND_LABEL = { webpush: "Notifications", email: "Email", telegram: "Telegram" };

/** The hash of this browser's push subscription, so its own channel can be recognised. */
function useThisDevicePush(): string | null {
  const [hash, setHash] = useState<string | null>(null);
  const channels = useChannels();
  useEffect(() => {
    let cancelled = false;
    void currentPushSubscription().then(async (subscription) => {
      const value = subscription ? await endpointHash(subscription.endpoint) : null;
      if (!cancelled) setHash(value);
    });
    return () => {
      cancelled = true;
    };
  }, [channels.data]);
  return hash;
}

function ChannelRow({ channel, thisDevice }: { channel: Channel; thisDevice: boolean }) {
  const client = useQueryClient();
  const toast = useToast();
  const update = useMutation({
    mutationFn: (body: object) => api.patch<{ channels: Channel[] }>(`/api/channels/${channel.id}`, body),
    onSuccess: (data) => client.setQueryData(keys.channels, data.channels),
    onError: (e) => toast(errorMessage(e)),
  });
  const remove = useMutation({
    mutationFn: () => api.del(`/api/channels/${channel.id}`),
    onSuccess: () => client.invalidateQueries({ queryKey: keys.channels }),
    onError: (e) => toast(errorMessage(e)),
  });
  const test = useMutation({
    mutationFn: () => api.post(`/api/channels/${channel.id}/test`),
    onSuccess: () => toast("Sent a test message"),
    onError: (e) => toast(errorMessage(e)),
  });
  const Icon = KIND_ICON[channel.kind];
  const busy = update.isPending || remove.isPending;
  return (
    <li className="py-3">
      <div className="flex items-center gap-3">
        <Icon className="size-5 shrink-0 text-sage" aria-hidden />
        <div className="min-w-0 flex-1">
          <p className="flex flex-wrap items-center gap-1.5 font-medium">
            {KIND_LABEL[channel.kind]}
            {channel.primary && <Chip tone="sage">Reminders go here</Chip>}
            {thisDevice && <Chip>This device</Chip>}
            {!channel.enabled && <Chip>Off</Chip>}
          </p>
          <p className="truncate text-sm text-muted">{channel.label}</p>
          {channel.last_error && channel.enabled && <p className="text-sm text-warm">Last attempt failed. Try reconnecting.</p>}
        </div>
      </div>
      <div className="mt-1 flex flex-wrap gap-1 pl-8">
        {channel.enabled ? (
          <>
            {!channel.primary && (
              <Button size="sm" variant="ghost" disabled={busy} onClick={() => update.mutate({ primary: true })}>Use</Button>
            )}
            <Button size="sm" variant="ghost" onClick={() => test.mutate()} busy={test.isPending}>Test</Button>
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => update.mutate({ enabled: false })}>Turn off</Button>
          </>
        ) : (
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => update.mutate({ enabled: true })}>Turn on</Button>
        )}
        {channel.kind !== "email" && (
          <Button size="sm" variant="ghost" aria-label={`Remove ${KIND_LABEL[channel.kind]}`} disabled={busy} onClick={() => remove.mutate()}>
            <Trash2 className="size-4" aria-hidden />
          </Button>
        )}
      </div>
    </li>
  );
}

export function RemindersSetup() {
  const channels = useChannels();
  const config = useConfig();
  const client = useQueryClient();
  const toast = useToast();
  const [telegramToken, setTelegramToken] = useState<string | null>(null);
  const poll = useRef<number | undefined>(undefined);
  const support = pushSupport();
  const vapid = config.data?.vapid_public_key;
  const deviceHash = useThisDevicePush();

  const push = useMutation({
    mutationFn: async () => {
      if (!vapid) throw new Error("Push notifications aren't set up on this server yet.");
      const subscription = await subscribeToPush(vapid);
      return api.post<{ channels: Channel[] }>("/api/channels/webpush", { subscription, label: deviceLabel() });
    },
    onSuccess: (data) => {
      client.setQueryData(keys.channels, data.channels);
      toast("Notifications are on for this device 🌱");
    },
    onError: (e) => toast(errorMessage(e)),
  });

  const telegram = useMutation({
    mutationFn: async () => {
      // Open the window inside the tap so popup blockers allow it, then point it at the bot.
      const popup = config.data?.telegram_bot_username ? window.open("", "_blank") : null;
      const link = await api.post<{ url: string | null; start_token: string }>("/api/channels/telegram/link");
      if (popup && link.url) popup.location.href = link.url;
      else popup?.close();
      return link;
    },
    onSuccess: (link) => {
      setTelegramToken(link.start_token);
      const started = Date.now();
      window.clearInterval(poll.current);
      poll.current = window.setInterval(() => {
        void client.invalidateQueries({ queryKey: keys.channels });
        if (Date.now() - started > 120_000) window.clearInterval(poll.current);
      }, 3000);
    },
    onError: (e) => toast(errorMessage(e)),
  });

  const list = channels.data ?? [];
  const pushHere = list.find((c) => c.kind === "webpush" && deviceHash !== null && c.endpoint_hash === deviceHash);
  const hasTelegram = list.some((c) => c.kind === "telegram" && c.enabled);

  useEffect(() => {
    if (hasTelegram) window.clearInterval(poll.current);
  }, [hasTelegram]);
  useEffect(() => () => window.clearInterval(poll.current), []);

  return (
    <div>
      {list.length > 0 ? (
        <ul className="divide-y divide-line">
          {list.map((c) => <ChannelRow key={c.id} channel={c} thisDevice={c.id === pushHere?.id} />)}
        </ul>
      ) : (
        <Notice tone="warm">No reminder channel yet. Pick one below so reminders can reach you.</Notice>
      )}

      <div className="mt-4 grid gap-2">
        {!pushHere && support === "supported" && (
          <Button variant="quiet" onClick={() => push.mutate()} busy={push.isPending} disabled={!vapid}>
            <Bell className="size-4" aria-hidden /> Turn on notifications on this device
          </Button>
        )}
        {!pushHere && support === "supported" && !vapid && (
          <p className="text-sm text-faint">Push isn't configured on this server. Telegram or email work just as well.</p>
        )}
        {!pushHere && support === "needs-install" && (
          <Link to="/install" className="rounded-2xl bg-sunken px-4 py-3 text-sm">
            <strong>On iPhone, notifications need StayClose on your Home Screen.</strong> Show me how →
          </Link>
        )}
        {!hasTelegram && (
          <Button variant="quiet" onClick={() => telegram.mutate()} busy={telegram.isPending}>
            <Send className="size-4" aria-hidden /> Connect Telegram
          </Button>
        )}
      </div>

      {telegramToken && !hasTelegram && (
        <div className="mt-3">
          <Notice>
            {config.data?.telegram_bot_username ? (
              <>Tap <strong>Start</strong> in Telegram, then come back. This page updates by itself.</>
            ) : (
              <>
                The Telegram bot isn't configured on this server. In development, send{" "}
                <code className="break-all">/start {telegramToken}</code> to your bot.
              </>
            )}
          </Notice>
        </div>
      )}
      <p className="mt-3 text-sm text-faint">
        StayClose writes at most once a day. If a channel fails, the next one is tried. Turned-off channels are never used.
      </p>
    </div>
  );
}
