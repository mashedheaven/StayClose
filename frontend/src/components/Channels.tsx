import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useEffect, useId, useRef, useState } from "react";
import { api, errorMessage } from "../lib/api";
import { cx } from "../lib/cx";
import { currentPushSubscription, deviceLabel, deviceNoun, endpointHash, pushSupport, subscribeToPush } from "../lib/device";
import { keys, useChannels, useConfig, useMe } from "../lib/queries";
import { arrival } from "../lib/reminders";
import type { Channel } from "../lib/types";
import { Icon, type IconName } from "./icons";
import { useToast } from "./toast";
import { Button, ButtonLink, chipClass, IconTile, LoadError, Notice, Spinner } from "./ui";

const KIND: Record<Channel["kind"], { icon: IconName; name: string }> = {
  webpush: { icon: "bell", name: "Notifications" },
  telegram: { icon: "send", name: "Telegram" },
  email: { icon: "mail", name: "Email" },
};

/** The hash of this browser's push subscription, so its own channel can be recognised. Null if it has
 * none, undefined until that's known. */
function useThisDevicePush(): string | null | undefined {
  const [hash, setHash] = useState<string | null>();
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

function Row({ icon, title, detail, trailing, children }: { icon: IconName; title: string; detail: ReactNode; trailing?: ReactNode; children?: ReactNode }) {
  return (
    <li className="py-3">
      <div className="flex items-center gap-3">
        <IconTile icon={icon} />
        <div className="min-w-0 flex-1">
          <p className="text-row font-semibold">{title}</p>
          <p className="text-fine break-words text-faint">{detail}</p>
        </div>
        {trailing}
      </div>
      {children}
    </li>
  );
}

/** A channel that's connected. "On" opens the few things you can do with it. */
function ConnectedRow({ channel, title, detail, backupFor, reconnect }: { channel: Channel; title: string; detail: string; backupFor: string | null; reconnect?: { start: () => void; busy: boolean } }) {
  const client = useQueryClient();
  const toast = useToast();
  const panel = useId();
  const [open, setOpen] = useState(false);
  const me = useMe();
  const onError = (e: unknown) => toast(errorMessage(e));
  const update = useMutation({
    mutationFn: (body: object) => api.patch<{ channels: Channel[] }>(`/api/channels/${channel.id}`, body),
    onSuccess: (data) => client.setQueryData(keys.channels, data.channels),
    onError,
  });
  const remove = useMutation({
    mutationFn: () => api.del(`/api/channels/${channel.id}`),
    onSuccess: () => client.invalidateQueries({ queryKey: keys.channels }),
    onError,
  });
  const test = useMutation({
    mutationFn: () => api.post(`/api/channels/${channel.id}/test`),
    onSuccess: () => toast("Sent a test message"),
    onError,
    // It may have started working again, or been switched off for good.
    onSettled: () => client.invalidateQueries({ queryKey: keys.channels }),
  });
  const busy = update.isPending || remove.isPending || Boolean(reconnect?.busy);
  const gaveUp = !channel.enabled && channel.last_error; // switched off by the server, not the user

  return (
    <Row
      icon={KIND[channel.kind].icon}
      title={title}
      detail={gaveUp ? "Switched off, because messages stopped getting through" : detail}
      trailing={
        channel.enabled ? (
          <button
            type="button"
            aria-expanded={open}
            aria-controls={panel}
            aria-label={`${title}: on. Options`}
            onClick={() => setOpen((v) => !v)}
            className={cx(chipClass("sage"), "cursor-pointer transition hover:brightness-95")}
          >
            <Icon name="check" size={13} stroke={2} /> On
            <Icon name="down" size={12} stroke={2.2} className={cx("-mr-0.5 opacity-70 transition", open && "rotate-180")} />
          </button>
        ) : (
          <Button size="sm" variant="tonal" busy={busy} onClick={() => (gaveUp && reconnect ? reconnect.start() : update.mutate({ enabled: true }))}>Turn on</Button>
        )
      }
    >
      {channel.enabled && channel.last_error && (
        <p className="mt-1.5 pl-12.5 text-fine text-amber">The last message didn't get through. Try a test, or reconnect it.</p>
      )}
      {channel.enabled && open && (
        <div id={panel} className="mt-2 pl-12.5">
          <p className="text-fine text-muted">
            {backupFor ? `A backup: only used if ${backupFor} can't be reached.` : me.data && `Your reminders arrive here ${arrival(me.data)}.`}
          </p>
          <div className="mt-1 -ml-2.5 flex flex-wrap gap-0.5">
            <Button size="sm" variant="text" busy={test.isPending} onClick={() => test.mutate()}>Send a test</Button>
            {backupFor && <Button size="sm" variant="text" disabled={busy} onClick={() => update.mutate({ primary: true })}>Use this first</Button>}
            <Button size="sm" variant="text" disabled={busy} onClick={() => update.mutate({ enabled: false })}>Turn off</Button>
            {channel.kind !== "email" && <Button size="sm" variant="text" disabled={busy} onClick={() => remove.mutate()}>Remove</Button>}
          </div>
        </div>
      )}
    </Row>
  );
}

/** Every way a reminder can reach the user, connected or not. */
export function Channels() {
  const channels = useChannels();
  const config = useConfig();
  const me = useMe();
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
      if (here) await api.del(`/api/channels/${here.id}`); // it stopped working, and this replaces it
      return api.post<{ channels: Channel[] }>("/api/channels/webpush", { subscription, label: deviceLabel() });
    },
    onSuccess: (data) => {
      client.setQueryData(keys.channels, data.channels);
      toast("Notifications are on for this device");
    },
    onError: (e) => toast(errorMessage(e)),
  });

  const telegram = useMutation({
    mutationFn: async () => {
      // Open the window inside the tap so popup blockers allow it, then point it at the bot.
      const popup = config.data?.telegram_bot_username ? window.open("", "_blank") : null;
      try {
        const link = await api.post<{ url: string | null; start_token: string }>("/api/channels/telegram/link");
        if (popup && link.url) popup.location.href = link.url;
        else popup?.close();
        return link;
      } catch (error) {
        popup?.close();
        throw error;
      }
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

  const list = channels.data ?? []; // until it loads, nothing below is shown: a guess would be wrong
  const primary = list.find((c) => c.primary);
  const backupFor = (channel: Channel) => (primary && primary.id !== channel.id ? KIND[primary.kind].name : null);
  const here = list.find((c) => c.kind === "webpush" && deviceHash && c.endpoint_hash === deviceHash);
  const elsewhere = list.filter((c) => c.kind === "webpush" && c.id !== here?.id);
  const chat = list.find((c) => c.kind === "telegram");
  const email = list.find((c) => c.kind === "email");
  const telegramOn = Boolean(chat?.enabled);

  useEffect(() => {
    if (telegramOn) window.clearInterval(poll.current);
  }, [telegramOn]);
  useEffect(() => () => window.clearInterval(poll.current), []);

  const deviceTitle = `Notifications on this ${deviceNoun()}`;
  const pushDetail = {
    supported: config.data && !vapid ? "Not set up on this server yet" : "One gentle nudge, at most once a day",
    "needs-install": "Add StayClose to your Home Screen first",
    unsupported: "This browser can't show notifications",
  }[support];

  if (channels.error && !channels.data) return <LoadError error={channels.error} onRetry={() => void channels.refetch()} />;
  if (!channels.data || deviceHash === undefined) return <Spinner />;
  return (
    <>
      <ul className="divide-y divide-line">
        {here ? (
          <ConnectedRow
            channel={here}
            title={deviceTitle}
            detail={!here.enabled ? "Turned off" : here.primary && me.data ? `Arrives ${arrival(me.data)}` : "On this device"}
            backupFor={backupFor(here)}
            reconnect={{ start: () => push.mutate(), busy: push.isPending }}
          />
        ) : (
          <Row
            icon="bell"
            title={deviceTitle}
            detail={pushDetail}
            trailing={
              support === "needs-install" ? (
                <ButtonLink to="/install" size="sm" variant="tonal">Turn on</ButtonLink>
              ) : support === "supported" && vapid ? (
                <Button size="sm" variant="tonal" busy={push.isPending} onClick={() => push.mutate()}>Turn on</Button>
              ) : undefined
            }
          />
        )}
        {elsewhere.map((c) => (
          <ConnectedRow key={c.id} channel={c} title="Notifications elsewhere" detail={c.label ?? "Another device"} backupFor={backupFor(c)} />
        ))}
        {chat ? (
          <ConnectedRow
            channel={chat}
            title="Telegram"
            detail={chat.label && chat.label !== "Telegram" ? `Connected as ${chat.label}` : "Connected"}
            backupFor={backupFor(chat)}
          />
        ) : (
          <Row
            icon="send"
            title="Telegram"
            detail="Answer right from the reminder"
            trailing={<Button size="sm" variant="tonal" busy={telegram.isPending} onClick={() => telegram.mutate()}>Connect</Button>}
          >
            {telegramToken && (
              <div className="mt-2.5">
                <Notice>
                  {config.data?.telegram_bot_username ? (
                    <>Tap <strong>Start</strong> in Telegram, then come back. This page updates by itself.</>
                  ) : (
                    <>
                      The Telegram bot isn't set up on this server. In development, send{" "}
                      <code className="break-all">/start {telegramToken}</code> to your bot.
                    </>
                  )}
                </Notice>
              </div>
            )}
          </Row>
        )}
        {email ? (
          <ConnectedRow channel={email} title="Email" detail={me.data?.email ?? email.label ?? ""} backupFor={backupFor(email)} />
        ) : (
          <Row icon="mail" title="Email" detail="Add an email to your account to use it" />
        )}
      </ul>
      {!primary && (
        <div className="pt-1 pb-3">
          <Notice tone="amber">Nothing is on yet, so reminders have nowhere to go. You'll still see them on Today.</Notice>
        </div>
      )}
    </>
  );
}
