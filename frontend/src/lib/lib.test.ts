import { describe, expect, it } from "vitest";
import { endpointHash } from "./device";
import { placeOnRings, polar, RINGS } from "./circle";
import { avatarTone, firstName, formatDay, formatLongDay, formatToday, formatWeekday, inDays, initials, isoDate, plural, rhythmLabel, rhythmOptions, sentence, timingLabel } from "./format";
import { telegramShareUrl, whatsappShareUrl } from "./reach";
import type { Layer, Person } from "./types";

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
