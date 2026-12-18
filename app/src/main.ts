import "./styles/fonts.css";
import "./styles/design.css";
import "./styles/app.css";
import { Bridge, BridgeError, type Hello } from "./lib/bridge";
import { inTauri, tauriTransport } from "./lib/transport";
import { Router, parseHash, type Route, type Screen } from "./lib/router";
import { type AuthStatus, authFlags, unknownAuth } from "./lib/auth";
import { type Ctx, type HoursState, type Prefs, defaultPrefs, freshStores, wireEvents } from "./ctx";
import { Store } from "./state/store";
import { mountHoursDialog, mountPrivacyDialog } from "./components/dialogs";
import { paintChips } from "./components/chrome";
import { unregisterHotkey } from "./tauri/platform";
import { html } from "./lib/html";
import { pass } from "./screens/pass";
import { profile } from "./screens/profile";
import { projects } from "./screens/projects";
import { views } from "./screens/views";
import { home } from "./screens/home";
import { consent } from "./screens/consent";
import { live } from "./screens/live";
import { debrief } from "./screens/debrief";
import { sessions } from "./screens/sessions";
import { settings } from "./screens/settings";
import { mockSetup } from "./screens/mock-setup";
import { mockRun } from "./screens/mock-run";
import { signin } from "./screens/signin";
import { checkout } from "./screens/checkout";

const app = document.getElementById("app") as HTMLElement;
const announcer = document.getElementById("announcer") as HTMLElement;
const toasts = document.getElementById("toasts") as HTMLElement;

function fatal(title: string, message: string): void {
  app.innerHTML = html`<div class="page"><div class="wrap"><main id="main"><div class="state" role="alert">
    <h1 style="font-size:28px">${title}</h1><p class="lede">${message}</p>
    <div class="actions"><button type="button" class="btn go" onclick="location.reload()">Try again</button></div></div></main></div></div>`.value;
}

async function connect(): Promise<Bridge> {
  if (inTauri()) return new Bridge(await tauriTransport());
  const ws = import.meta.env.DEV ? new URLSearchParams(location.search).get("engine") : null;
  if (import.meta.env.DEV && ws) {
    const { devWebSocketTransport } = await import("./lib/dev-transport");
    return new Bridge(devWebSocketTransport(ws));
  }
  throw new BridgeError("no_engine", "TrueAI needs its desktop app to run. Open the TrueAI app instead of a web page.");
}

