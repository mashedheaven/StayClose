import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError } from "./api";
import { endpointHash, subscribeToPush } from "./device";
import { placeOnRings, polar, RINGS } from "./circle";
import { avatarTone, firstName, formatDay, formatLongDay, formatToday, formatWeekday, inDays, initials, isoDate, plural, rhythmLabel, rhythmOptions, sentence, timingLabel, todayIn } from "./format";
import { keys, queryClient, startSession } from "./queries";
import { telegramShareUrl, whatsappShareUrl } from "./reach";
import { arrival, quietEnd } from "./reminders";
import { safeNext } from "./session";
import type { Layer, Me, Person } from "./types";

const person = (overrides: Partial<Person>): Person =>
  ({ state: "later", next_around: "2026-03-12", ...overrides }) as Person;

describe("timing words", () => {
  it("never shows day counts or 'overdue'", () => {
    expect(timingLabel(person({ state: "due" }))).toBe("This week");
    expect(timingLabel(person({ state: "soon" }))).toBe("In a few days");
    expect(timingLabel(person({ state: "resting" }))).toBe("Resting");
    expect(timingLabel(person({ state: "later" }))).toMatch(/^Around /);
    for (const state of ["due", "soon", "later", "resting"] as const) {
      expect(timingLabel(person({ state })).toLowerCase()).not.toContain("overdue");
    }
  });

  it("formats rhythms and names", () => {
    expect(rhythmLabel(7)).toBe("About every week");
    expect(rhythmLabel(45)).toBe("Every 45 days");
    expect(firstName("  Alex Tan ")).toBe("Alex");
    expect(plural(1, "person", "people")).toBe("1 person");
    expect(plural(3, "person", "people")).toBe("3 people");
  });
});

describe("invite share links", () => {
  const url = "https://stayclose.app/i/abc123";
  const text = `Hey Alex! Want to stay close together? ${url}`;

  it("opens WhatsApp with the user's own message", () => {
    expect(whatsappShareUrl(text, "+65 9123 4567")).toBe(`https://wa.me/6591234567?text=${encodeURIComponent(text)}`);
    expect(whatsappShareUrl(text)).toBe(`https://wa.me/?text=${encodeURIComponent(text)}`);
  });

  it("does not repeat the link in Telegram's text field", () => {
    const share = new URL(telegramShareUrl(url, text));
    expect(share.searchParams.get("url")).toBe(url);
    expect(share.searchParams.get("text")).toBe("Hey Alex! Want to stay close together?");
  });
});

describe("rhythm picker", () => {
  it("offers every step a 'slower rhythm' answer can land on", () => {
    for (const days of [7, 14, 30, 60, 90, 180, 365, 730]) {
      expect(rhythmOptions(days).filter((r) => r.days === days)).toHaveLength(1);
    }
    expect(rhythmLabel(730)).toBe("Every couple of years");
  });

  it("keeps an unusual current rhythm visible instead of showing the wrong one", () => {
    const options = rhythmOptions(45);
    expect(options.find((r) => r.days === 45)?.label).toBe("Every 45 days");
    expect(options.map((r) => r.days)).toEqual([...options.map((r) => r.days)].sort((a, b) => a - b));
  });
});

describe("this device's push subscription", () => {
  it("hashes the endpoint exactly like the server does", async () => {
    // Same endpoint and value as the backend's test_signing_out_stops_push_on_this_device.
    expect(await endpointHash("https://fcm.googleapis.com/fcm/send/device-1")).toBe("eafab6cf00fa39bc1b7e382c2b02c41a");
  });
});

