import type { Ctx, Refund } from "../ctx";
import { failureOf } from "../lib/auth";
import { hours as fmtHours, money, dateLabel } from "../lib/format";
import { $, esc, html, type Raw } from "../lib/html";
import { type RefundResult, type RefundState, initialRefund, reduceRefund } from "../state/refund";

const KIND = { live: "Live sessions", mock: "Mock interviews" } as const;
const hoursWord = (h: number) => `${fmtHours(h)} ${fmtHours(h) === "1.0" ? "hour" : "hours"}`;

/** In plain words: for each kind of use, the hours, what the app reported and what the refund counts. */
function breakdownList(lines: NonNullable<Refund["breakdown"]>) {
  if (!lines.length) return html``;
  return html`<h3 style="margin:18px 0 4px;font-size:16px">How the AI cost was counted</h3>
    <ul class="breakdown">${lines.map((l) => html`<li><strong>${KIND[l.kind]}</strong>: ${hoursWord(l.hours)}. ${l.floor_applied
      ? `Your app reported ${money(l.reported_usd)}; the refund counts ${money(l.counted_usd)}, because it counts at least ${money(l.floor_usd_per_hour)} for each hour.`
      : `AI cost ${money(l.counted_usd)}.`}</li>`)}</ul>`;
}

/** When a refund can be asked for, and whether the amount can still change. */
function windowNote(r: Refund) {
  const until = r.open_until ? dateLabel(r.open_until) : "";
  const open = r.pass_open !== false;
  const line = until ? (open ? `You can ask for a refund until ${until}.` : `Your pass has ended. You can ask for a refund until ${until}.`) : "";
  const final = r.final ? " The amount is final: no more time can be added." : "";
  return line || final ? html`<p class="small" style="margin:12px 0 0" id="refund-window">${line}${final}</p>` : html``;
}

/** What a refund would be, with its breakdown: what you paid, the AI cost of the time used, what comes back. */
function quoteFacts(ctx: Ctx) {
  const { usage, refund } = ctx.hours.get();
  if (!refund) return html``;
  return html`${breakdownList(refund.breakdown ?? [])}<dl class="facts"><dt>You paid</dt><dd>${money(refund.paid_usd)}</dd>
      ${usage?.has_pass ? html`<dt>Hours used</dt><dd>${fmtHours(usage.hours_used)}</dd>` : ""}
      <dt>AI cost counted</dt><dd>${money(refund.ai_cost_usd)}</dd>
      <dt>${usage?.has_pass ? "Refund if you stopped now" : "Refund"}</dt><dd><strong>${money(refund.refund_usd)}</strong></dd></dl>${windowNote(refund)}`;
}

/** Hours left and the refund formula, one click from every screen. `ask`: how the refund request is offered
 * ("button" inside the dialog, "link" on the Settings page, which opens the dialog). */
