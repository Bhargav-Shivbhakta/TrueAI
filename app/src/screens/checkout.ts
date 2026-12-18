import type { Ctx } from "../ctx";
import { pageShell } from "../components/chrome";
import { failureOf } from "../lib/auth";
import { dateLabel, money } from "../lib/format";
import { $, esc, html, type Raw } from "../lib/html";
import type { Screen } from "../lib/router";
import { openCheckout } from "../tauri/platform";
import {
  POLL_MS, type CheckoutAction, type CheckoutState, type Terms, initialCheckout, isSlow, looksOffline, reduceCheckout,
} from "../state/checkout";

const STEP = { n: 1, label: "your pass", pct: 20 };
/** The refund rule in the same words as the rest of the page. The backend's `refund_formula` is an equation
 * ("refund = paid - ..."): fine for a log, not for the person paying. */
export const REFUND_IN_WORDS = "What you paid, minus the AI cost of the time you used. Never less than $0, never more than you paid.";
const hoursWord = (n: number) => `${Math.round(n * 10) / 10} ${Math.round(n * 10) / 10 === 1 ? "hour" : "hours"}`;

/** Terms, then Stripe's page in the browser, then a waiting screen until the pass is active. */
export const checkout = (ctx: Ctx): Screen => (root) => {
  let s: CheckoutState = initialCheckout();
  let poll: ReturnType<typeof setInterval> | undefined;
  let inFlight = false;
  let focus = "";
  let manual = ""; // what "Check again" found, for screen readers
  let lastChecked = "";
  let openProblem = "";
  let gone = false; // the person left the screen: answers that arrive later change nothing and start nothing
  const demo = ctx.hello.demo;

  root.innerHTML = pageShell(ctx, html`<div id="co"></div>`, { step: STEP }).value;
  const host = $(root, "#co");

  const dispatch = (a: CheckoutAction, focusAfter = ""): void => {
    if (gone) return;
    const before = viewKey();
    s = reduceCheckout(s, a);
    focus = focusAfter;
    if (s.phase === "waiting") startPolling();
    else stopPolling();
    // A quiet check (nothing new to say) must not redraw: that would drop the keyboard focus every 3 seconds.
    if (viewKey() !== before || focusAfter) paint();
    else patchLastChecked();
    if (s.phase === "loading" && s.messageKind !== "error") void loadTerms(); // first load, or the terms changed
    if (s.phase === "signed_out") ctx.go("signin?next=checkout");
    if (s.phase === "active") void ctx.refreshHours();
  };

  const viewKey = () => [s.phase, isSlow(s), looksOffline(s), s.message, s.messageKind, s.accepted, manual, openProblem].join("|");
  const patchLastChecked = () => {
    const el = host.querySelector("#last-checked");
    if (el) el.textContent = lastChecked ? `Last checked ${lastChecked}. ` : "";
  };

  async function loadTerms(): Promise<void> {
    try {
      const t = await ctx.bridge.request<Terms>("checkout.terms");
      if (gone) return;
      const note = s.messageKind === "info" ? s.message : "";
      s = reduceCheckout(s, { type: "terms_loaded", terms: t });
      if (note) s = { ...s, message: note, messageKind: "info" };
      focus = "h1";
      paint();
    } catch (e) {
      dispatch({ type: "terms_failed", failure: failureOf(e) });
    }
  }

  function startPolling(): void {
    if (poll || gone) return;
    void check(false);
    poll = setInterval(() => void check(false), POLL_MS);
  }
  function stopPolling(): void {
    clearInterval(poll);
    poll = undefined;
  }

  async function check(byHand: boolean): Promise<void> {
    if (inFlight || gone || s.phase !== "waiting") return;
    inFlight = true;
    if (byHand) {
      manual = "Checking…";
      focus = "#check";
      paint();
    }
    try {
      const r = await ctx.bridge.request<{ active: boolean; usage: CheckoutState["usage"] }>("checkout.status");
      lastChecked = new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit", second: "2-digit" });
      manual = byHand && !r.active ? "Checked just now: your payment hasn't arrived yet." : "";
      dispatch({ type: "poll_result", active: r.active, usage: r.usage }, r.active ? "h1" : byHand ? "#check" : "");
    } catch (e) {
      manual = byHand ? "We couldn't check just now." : "";
      dispatch({ type: "poll_failed", failure: failureOf(e) }, byHand ? "#check" : "");
    } finally {
      inFlight = false;
    }
  }

  async function pay(): Promise<void> {
    dispatch({ type: "pay" });
    if (s.phase !== "starting") return;
    try {
      const r = await ctx.bridge.request<{ checkout_url: string }>("checkout.start", { terms_version: s.terms!.version });
      openProblem = "";
      if (gone) return;
      dispatch({ type: "started", url: r.checkout_url }, "h1");
      if (!demo) await open(r.checkout_url);
    } catch (e) {
      dispatch({ type: "start_failed", failure: failureOf(e) }, "#msg");
    }
  }

  async function open(url: string): Promise<void> {
    const r = await openCheckout(url);
    if (gone) return;
    openProblem = r.ok ? "" : r.message;
    paint();
  }

  const note = (): Raw =>
    s.message ? html`<p id="msg" class="${s.messageKind === "error" ? "err" : "small"}" tabindex="-1" style="margin:14px 0 0">${s.message}</p>` : html``;

  function termsView(t: Terms): Raw {
    const paras = t.text.split(/\n\s*\n/).filter(Boolean);
    return html`<section style="max-width:720px;margin:8px auto 0">
  <h1>${hoursWord(t.hours)} over ${t.days / 7 === 3 ? "three weeks" : `${t.days} days`}, ${money(t.price_usd)}.</h1>
  <p class="lede">One payment. Nothing renews. Read the terms, then pay on Stripe's page.</p>
  <dl class="facts terms-facts">
    <dt>Price</dt><dd>${money(t.price_usd)}, once</dd>
    <dt>Time on the pass</dt><dd>up to ${hoursWord(t.hours)}</dd>
    <dt>How long it lasts</dt><dd>${t.days} days from payment</dd>
    <dt>Refund</dt><dd>${REFUND_IN_WORDS}</dd>
    ${t.refund_grace_days ? html`<dt>Refund window</dt><dd>While your pass is open and for ${t.refund_grace_days} ${t.refund_grace_days === 1 ? "day" : "days"} after it ends</dd>` : ""}
    ${t.floors_usd_per_hour?.live !== undefined && t.floors_usd_per_hour?.mock !== undefined ? html`<dt>Least AI cost counted</dt><dd>${money(t.floors_usd_per_hour.live)} per live hour, ${money(t.floors_usd_per_hour.mock)} per mock hour</dd>` : ""}
  </dl>
  <h2 id="terms-h" style="margin-top:28px">The terms</h2>
  <div class="terms serif" role="region" aria-labelledby="terms-h" tabindex="0">${paras.map((p) => html`<p>${p}</p>`)}</div>
  ${note()}
  <label class="agree" for="accept" style="margin-top:22px">
    <input type="checkbox" id="accept" ${s.accepted ? html`checked` : ""}>
    <span><span style="font-weight:600;display:block">I've read the terms</span>
    <span class="small muted">Including the refund formula above.</span></span>
  </label>
  <div class="pay-row">
    <button type="button" class="btn ${s.accepted ? "go" : "start"}" id="pay" ${s.accepted ? "" : html`disabled`} aria-describedby="pay-hint">Pay ${money(t.price_usd)} with Stripe</button>
    <span id="pay-hint" class="small muted" role="status">${s.accepted ? "Opens Stripe's secure page in your browser." : "Tick the box above to pay."}</span>
  </div>
  <p class="small muted" style="margin:18px 0 0">You pay on Stripe's page, not inside TrueAI. TrueAI never sees your card.</p>
  <p style="margin:14px 0 0"><a href="#/pass" class="small" style="font-weight:600">Back to the pass</a></p>
</section>`;
  }

  const link = (): Raw =>
    openProblem
      ? html`<div class="flag" role="alert" style="margin-top:18px;text-align:left"><strong>${openProblem}</strong>
        <label class="f" style="margin-top:10px;font-weight:600">Payment link<input type="text" readonly id="pay-link" value="${s.url}"></label></div>`
      : html``;

  function waitingView(): Raw {
    const slow = isSlow(s);
    const offline = looksOffline(s);
    return html`<div class="state wait" role="group" aria-labelledby="wait-h">
  <span class="spinner" aria-hidden="true"></span>
  <h1 id="wait-h" style="font-size:30px">Waiting for your payment</h1>
  ${demo
    ? html`<p class="demo-note small" role="note">Demo mode: no real payment page opens. The payment goes through by itself in a few seconds.</p>`
    : html`<p class="lede">Finish paying on the Stripe page that opened in your browser. This screen updates by itself.</p>`}
  ${s.messageKind === "info" && s.message ? html`<p class="small" id="msg" tabindex="-1">${s.message}</p>` : ""}
  ${offline ? html`<p class="err" role="alert" style="margin:0">${s.message} If you've already paid, your pass is safe; we'll find it when you're back online.</p>` : ""}
  ${slow && !offline ? html`<p class="small muted" style="margin:0">Still waiting. Payments can take a minute to show up. If you paid, you don't need to do anything else.</p>` : ""}
  <p class="small muted" style="margin:0"><span id="last-checked">${lastChecked ? `Last checked ${lastChecked}. ` : ""}</span>Checking every few seconds.</p>
  <p class="sr-only" role="status">${manual}</p>
  ${manual ? html`<p class="small" aria-hidden="true" style="margin:0">${manual}</p>` : ""}
  <div class="actions">
    <button type="button" class="btn go" id="check">Check again</button>
    <button type="button" class="btn" id="closed">I closed the payment page</button>
  </div>
  ${link()}
  ${demo || !s.url ? "" : html`<p style="margin:6px 0 0"><button type="button" class="linkbtn" id="reopen">Open the payment page again</button></p>`}
</div>`;
  }

  function closedView(): Raw {
    return html`<div class="state wait" role="group" aria-labelledby="closed-h">
  <h1 id="closed-h" style="font-size:30px">Your payment isn't finished</h1>
  <p class="lede">${s.message || "If you paid, it can take a moment to show up. If you didn't, you haven't been charged."}</p>
  ${s.message ? html`<p class="small muted" style="margin:0">If you paid, it can take a moment to show up.</p>` : ""}
  <div class="actions">
    <button type="button" class="btn go" id="check-closed">Check again</button>
    ${s.url && !demo ? html`<button type="button" class="btn" id="reopen">Open the payment page again</button>` : ""}
    <a class="btn" href="#/pass">Back to the pass</a>
  </div>
  ${link()}
</div>`;
  }

  function activeView(): Raw {
    const u = s.usage;
    const total = u ? hoursWord(u.hours_total) : "";
    const until = u?.pass_ends ? `, until ${dateLabel(u.pass_ends)}` : "";
    return html`<div class="state" role="group" aria-labelledby="active-h">
  <h1 id="active-h" style="font-size:34px">Your pass is active: ${total}${until}.</h1>
  <p class="lede">Next, add your resume and projects so TrueAI can answer from your own work.</p>
  <div class="actions"><a class="btn go" href="#/profile" id="continue" style="min-height:52px;padding:0 26px;font-size:16px">Continue to your profile</a></div>
</div>`;
  }

  function paint(): void {
    const had = host.contains(document.activeElement) ? (document.activeElement as HTMLElement).id : "";
    if (!focus && had) focus = `#${had}`; // a redraw keeps the keyboard where it was
    host.setAttribute("aria-busy", String(s.phase === "starting"));
    switch (s.phase) {
      case "loading":
        host.innerHTML = s.messageKind === "error"
          ? html`<div class="state" role="alert"><h1 style="font-size:28px">We couldn't load the terms</h1><p class="lede">${s.message}</p>
            <div class="actions"><button type="button" class="btn go" id="retry">Try again</button><a class="btn" href="#/pass">Back to the pass</a></div></div>`.value
          : `<div class="state" role="status"><span class="spinner" aria-hidden="true"></span><p class="muted">Loading the terms…</p></div>`;
        host.querySelector("#retry")?.addEventListener("click", () => {
          s = initialCheckout();
          paint();
          void loadTerms();
        });
        break;
      case "terms":
      case "starting":
        host.innerHTML = termsView(s.terms!).value;
        if (s.phase === "starting") {
          const b = $<HTMLButtonElement>(host, "#pay");
          b.disabled = true;
          b.textContent = "Opening Stripe…";
          $<HTMLInputElement>(host, "#accept").disabled = true;
        }
        $(host, "#accept").addEventListener("change", (e) => dispatch({ type: "accept", on: (e.target as HTMLInputElement).checked }, "#accept"));
        $(host, "#pay").addEventListener("click", () => void pay());
        break;
      case "waiting":
        host.innerHTML = waitingView().value;
        $(host, "#check").addEventListener("click", () => void check(true));
        $(host, "#closed").addEventListener("click", () => dispatch({ type: "page_closed" }, "h1"));
        host.querySelector("#reopen")?.addEventListener("click", () => void open(s.url));
        break;
      case "closed":
        host.innerHTML = closedView().value;
        $(host, "#check-closed").addEventListener("click", () => dispatch({ type: "check_again" }, "#check"));
        host.querySelector("#reopen")?.addEventListener("click", () => void open(s.url));
        break;
      case "active":
        host.innerHTML = activeView().value;
        break;
      case "signed_out":
        host.innerHTML = `<div class="state" role="status"><span class="spinner" aria-hidden="true"></span><p class="muted">${esc("Taking you to sign-in…")}</p></div>`;
        break;
    }
    if (focus) {
      const el = focus === "h1" ? host.querySelector<HTMLElement>("h1") : host.querySelector<HTMLElement>(focus);
      if (el) {
        if (!el.hasAttribute("tabindex") && el.tagName === "H1") el.setAttribute("tabindex", "-1");
        el.focus();
      }
      focus = "";
    }
  }

  paint();
  void loadTerms();
  return () => {
    gone = true;
    stopPolling();
  };
};