describe("dates", () => {
  const december = new Date(2026, 11, 19, 9);

  it("reads day first, like the server's own labels", () => {
    expect(formatToday(december)).toBe("Saturday, 19 December");
    expect(formatDay("2027-01-02")).toBe("2 Jan");
    expect(formatWeekday("2027-01-02")).toBe("Saturday 2 January");
  });

  it("adds the year only when the date would be ambiguous without it", () => {
    expect(formatLongDay("2026-12-12", december)).toBe("12 December");
    expect(formatLongDay("2027-01-18", december)).toBe("18 January");
    expect(formatLongDay("2025-12-12", december)).toBe("12 December 2025");
  });

  it("counts whole calendar days", () => {
    expect(isoDate(inDays(14, december))).toBe("2027-01-02");
    expect(isoDate(inDays(30, december))).toBe("2027-01-18");
  });

  it("knows what day it is where the user lives, wherever their phone is", () => {
    const now = new Date("2026-12-31T20:00:00Z");
    expect(todayIn("America/Los_Angeles", now)).toBe("2026-12-31");
    expect(todayIn("Asia/Singapore", now)).toBe("2027-01-01");
    expect(todayIn("Not/AZone", now)).toBe(isoDate(now));
  });
});

describe("when reminders arrive", () => {
  // The same table as the backend's test_reminders_arrive_when_settings_says_they_do.
  it.each([
    ["daily", 0, "09:00", "22:00", "08:00", "at 09:00"],
    ["daily", 0, "23:00", "22:00", "08:00", "at 08:00"],
    ["daily", 0, "08:00", "22:00", "08:00", "at 08:00"],
    ["daily", 0, "23:00", null, null, "at 23:00"],
    ["daily", 0, "08:00", "08:00", "08:00", "at 08:00"],
    ["weekly", 4, "09:00", "22:00", "08:00", "Fridays at 09:00"],
    ["weekly", 4, "23:00", "22:00", "08:00", "Saturdays at 08:00"],
    ["weekly", 6, "22:00", "22:00", "08:00", "Mondays at 08:00"],
    ["weekly", 4, "06:00", "22:00", "08:00", "Fridays at 08:00"],
    ["weekly", 4, "13:00", "12:00", "14:00", "Fridays at 14:00"],
  ] as const)("%s, day %i at %s, quiet %s to %s: %s", (frequency, weekday, time, start, end, expected) => {
    expect(arrival({ digest: { frequency, weekday, time }, quiet_hours: { start, end } })).toBe(expected);
  });

  it("never offers quiet hours that end when they start, which would mean none", () => {
    expect(quietEnd("22:00", "")).toBe("08:00");
    expect(quietEnd("21:00", "07:00")).toBe("07:00");
    expect(quietEnd("08:00", "08:00")).toBe("16:00");
    expect(quietEnd("08:00", "")).toBe("16:00");
    expect(quietEnd("20:00", "20:00")).toBe("04:00");
    expect(quietEnd("", "08:00")).toBe("");
  });
});

