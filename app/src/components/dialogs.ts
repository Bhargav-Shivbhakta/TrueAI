import type { Ctx } from "../ctx";
import { hours as fmtHours, money, dateLabel } from "../lib/format";
import { $, esc, html } from "../lib/html";

/** Hours left and the refund formula, one click from every screen. */
export function hoursDialogBody(ctx: Ctx) {
  const { usage, refund, error } = ctx.hours.get();
  if (!usage) {
    return html`<h2 id="hours-h">Hours and refunds</h2>
      <p>${error || "We couldn't load your hours just now."}</p>
      <p class="small muted">Your hours are safe. They are counted by TrueAI, not by this computer.</p>`;
  }
  if (!usage.has_pass || !refund) {
    return html`<h2 id="hours-h">Hours and refunds</h2>
      <p>You don't have a pass yet. Your free ${ctx.hello.free_minutes}-minute mock interview doesn't need one.</p>
      <h3 style="margin:22px 0 4px;font-size:16px">How refunds work</h3>
      <p class="serif" style="margin:0;font-size:17px">A pass is $250 once, for up to 50 hours over three weeks. Stop early and you get back what you paid minus the AI cost of the time you used. Never below $0, never more than you paid.</p>
      ${ctx.mock.get().phase === "running" ? "" : html`<p style="margin:16px 0 0"><a href="#/pass" data-close>See the pass</a></p>`}`;
  }
  const pct = usage.hours_total ? Math.round((usage.hours_left / usage.hours_total) * 100) : 0;
  return html`<h2 id="hours-h">Hours and refunds</h2>
    <div style="font-size:30px;font-weight:600;letter-spacing:-0.02em;margin-top:8px">${fmtHours(usage.hours_left)} <span class="small muted" style="font-weight:400">of ${usage.hours_total}</span></div>
    <div class="bar" aria-hidden="true" style="width:100%;margin-top:10px"><i style="width:${pct}%"></i></div>
    <p class="small muted" style="margin:8px 0 0">${usage.pass_ends ? `Pass ends ${dateLabel(usage.pass_ends)}.` : "No active pass."} Live sessions and mock interviews both use these hours. The free mock interview doesn't.</p>
    <h3 style="margin:22px 0 4px;font-size:16px">How refunds work</h3>
    <p class="serif" style="margin:0;font-size:17px">${refund.formula}</p>
    <dl class="facts"><dt>You paid</dt><dd>${money(refund.paid_usd)}</dd>
      <dt>Hours used</dt><dd>${fmtHours(usage.hours_used)}</dd>
      <dt>AI cost of that time</dt><dd>${money(refund.ai_cost_usd)}</dd>
      <dt>Refund if you stopped now</dt><dd><strong>${money(refund.refund_usd)}</strong></dd></dl>`;
}

export function mountHoursDialog(ctx: Ctx): () => void {
  const dlg = document.createElement("dialog");
  dlg.className = "dlg";
  dlg.setAttribute("aria-labelledby", "hours-h");
  dlg.innerHTML = `<div class="dlg-body"></div><div class="dlg-actions"><button type="button" class="btn" data-close>Close</button></div>`;
  document.body.appendChild(dlg);
  const open = () => {
    $(dlg, ".dlg-body").innerHTML = hoursDialogBody(ctx).value;
    if (!dlg.open) dlg.showModal();
    void ctx.refreshHours().then(() => {
      if (dlg.open) $(dlg, ".dlg-body").innerHTML = hoursDialogBody(ctx).value;
    });
  };
  const onClick = (e: MouseEvent) => {
    const t = e.target as HTMLElement;
    if (t.closest("[data-open-hours]")) open();
    else if (t.closest("[data-close]")) dlg.close();
    else if (t === dlg) dlg.close(); // a click on the backdrop
  };
  document.addEventListener("click", onClick);
  (ctx as { openHours: () => void }).openHours = open;
  return () => {
    document.removeEventListener("click", onClick);
    dlg.remove();
  };
}

/** A small confirm box that returns the answer, with focus on the safe choice. */
export function confirmDialog(opts: { title: string; message: string; confirm: string; danger?: boolean }): Promise<boolean> {
  return new Promise((resolve) => {
    const dlg = document.createElement("dialog");
    dlg.className = "dlg";
    dlg.setAttribute("aria-labelledby", "confirm-h");
    dlg.innerHTML = `<div class="dlg-body"><h2 id="confirm-h">${esc(opts.title)}</h2><p>${esc(opts.message)}</p></div>
      <div class="dlg-actions"><button type="button" class="btn" data-no autofocus>Cancel</button>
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
      else if (t.closest("[data-no]") || t === dlg) done(false);
    });
    dlg.addEventListener("cancel", (e) => {
      e.preventDefault();
      done(false);
    });
    dlg.showModal();
  });
}