export function hoursDialogBody(ctx: Ctx, ask: "button" | "link" = "link") {
  const { usage, refund, error } = ctx.hours.get();
  if (!usage) {
    return html`<h2 id="hours-h">Hours and refunds</h2>
      <p>${error || "We couldn't load your hours just now."}</p>
      <p class="small muted">Your hours are safe. They are counted by TrueAI, not by this computer.</p>`;
  }
  const request = !refund ? html`` : refund.refund_usd > 0
    ? (ask === "button"
      ? html`<p style="margin:18px 0 0"><button type="button" class="btn danger" data-refund-ask>Request a refund of ${money(refund.refund_usd)}</button></p>`
      : html`<p style="margin:14px 0 0"><button type="button" class="il linkbtn" data-open-hours>Request a refund of ${money(refund.refund_usd)}</button></p>`)
    : html`<p class="small muted" style="margin:14px 0 0">There's nothing to refund: the AI cost of the time you used is as much as you paid.</p>`;
  if (!usage.has_pass && !refund) {
    return html`<h2 id="hours-h">Hours and refunds</h2>
      <p>You don't have a pass yet. Your free ${ctx.hello.free_minutes}-minute mock interview doesn't need one.</p>
      <h3 style="margin:22px 0 4px;font-size:16px">How refunds work</h3>
      <p class="serif" style="margin:0;font-size:17px">A pass is $250 once, for up to 50 hours over three weeks. Stop early and you get back what you paid minus the AI cost of the time you used. Never below $0, never more than you paid.</p>
      ${ctx.mock.get().phase === "running" ? "" : html`<p style="margin:16px 0 0"><a href="#/pass" data-close>See the pass</a></p>`}`;
  }
  if (!usage.has_pass && refund) {
    // The pass has ended but a refund is still open: say so and show it.
    return html`<h2 id="hours-h">Hours and refunds</h2>
      <p>Your pass has ended. You can still ask for a refund.</p>
      <h3 style="margin:22px 0 4px;font-size:16px">How refunds work</h3>
      <p class="serif" style="margin:0;font-size:17px">${refund.formula}</p>${quoteFacts(ctx)}${request}`;
  }
  const pct = usage.hours_total ? Math.round((usage.hours_left / usage.hours_total) * 100) : 0;
  return html`<h2 id="hours-h">Hours and refunds</h2>
    <div style="font-size:30px;font-weight:600;letter-spacing:-0.02em;margin-top:8px">${fmtHours(usage.hours_left)} <span class="small muted" style="font-weight:400">of ${usage.hours_total}</span></div>
    <div class="bar" aria-hidden="true" style="width:100%;margin-top:10px"><i style="width:${pct}%"></i></div>
    <p class="small muted" style="margin:8px 0 0">${usage.pass_ends ? `Pass ends ${dateLabel(usage.pass_ends)}.` : "No active pass."} Live sessions and mock interviews both use these hours. The free mock interview doesn't.</p>
    <h3 style="margin:22px 0 4px;font-size:16px">How refunds work</h3>
    <p class="serif" style="margin:0;font-size:17px">${refund ? refund.formula : ""}</p>
    ${quoteFacts(ctx)}${request}`;
}

/** The refund steps shown in the dialog after "Request a refund": confirm, wait, result. */
export function refundStepBody(r: RefundState): { body: Raw; actions: Raw } {
  const q = r.quote;
  const amount = money(q?.refund_usd ?? 0);
  switch (r.phase) {
    case "confirm":
      return {
        body: html`<h2 id="hours-h">Refund ${amount}?</h2>
          <p>Your pass ends now. The hours you haven't used can't be used afterwards, and this can't be undone.</p>
          ${q ? html`<dl class="facts"><dt>You paid</dt><dd>${money(q.paid_usd)}</dd><dt>AI cost counted</dt><dd>${money(q.ai_cost_usd)}</dd><dt>You get back</dt><dd><strong>${amount}</strong></dd></dl>` : ""}`,
        actions: html`<button type="button" class="btn" data-refund-cancel data-autofocus>Keep my pass</button><button type="button" class="btn danger" data-refund-confirm>Yes, refund ${amount}</button>`,
      };
    case "requesting":
      return {
        body: html`<h2 id="hours-h">Refunding ${amount}…</h2><div class="state" role="status" style="margin:16px auto"><span class="spinner" aria-hidden="true"></span><p class="muted">Asking Stripe to send it back. This takes a few seconds.</p></div>`,
        // Where "Yes, refund" was, a disabled button: a double click can't land on Close and hide the result.
        actions: html`<button type="button" class="btn" data-close>Close</button><button type="button" class="btn danger" disabled aria-disabled="true">Refunding…</button>`,
      };
    case "done": {
      const x = r.result as RefundResult;
      return {
        body: html`<h2 id="hours-h">${x.refund_usd > 0 ? `Refunded ${money(x.refund_usd)}` : "Your pass has ended"}</h2>
          <p>${x.refund_usd > 0 ? "It goes back to the card you paid with. Your bank may take a few days to show it." : "The AI cost of the time you used was as much as you paid, so there was nothing to send back."} Your pass has ended.</p>
          <dl class="facts"><dt>You paid</dt><dd>${money(x.paid_usd)}</dd><dt>AI cost counted</dt><dd>${money(x.ai_cost_usd)}</dd><dt>Refunded</dt><dd><strong>${money(x.refund_usd)}</strong></dd></dl>`,
        actions: html`<a class="btn" href="#/pass" data-close>See the pass</a><button type="button" class="btn go" data-close>Close</button>`,
      };
    }
    case "failed":
      return {
        body: html`<h2 id="hours-h">The refund didn't go through</h2><p role="alert" class="err">${r.message}</p>`,
        actions: html`<button type="button" class="btn" data-close>Close</button><button type="button" class="btn go" data-refund-cancel>Back</button>`,
      };
    default:
      return { body: html``, actions: html`<button type="button" class="btn" data-close>Close</button>` };
  }
}

