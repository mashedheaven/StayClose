import { describe, expect, it } from "vitest";
import source from "../../public/sw.js?raw";

const ORIGIN = "https://stayclose.example";
const page = (build: string) => `<div id="root"></div><script src="/assets/index-${build}.js"></script><link href="/assets/index-${build}.css"><link href="/fonts/sans.woff2">`;
const release = (build: string) => ({ "/": page(build), "/people": page(build), [`/assets/index-${build}.js`]: build, [`/assets/index-${build}.css`]: build, "/fonts/sans.woff2": "font" });

/** Just enough of a browser to run the service worker: a site, a cache and the events. */
function browser(site: Record<string, string>) {
  const listeners: Record<string, (event: object) => void> = {};
  const caches = new Map<string, Map<string, Response>>();
  const state = { site, online: true, notifications: [] as { title: string; body: string }[] };
  const path = (request: string | { url: string }) => new URL(typeof request === "string" ? request : request.url, ORIGIN).pathname;
  const later = () => new Promise((resolve) => setTimeout(resolve)); // storage never answers at once

  const fetch = async (request: string | { url: string }) => {
    if (!state.online) throw new TypeError("Failed to fetch");
    const body = state.site[path(request)];
    return new Response(body ?? "", { status: body === undefined ? 404 : 200 });
  };
  const open = async (name: string) => {
    await later();
    const files = caches.get(name) ?? caches.set(name, new Map()).get(name)!;
    const cache = {
      match: async (request: string | { url: string }) => files.get(path(request))?.clone(),
      put: async (request: string | { url: string }, response: Response) => void files.set(path(request), new Response(await response.text())),
      add: async (request: string) => {
        const response = await fetch(request);
        if (!response.ok) throw new TypeError("Request failed");
        await cache.put(request, response);
      },
      keys: async () => [...files.keys()].map((file) => ({ url: ORIGIN + file })),
      delete: async (request: { url: string }) => files.delete(path(request)),
    };
    return cache;
  };
  const storage = {
    open,
    keys: async () => [...caches.keys()],
    delete: async (name: string) => caches.delete(name),
    match: async (request: string) => [...caches.values()].map((files) => files.get(path(request))).find(Boolean)?.clone(),
  };
  const self = {
    location: { origin: ORIGIN },
    addEventListener: (type: string, listener: (event: object) => void) => (listeners[type] = listener),
    skipWaiting: () => undefined,
    clients: { claim: async () => undefined },
    registration: { showNotification: async (title: string, { body }: { body: string }) => void state.notifications.push({ title, body }) },
  };
  new Function("self", "caches", "fetch", source)(self, storage, fetch);

  async function emit(type: string, event: object = {}) {
    const work: Promise<unknown>[] = [];
    let answer: Promise<Response> | undefined;
    listeners[type]({ ...event, waitUntil: (p: Promise<unknown>) => work.push(p), respondWith: (p: Promise<Response>) => (answer = p) });
    const response = await answer;
    const text = await response?.text(); // a browser reads the page as soon as it's handed over
    for (let done = 0; done < work.length; done++) await work[done];
    return text;
  }
  return {
    state,
    emit,
    visit: (url: string) => emit("fetch", { request: { url: ORIGIN + url, method: "GET", mode: "navigate" } }),
    load: (url: string) => emit("fetch", { request: { url: ORIGIN + url, method: "GET", mode: "no-cors" } }),
    kept: () => [...caches.values()].flatMap((files) => [...files.keys()]).sort(),
  };
}

describe("the service worker", () => {
  it("opens the app offline straight after the first visit", async () => {
    const tab = browser(release("one"));
    await tab.emit("install");
    tab.state.online = false;
    expect(await tab.visit("/today")).toBe(page("one"));
    expect(await tab.load("/assets/index-one.js")).toBe("one");
  });

  it("keeps up with new releases, and lets the old files go", async () => {
    const tab = browser(release("one"));
    await tab.emit("install");
    tab.state.site = release("two");
    expect(await tab.visit("/people")).toBe(page("two"));
    tab.state.online = false;
    expect(await tab.visit("/people")).toBe(page("two"));
    expect(await tab.load("/assets/index-two.js")).toBe("two");
    expect(tab.kept()).toEqual(["/", "/assets/index-two.css", "/assets/index-two.js", "/fonts/sans.woff2"]);
  });

  it("keeps the release it has until the next one is complete", async () => {
    const tab = browser(release("one"));
    await tab.emit("install");
    tab.state.site = { ...release("two"), "/assets/index-two.js": undefined as never }; // still being deployed
    await tab.visit("/people");
    tab.state.online = false;
    expect(await tab.visit("/people")).toBe(page("one"));
    expect(await tab.load("/assets/index-one.js")).toBe("one");
  });

  it("only ever keeps the app itself", async () => {
    const tab = browser({ ...release("one"), "/favicon.svg": "<svg/>" });
    await tab.emit("install");
    const before = tab.kept();
    await tab.visit("/favicon.svg");
    await tab.visit("/api/me/export"); // left to the browser, like every private page
    await tab.visit("/i/secret-token");
    expect(tab.kept()).toEqual(before);
    tab.state.online = false;
    expect(await tab.visit("/today")).toBe(page("one"));
  });

  it("shows a reminder, whatever shape it arrives in", async () => {
    const tab = browser(release("one"));
    const data = (text: string) => ({ json: () => JSON.parse(text), text: () => text });
    await tab.emit("push", { data: data(JSON.stringify({ web_push: 8030, notification: { title: "StayClose", body: "Maya might enjoy hearing from you" } })) });
    await tab.emit("push", { data: data("plain words") });
    await tab.emit("push");
    expect(tab.state.notifications).toEqual([
      { title: "StayClose", body: "Maya might enjoy hearing from you" },
      { title: "StayClose", body: "plain words" },
      { title: "StayClose", body: "" },
    ]);
  });
});
