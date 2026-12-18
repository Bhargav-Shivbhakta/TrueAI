import type { Ctx, HoursState } from "../ctx";
import { hoursLeftLabel } from "../lib/format";
import { type Raw, html } from "../lib/html";

/** The hours chip: shown only with an active pass, or during the free mock interview; otherwise nothing. */
export function chipLabel(h: HoursState, freeMockRunning = false): string {
  if (h.usage?.has_pass) return hoursLeftLabel(h.usage.hours_left);
  return freeMockRunning ? "Free mock interview" : "";
}

const chipButton = (label: string): Raw =>
  html`<button type="button" class="chip-btn" data-open-hours aria-haspopup="dialog">${label}</button>`;

export function hoursChip(h: HoursState, freeMockRunning = false): Raw {
  const label = chipLabel(h, freeMockRunning);
  return html`<span data-hours-chip>${label ? chipButton(label) : ""}</span>`;
}

const freeMock = (ctx: Ctx): boolean => ctx.mock.get().phase === "running" && ctx.mock.get().free;

/** Repaint every chip on the page after the hours or the mock interview change. */
export function paintChips(ctx: Ctx): void {
  document.querySelectorAll<HTMLElement>("[data-hours-chip]").forEach((slot) => {
    const label = chipLabel(ctx.hours.get(), freeMock(ctx));
    const btn = slot.querySelector("button");
    if (!label) slot.replaceChildren();
    else if (btn) btn.textContent = label;
    else slot.innerHTML = chipButton(label).value;
  });
}

export function topbar(ctx: Ctx, opts: { step?: { n: number; label: string; pct: number }; back?: boolean } = {}): Raw {
  const h = ctx.hours.get();
  const right = opts.step
    ? html`<div class="step"><span>Step ${opts.step.n} of 5: ${opts.step.label}</span><span class="bar" aria-hidden="true"><i style="width:${opts.step.pct}%"></i></span></div>`
    : opts.back
      ? html`<a href="#/home" class="small" style="font-weight:600">Back to home</a>`
      : "";
  return html`<header class="top"><a class="mark" href="#/home">TrueAI</a><div class="top-right">${hoursChip(h, freeMock(ctx))}${right}</div></header>`;
}

export function pageShell(ctx: Ctx, body: Raw, opts: Parameters<typeof topbar>[1] = {}, wrapStyle = ""): Raw {
  return html`<div class="page"><div class="wrap" style="${wrapStyle}">${topbar(ctx, opts)}<main id="main">${body}</main></div></div>`;
}

export type NavKey = "home" | "profile" | "projects" | "sessions" | "settings";
const NAV: Array<[NavKey, string, string]> = [
  ["home", "Home", "#/home"],
  ["profile", "Profile", "#/profile"],
  ["projects", "Projects", "#/projects"],
  ["sessions", "Past sessions", "#/sessions"],
  ["settings", "Settings", "#/settings"],
];

/** Shown in the left rail when nobody is signed in. */
const signInLink = (ctx: Ctx): Raw =>
  ctx.auth.get().signed_in ? html`` : html`<a href="#/signin?next=home" style="font-weight:600">Sign in</a>`;

/** The signed-in layout from the Home screen: a left rail and the page. */
export function appShell(ctx: Ctx, active: NavKey, body: Raw, account: string | Raw = ""): Raw {
  const links = NAV.map(([k, label, href]) => html`<a href="${href}" ${k === active ? html`aria-current="page"` : ""}>${label}</a>`);
  return html`<div class="shell">
  <aside class="rail">
    <div><a class="mark" href="#/home">TrueAI</a>
      <nav class="nav" aria-label="Main" style="margin-top:36px">${links}</nav>
      <div style="margin-top:18px">${hoursChip(ctx.hours.get(), freeMock(ctx))}</div></div>
    <div class="small muted rail-account">${account || signInLink(ctx)}</div>
  </aside>
  <main id="main" class="shell-main">${body}</main>
</div>`;
}

export function loading(label = "Loading"): Raw {
  return html`<div class="state" role="status"><span class="spinner" aria-hidden="true"></span><p class="muted">${label}…</p></div>`;
}

export function problem(title: string, message: string, actions: Raw = html``): Raw {
  return html`<div class="state" role="alert"><h1 style="font-size:28px">${title}</h1><p class="lede">${message}</p><div class="actions">${actions}</div></div>`;
}

export function empty(title: string, message: string, actions: Raw = html``): Raw {
  return html`<div class="state empty"><h2>${title}</h2><p class="lede" style="font-size:18px">${message}</p><div class="actions">${actions}</div></div>`;
}
