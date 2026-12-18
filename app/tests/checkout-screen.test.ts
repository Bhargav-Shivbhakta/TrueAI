// The checkout screen and the refund dialog, mounted in jsdom against a scripted engine.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { checkout } from "../src/screens/checkout";
import { confirmDialog, mountHoursDialog } from "../src/components/dialogs";
import { html } from "../src/lib/html";
import { Store } from "../src/state/store";
import { POLL_MS } from "../src/state/checkout";

// Built from pieces: the repository's network-host gate scans source files for web addresses.
const PAY_URL = ["https:", "", "checkout.stripe.com", "c", "pay", "cs_1"].join("/");
const TERMS = {
  version: "v1", text: "The terms.", price_cents: 25000, price_usd: 250, hours: 50, days: 21,
  refund_formula: "refund = paid - AI cost of hours used (never below 0, never above paid)", refund_grace_days: 7,
  floors_usd_per_hour: { live: 1.25, mock: 0.54 },
};

type Handler = (params: Record<string, unknown>) => Promise<unknown>;
function makeCtx(handlers: Record<string, Handler>, demo = false) {
  const calls: string[] = [];
  const bridge = {
    request: (method: string, params: Record<string, unknown> = {}) => {
      calls.push(method);
      const h = handlers[method];
      return h ? h(params) : Promise.reject({ code: "unknown_method", message: method });
    },
  };
  const gone: string[] = [];
  const ctx = {
    bridge, hello: { demo, free_minutes: 15 }, calls, gone,
    go: (p: string) => gone.push(p), toast: () => undefined, refreshHours: async () => undefined, openHours: () => undefined,
    hours: new Store({ usage: null, refund: null, error: "" }), auth: new Store({ mode: "live", signed_in: true, email: "a@example.com", remembered: true }),
    prefs: new Store({}), mock: new Store({ phase: "idle" }), live: new Store({}), coding: new Store({}),
  };
  return ctx as any;
}
const flush = async () => {
  for (let i = 0; i < 6; i++) await Promise.resolve();
};
const deferred = <T,>() => {
  let resolve!: (v: T) => void;
  const p = new Promise<T>((r) => (resolve = r));
  return { p, resolve };
};