export function mountHoursDialog(ctx: Ctx): () => void {
  const dlg = document.createElement("dialog");
  dlg.className = "dlg";
  dlg.setAttribute("aria-labelledby", "hours-h");
  dlg.innerHTML = `<div class="dlg-body"></div><div class="dlg-actions"></div>`;
  document.body.appendChild(dlg);
  let refund: RefundState | null = null; // set while the refund steps are showing
  const close = `<button type="button" class="btn" data-close>Close</button>`;
  const draw = () => {
    if (refund && refund.phase !== "quote") {
      const step = refundStepBody(refund);
      $(dlg, ".dlg-body").innerHTML = step.body.value;
      $(dlg, ".dlg-actions").innerHTML = step.actions.value;
    } else {
      $(dlg, ".dlg-body").innerHTML = hoursDialogBody(ctx, "button").value;
      $(dlg, ".dlg-actions").innerHTML = close;
    }
  };
  const open = () => {
    if (!refund || refund.phase === "done" || refund.phase === "failed") refund = null;
    draw();
    if (!dlg.open) dlg.showModal();
    void ctx.refreshHours().then(() => {
      if (!dlg.open || (refund && refund.phase !== "quote")) return;
      // The fresh hours redraw the dialog: keep the keyboard on the same control (or the heading), not the page.
      const was = dlg.contains(document.activeElement) ? document.activeElement : null;
      const key = was?.hasAttribute("data-refund-ask") ? "[data-refund-ask]" : was?.hasAttribute("data-close") ? ".dlg-actions [data-close]" : "";
      draw();
      const back = (key && dlg.querySelector<HTMLElement>(key)) || (was ? dlg.querySelector<HTMLElement>("#hours-h") : null);
      if (back && !back.matches("button, a")) back.setAttribute("tabindex", "-1");
      back?.focus();
    });
  };
  const step = (a: Parameters<typeof reduceRefund>[1]) => {
    refund = reduceRefund(refund ?? initialRefund(ctx.hours.get().refund), a);
    draw();
    // Each step is new content: put the keyboard on its safe choice, or on its heading, never on the page behind.
    const target = dlg.querySelector<HTMLElement>("[data-autofocus]") ?? dlg.querySelector<HTMLElement>("#hours-h");
    if (target && !target.hasAttribute("data-autofocus")) target.setAttribute("tabindex", "-1");
    showFromTop(dlg, target);
  };
  async function request(): Promise<void> {
    if (refund?.phase !== "confirm") return; // once only: a second press while it is on its way does nothing
    step({ type: "confirm" }); // confirm -> requesting
    try {
      const r = await ctx.bridge.request<RefundResult>("refund.request", {}, 60_000);
      step({ type: "done", result: r });
      void ctx.refreshHours();
    } catch (e) {
      step({ type: "failed", message: failureOf(e).message });
    }
  }
  const onClick = (e: MouseEvent) => {
    const t = e.target as HTMLElement;
    if (t.closest("[data-open-hours]")) open();
    else if (t.closest("[data-refund-ask]")) {
      refund = initialRefund(ctx.hours.get().refund);
      step({ type: "ask" });
    } else if (t.closest("[data-refund-cancel]")) {
      step({ type: "cancel" });
      dlg.querySelector<HTMLElement>("[data-refund-ask]")?.focus();
    }
    else if (t.closest("[data-refund-confirm]")) void request();
    else if (t.closest("[data-close]")) dlg.close();
    else if (t === dlg) dlg.close(); // a click on the backdrop
  };
  // Escape on the confirm step is "Keep my pass": back to the hours, with the dialog still open.
  dlg.addEventListener("cancel", (e) => {
    if (refund?.phase !== "confirm") return;
    e.preventDefault();
    step({ type: "cancel" });
    dlg.querySelector<HTMLElement>("[data-refund-ask]")?.focus();
  });
  document.addEventListener("click", onClick);
  (ctx as { openHours: () => void }).openHours = open;
  return () => {
    document.removeEventListener("click", onClick);
    dlg.remove();
  };
}