async function boot(): Promise<void> {
  app.innerHTML = `<div class="page"><div class="wrap"><main id="main"><div class="state" role="status"><span class="spinner" aria-hidden="true"></span><p class="muted">Starting TrueAI…</p></div></main></div></div>`;
  let bridge: Bridge;
  let hello: Hello;
  try {
    bridge = await connect();
    hello = await Promise.race([
      bridge.ready,
      new Promise<never>((_, rej) => setTimeout(() => rej(new BridgeError("timeout", "TrueAI's engine didn't start. Restart the app; if it keeps happening, reinstall.")), 30_000)),
    ]);
  } catch (e) {
    fatal("TrueAI couldn't start", (e as Error).message);
    return;
  }

  const stores = freshStores();
  const hours = new Store<HoursState>({ usage: null, refund: null, error: "" });
  const prefs = new Store<Prefs>(defaultPrefs());
  const auth = new Store<AuthStatus>(unknownAuth());
  const toast: Ctx["toast"] = (message, kind = "info") => {
    const el = document.createElement("div");
    el.className = `toast ${kind}`;
    el.setAttribute("role", kind === "error" ? "alert" : "status");
    el.textContent = message;
    toasts.appendChild(el);
    setTimeout(() => el.remove(), kind === "error" ? 9000 : 4500);
  };
  const ctx: Ctx = {
    bridge, hello, ...stores, hours, prefs, auth, toast,
    go: (path) => { location.hash = `#/${path}`; },
    async refreshHours() {
      try {
        const r = await bridge.request("usage.get");
        hours.set({ usage: r.usage, refund: r.refund, error: "" });
      } catch (e) {
        hours.update((h) => ({ ...h, error: (e as Error).message }));
      }
    },
    openHours: () => undefined,
    async refreshAuth() {
      try {
        auth.set(await bridge.request<AuthStatus>("auth.status"));
      } catch { /* keep what we knew */ }
      return auth.get();
    },
  };
  wireEvents(bridge, ctx);
  mountHoursDialog(ctx);
  mountPrivacyDialog(ctx);
  bridge.on("engine.lost", () => {
    void unregisterHotkey(hello.hotkey); // the live panel's cleanup won't run once the page is replaced
  });
  bridge.on("engine.lost", () => fatal("TrueAI's engine stopped", "Your profile and hours are safe. Restart the app to continue."));
  await ctx.refreshAuth();
  void ctx.refreshHours();
  // Someone signed in or out (here, or the server ended the session): the hours change with it.
  bridge.on("auth.changed", (d: AuthStatus) => {
    const was = auth.get().signed_in;
    auth.set(d);
    void ctx.refreshHours();
    const mine = authFlags.selfInitiated;
    authFlags.selfInitiated = false;
    if (was && !d.signed_in && !mine) toast("You're signed out of TrueAI. Sign in again when you need your pass or a free mock interview.");
  });
  // Refresh the hours chip whenever the screen changes hands or a live session ends.
  hours.subscribe(() => paintChips(ctx));
  ctx.mock.subscribe(() => paintChips(ctx));
  bridge.on("live.ended", () => void ctx.refreshHours());
  bridge.on("live.tick", (d) => hours.update((h) => (h.usage ? { ...h, usage: { ...h.usage, hours_left: d.hours_left ?? h.usage.hours_left } } : h)));
  try {
    prefs.set((await bridge.request("settings.get")).preferences);
  } catch { /* defaults are fine until Settings loads */ }

  // The free mock, the pass and live sessions need an account: signed out, these go to sign-in first and come back.
  const needsSignIn = (screen: Screen): Screen => (root, params, query) => {
    if (auth.get().signed_in) return screen(root, params, query);
    const { path, query: q } = parseHash(location.hash);
    const here = q.toString() ? `${path}?${q.toString()}` : path;
    location.replace(`#/signin?next=${encodeURIComponent(here)}`);
  };
  const routes: Route[] = [
    { pattern: "signin", title: "Sign in", screen: signin(ctx) },
    { pattern: "checkout", title: "Buy a pass", screen: needsSignIn(checkout(ctx)) },
    { pattern: "pass", title: "Your pass", screen: pass(ctx) },
    { pattern: "profile", title: "Your profile", screen: profile(ctx) },
    { pattern: "projects", title: "Your projects", screen: projects(ctx) },
    { pattern: "projects/:id", title: "Project", screen: projects(ctx) },
    { pattern: "views", title: "Your opinions", screen: views(ctx) },
    { pattern: "home", title: "Home", screen: home(ctx) },
    { pattern: "consent", title: "Before you go live", screen: needsSignIn(consent(ctx)) },
    { pattern: "live", title: "Live session", screen: live(ctx) },
    { pattern: "debrief/:id", title: "Debrief", screen: debrief(ctx) },
    { pattern: "sessions", title: "Past sessions", screen: sessions(ctx) },
    { pattern: "settings", title: "Settings", screen: settings(ctx) },
    { pattern: "mock/setup", title: "Mock interview", screen: needsSignIn(mockSetup(ctx)) },
    { pattern: "mock/run", title: "Mock interview", screen: mockRun(ctx) },
  ];
  let start = "pass";
  try { start = (await bridge.request("home.get")).has_profile ? "home" : "pass"; } catch { /* the Home screen explains it */ }
  if (!location.hash || location.hash === "#") location.replace(`#/${start}`);
  // A running live session keeps the live panel on screen (it is listening and counting hours) until End.
  const mayLeave = (from: string, to: string) =>
    !(from === "live" && !to.startsWith("debrief/") && ["listening", "paused"].includes(ctx.live.get().phase));
  new Router(app, routes, start, (m) => { announcer.textContent = ""; setTimeout(() => (announcer.textContent = m), 30); }, mayLeave).start();
  document.getElementById("skip")?.addEventListener("click", (e) => {
    e.preventDefault();
    document.getElementById("main")?.focus();
  });
}

void boot();
