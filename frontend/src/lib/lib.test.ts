import { describe, expect, it } from "vitest";
import { endpointHash } from "./device";
import { firstName, plural, rhythmLabel, rhythmOptions, timingLabel } from "./format";
import { telegramShareUrl, whatsappShareUrl } from "./reach";
import type { Person } from "./types";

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
    expect(rhythmLabel(7)).toBe("About once a week");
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