/** The privacy text, in the backend's own words, from any `[data-privacy]` link or button. */
export function mountPrivacyDialog(ctx: Ctx): () => void {
  const dlg = document.createElement("dialog");
  dlg.className = "dlg";
  dlg.setAttribute("aria-labelledby", "privacy-h");
  dlg.innerHTML = `<div class="dlg-body"></div><div class="dlg-actions"><button type="button" class="btn" data-close-privacy>Close</button></div>`;
  document.body.appendChild(dlg);
  const body = $(dlg, ".dlg-body");
  const show = async () => {
    body.innerHTML = `<h2 id="privacy-h">Your privacy</h2><div class="state" role="status" style="margin:12px auto"><span class="spinner" aria-hidden="true"></span><p class="muted">Loading…</p></div>`;
    if (!dlg.open) dlg.showModal();
    try {
      const r = await ctx.bridge.request<{ text: string }>("privacy.get");
      body.innerHTML = html`<h2 id="privacy-h">Your privacy</h2><div class="terms serif" role="region" aria-labelledby="privacy-h" tabindex="0">${r.text.split(/\n\s*\n/).filter(Boolean).map((p) => html`<p>${p}</p>`)}</div>`.value;
    } catch (e) {
      body.innerHTML = html`<h2 id="privacy-h">Your privacy</h2><p class="err" role="alert">${(e as Error).message}</p>`.value;
    }
  };
  const onClick = (e: MouseEvent) => {
    const t = e.target as HTMLElement;
    if (t.closest("[data-privacy]")) void show();
    else if (t.closest("[data-close-privacy]") || t === dlg) dlg.close();
  };
  document.addEventListener("click", onClick);
  return () => {
    document.removeEventListener("click", onClick);
    dlg.remove();
  };
}

/** A small confirm box that returns the answer, with focus on the safe choice. */
export function confirmDialog(opts: { title: string; message?: string; body?: Raw; confirm: string; cancel?: string; danger?: boolean }): Promise<boolean> {
  return new Promise((resolve) => {
    const dlg = document.createElement("dialog");
    dlg.className = "dlg";
    dlg.setAttribute("aria-labelledby", "confirm-h");
    dlg.setAttribute("aria-describedby", "confirm-body");
    dlg.innerHTML = `<div class="dlg-body"><h2 id="confirm-h">${esc(opts.title)}</h2><div id="confirm-body">${opts.body ? opts.body.value : `<p>${esc(opts.message ?? "")}</p>`}</div></div>
      <div class="dlg-actions"><button type="button" class="btn" data-no>${esc(opts.cancel ?? "Cancel")}</button>
      <button type="button" class="btn ${opts.danger ? "danger" : "go"}" data-yes>${esc(opts.confirm)}</button></div>`;
    document.body.appendChild(dlg);
    const done = (v: boolean) => {
      dlg.close();
      dlg.remove();
      resolve(v);
    };
    dlg.addEventListener("click", (e) => {
      const t = e.target as HTMLElement;
      if (t.closest("[data-yes]")) done(true);
      else if (t.closest("[data-close-confirm]")) done(false); // a link inside it that leads elsewhere (the refund)
      else if (t.closest("[data-no]") || t === dlg) done(false);
    });
    dlg.addEventListener("cancel", (e) => {
      e.preventDefault();
      done(false);
    });
    dlg.showModal();
    showFromTop(dlg, dlg.querySelector<HTMLElement>("[data-no]"));
  });
}

/** Focus the safe choice without scrolling to it: in a small window or at 200% text the dialog scrolls, and the
 * title and any warning (giving up a refund) must be what the person sees first, not the buttons at the bottom. */
export function showFromTop(dlg: HTMLDialogElement, focus: HTMLElement | null): void {
  focus?.focus({ preventScroll: true });
  dlg.scrollTop = 0;
}