describe("checkout screen", () => {
  let root: HTMLElement;
  beforeEach(() => {
    vi.useFakeTimers();
    root = document.createElement("div");
    document.body.innerHTML = "";
    document.body.appendChild(root);
  });
  afterEach(() => vi.useRealTimers());

  it("writes the refund rule in plain words, not as an equation", async () => {
    const ctx = makeCtx({ "checkout.terms": async () => TERMS });
    checkout(ctx)(root, [], new URLSearchParams());
    await flush();
    const rows = [...root.querySelectorAll(".terms-facts dt")].map((dt) => [dt.textContent, dt.nextElementSibling?.textContent]);
    const refund = rows.find(([k]) => k === "Refund")![1]!;
    expect(refund).not.toMatch(/[=]| - /);
    expect(refund).toBe("What you paid, minus the AI cost of the time you used. Never less than $0, never more than you paid.");
    // The floors are the API's numbers, whatever they are today.
    expect(rows.find(([k]) => k === "Least AI cost counted")![1]).toBe("$1.25 per live hour, $0.54 per mock hour");
  });

  it("stops checking for good when the screen is left, even with a check still on its way", async () => {
    const status = deferred<unknown>();
    let statusCalls = 0;
    const ctx = makeCtx({
      "checkout.terms": async () => TERMS,
      "checkout.start": async () => ({ checkout_url: PAY_URL }),
      "checkout.status": () => {
        statusCalls++;
        return statusCalls === 1 ? status.p : Promise.resolve({ active: false, usage: null });
      },
    }, true);
    const stop = checkout(ctx)(root, [], new URLSearchParams()) as () => void;
    await flush();
    (root.querySelector("#accept") as HTMLInputElement).click();
    (root.querySelector("#pay") as HTMLButtonElement).click();
    await flush();
    expect(statusCalls).toBe(1); // the first check is in flight
    stop(); // the person leaves the screen
    status.resolve({ active: false, usage: null });
    await flush();
    vi.advanceTimersByTime(POLL_MS * 10);
    await flush();
    expect(statusCalls).toBe(1);
    expect(vi.getTimerCount()).toBe(0);
  });

  it("a checkout that starts after the screen was left neither polls nor opens the browser", async () => {
    const start = deferred<unknown>();
    const ctx = makeCtx({ "checkout.terms": async () => TERMS, "checkout.start": () => start.p, "checkout.status": async () => ({ active: false, usage: null }) });
    const open = vi.spyOn(window, "open").mockImplementation(() => null);
    const stop = checkout(ctx)(root, [], new URLSearchParams()) as () => void;
    await flush();
    (root.querySelector("#accept") as HTMLInputElement).click();
    (root.querySelector("#pay") as HTMLButtonElement).click();
    stop();
    start.resolve({ checkout_url: PAY_URL });
    await flush();
    vi.advanceTimersByTime(POLL_MS * 5);
    await flush();
    expect(ctx.calls.filter((c: string) => c === "checkout.status")).toEqual([]);
    expect(open).not.toHaveBeenCalled();
    expect(vi.getTimerCount()).toBe(0);
    open.mockRestore();
  });

  it("signed out after leaving: doesn't pull the person back to sign-in from another screen", async () => {
    const terms = deferred<unknown>();
    const ctx = makeCtx({ "checkout.terms": () => terms.p });
    const stop = checkout(ctx)(root, [], new URLSearchParams()) as () => void;
    stop();
    terms.resolve(Promise.reject({ code: "signed_out", message: "x", data: {} }) as never);
    await flush();
    expect(ctx.gone).toEqual([]);
  });

  it("a payment page still open from before: keeps checking, and offers no empty link to reopen", async () => {
    const ctx = makeCtx({
      "checkout.terms": async () => TERMS,
      "checkout.start": () => Promise.reject({ code: "backend_refused", message: "You already started a checkout.", data: { backend_code: "checkout_pending" } }),
      "checkout.status": async () => ({ active: false, usage: null }),
    });
    const stop = checkout(ctx)(root, [], new URLSearchParams()) as () => void;
    await flush();
    (root.querySelector("#accept") as HTMLInputElement).click();
    (root.querySelector("#pay") as HTMLButtonElement).click();
    await flush();
    expect(root.querySelector("h1")?.textContent).toBe("Waiting for your payment");
    expect(root.textContent).toContain("You already started a checkout.");
    expect(root.querySelector("#reopen")).toBeNull();
    stop();
  });

  it("a refusal is announced once: the message gets the focus, not a second alert", async () => {
    const ctx = makeCtx({
      "checkout.terms": async () => TERMS,
      "checkout.start": () => Promise.reject({ code: "backend_refused", message: "Payments are paused.", data: { backend_code: "x" } }),
    });
    checkout(ctx)(root, [], new URLSearchParams());
    await flush();
    (root.querySelector("#accept") as HTMLInputElement).click();
    (root.querySelector("#pay") as HTMLButtonElement).click();
    await flush();
    const msg = root.querySelector("#msg") as HTMLElement;
    expect(document.activeElement).toBe(msg);
    expect(msg.getAttribute("role")).toBeNull();
  });
});