describe("after signing in", () => {
  it("only ever goes to a page of ours", () => {
    for (const next of ["/today", "/i/abc123", "/people/42?welcome=1"]) expect(safeNext(next)).toBe(next);
    for (const next of ["//evil.example", "https://evil.example", "/\\evil.example", "/\t/evil.example", "javascript:alert(1)", "people", "", null, undefined]) {
      expect(safeNext(next)).toBeNull();
    }
  });

  it("starts without anything an earlier account left in this tab", () => {
    queryClient.setQueryData(keys.people, { people: [person({ display_name: "Somebody else's friend" })] });
    startSession({ display_name: "Noor" } as Me);
    expect(queryClient.getQueryData(keys.people)).toBeUndefined();
    expect(queryClient.getQueryData<Me>(keys.me)?.display_name).toBe("Noor");
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
  queryClient.clear();
});

describe("turning on notifications", () => {
  it("cancels a subscription that was left behind before making a new one", async () => {
    const steps: string[] = [];
    const subscription = (endpoint: string) => ({ toJSON: () => ({ endpoint }), unsubscribe: async () => steps.push(`cancelled ${endpoint}`) });
    const pushManager = { getSubscription: async () => subscription("old"), subscribe: async () => (steps.push("subscribed"), subscription("new")) };
    vi.stubGlobal("Notification", { requestPermission: async () => "granted" });
    vi.stubGlobal("navigator", { serviceWorker: { ready: Promise.resolve({ pushManager }) } });
    expect(await subscribeToPush("BPx_")).toEqual({ endpoint: "new" });
    expect(steps).toEqual(["cancelled old", "subscribed"]);
  });
});

describe("talking to the server", () => {
  const answer = (body: string, status = 200) => vi.stubGlobal("fetch", async () => new Response(body, { status }));

  it("notices when the session has ended", async () => {
    startSession({ display_name: "Sam" } as Me);
    answer(JSON.stringify({ error: { code: "not_signed_in", message: "Please sign in." } }), 401);
    await expect(queryClient.fetchQuery({ queryKey: keys.today, queryFn: () => api.get("/api/today") })).rejects.toThrow("Please sign in.");
    expect(queryClient.getQueryData(keys.me)).toBeNull(); // null means signed out; undefined, not known
  });

  it("doesn't take someone else's page for an answer", async () => {
    answer("<html>Sign in to this Wi-Fi</html>");
    await expect(api.get("/api/me")).rejects.toBeInstanceOf(ApiError);
  });

  it("says so when there's no connection", async () => {
    vi.stubGlobal("fetch", () => Promise.reject(new TypeError("Failed to fetch")));
    await expect(api.get("/api/me")).rejects.toMatchObject({ code: "offline", message: expect.stringContaining("offline") });
  });
});

describe("avatars", () => {
  it("keeps one colour per person, the same one the invite page uses", () => {
    // Same names and values as the backend's test_avatars_match_the_app.
    const names = ["Sam", "Maya Lin", "Arjun Rao", "Nadia Haddad", "Zoë Ångström", "陈伟"];
    expect(names.map(avatarTone)).toEqual([1, 3, 2, 1, 2, 5]);
    expect(names.map(initials)).toEqual(["S", "ML", "AR", "NH", "ZÅ", "陈"]);
  });

  it("starts sentences with a capital", () => {
    expect(sentence("about every week")).toBe("About every week");
  });
});

describe("the drawing of your circle", () => {
  const circle = (counts: Partial<Record<Layer, number>>) =>
    Object.entries(counts).flatMap(([layer, n]) => Array.from({ length: n }, (_, i) => ({ id: `${layer}-${i}`, layer: Number(layer) as Layer })));

  function spots(people: ReturnType<typeof circle>) {
    return placeOnRings(people).map((p) => {
      const ring = RINGS.find((r) => r.layer === p.layer)!;
      return { ...p, ...polar(0, 0, ring.radius, p.angle) };
    });
  }

  it.each([
    { 5: 1 },
    { 5: 3, 15: 4, 50: 2 },
    { 5: 5, 15: 10 },
    { 5: 15 },
    { 15: 15 },
    { 50: 15 },
    { 150: 15 },
    { 5: 5, 15: 15, 50: 20, 150: 40 },
  ] as Partial<Record<Layer, number>>[])("never lets two people overlap, or fall off the card: %j", (counts) => {
    const placed = spots(circle(counts));
    placed.forEach((a, i) => {
      expect(a.dot).toBeGreaterThanOrEqual(9);
      expect(a.y).toBeLessThanOrEqual(0); // above the card's bottom edge
      for (const b of placed.slice(i + 1)) {
        expect(Math.hypot(a.x - b.x, a.y - b.y)).toBeGreaterThanOrEqual(a.dot + b.dot);
      }
    });
  });

  it("accounts for everyone, with +N when a ring is full", () => {
    for (const counts of [{ 5: 4 }, { 5: 15 }, { 15: 40 }] as Partial<Record<Layer, number>>[]) {
      const people = circle(counts);
      const placed = placeOnRings(people);
      const shown = placed.filter((p) => p.item).length;
      const hidden = placed.reduce((sum, p) => sum + p.overflow, 0);
      expect(shown + hidden).toBe(people.length);
    }
    expect(placeOnRings(circle({ 5: 4 })).some((p) => p.overflow)).toBe(false);
  });
});