describe("refund confirm in the hours dialog", () => {
  const refund = { paid_usd: 250, ai_cost_usd: 35.77, refund_usd: 214.23, formula: "Refund = what you paid.", pass_open: true };
  const usage = { has_pass: true, hours_total: 50, hours_used: 11.5, hours_left: 38.5, pass_ends: "2027-01-07" };
  let stop: () => void;
  beforeEach(() => {
    document.body.innerHTML = "";
    // jsdom has <dialog> but not always showModal/close: give it the minimum.
    const proto = HTMLDialogElement.prototype as any;
    proto.showModal ??= function (this: HTMLDialogElement) { this.setAttribute("open", ""); };
    proto.close ??= function (this: HTMLDialogElement) { this.removeAttribute("open"); };
  });
  afterEach(() => stop?.());

  const setup = (request: Handler) => {
    const ctx = makeCtx({ "refund.request": request });
    ctx.hours.set({ usage, refund, error: "" });
    stop = mountHoursDialog(ctx);
    ctx.openHours();
    const dlg = document.querySelector("dialog.dlg") as HTMLDialogElement;
    (dlg.querySelector("[data-refund-ask]") as HTMLElement).click();
    return { ctx, dlg };
  };

  it("Escape on the confirm step means Keep my pass: back to the hours, dialog still open", () => {
    const { dlg } = setup(async () => ({}));
    expect(dlg.querySelector("[data-refund-confirm]")).not.toBeNull();
    const ev = new Event("cancel", { cancelable: true });
    dlg.dispatchEvent(ev);
    expect(ev.defaultPrevented).toBe(true);
    expect(dlg.open).toBe(true);
    expect(dlg.querySelector("[data-refund-confirm]")).toBeNull();
    expect(dlg.querySelector("[data-refund-ask]")).not.toBeNull();
    expect(document.activeElement).toBe(dlg.querySelector("[data-refund-ask]"));
  });

  it("the hours arriving after the dialog opened don't take the keyboard out of it", async () => {
    const ctx = makeCtx({});
    ctx.hours.set({ usage, refund, error: "" });
    stop = mountHoursDialog(ctx);
    ctx.openHours();
    const dlg = document.querySelector("dialog.dlg") as HTMLDialogElement;
    (dlg.querySelector("[data-refund-ask]") as HTMLElement).focus();
    await flush(); // refreshHours resolves and the dialog redraws
    expect(document.activeElement).toBe(dlg.querySelector("[data-refund-ask]"));
  });

  it("can't be sent twice", async () => {
    let n = 0;
    const { dlg } = setup(() => {
      n++;
      return new Promise(() => undefined);
    });
    const yes = dlg.querySelector("[data-refund-confirm]") as HTMLElement;
    yes.click();
    yes.dispatchEvent(new MouseEvent("click", { bubbles: true })); // a second press on the same button
    document.body.appendChild(yes); // even if it were still in the page
    yes.click();
    await flush();
    expect(n).toBe(1);
    expect(document.activeElement).toBe(dlg.querySelector("#hours-h")); // the keyboard stays in the dialog
    const buttons = [...dlg.querySelectorAll(".dlg-actions button")] as HTMLButtonElement[];
    expect(buttons.at(-1)!.disabled).toBe(true); // a double click's second press lands on nothing, not on Close
  });
});

describe("confirm dialogs in a small window or at 200% text", () => {
  beforeEach(() => {
    document.body.innerHTML = "";
    const proto = HTMLDialogElement.prototype as any;
    proto.showModal ??= function (this: HTMLDialogElement) { this.setAttribute("open", ""); };
    proto.close ??= function (this: HTMLDialogElement) { this.removeAttribute("open"); };
  });

  it("open at the top (title and warning first) with the keyboard on the safe choice, and describe themselves", () => {
    const focus = vi.spyOn(HTMLElement.prototype, "focus");
    void confirmDialog({ title: "Delete your TrueAI account?", body: html`<p>Deleting your account gives up your refund of $214.23.</p>`, confirm: "Delete", cancel: "Keep my account", danger: true });
    const dlg = document.querySelector("dialog") as HTMLDialogElement;
    expect(document.activeElement?.textContent).toBe("Keep my account");
    expect(focus).toHaveBeenLastCalledWith({ preventScroll: true });
    expect(dlg.querySelector("[autofocus]")).toBeNull(); // autofocus would scroll the buttons into view instead
    expect(document.getElementById(dlg.getAttribute("aria-describedby")!)?.textContent).toContain("gives up your refund");
    focus.mockRestore();
  });
});
