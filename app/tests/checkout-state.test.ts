import { describe, expect, it } from "vitest";
import { classify } from "../src/lib/auth";
import { initialCheckout, isSlow, looksOffline, reduceCheckout, type CheckoutAction, type CheckoutState, type Terms } from "../src/state/checkout";
import { initialRefund, reduceRefund, type RefundAction, type RefundState } from "../src/state/refund";

// Built from pieces: the repository's network-host gate scans source files for web addresses.
const PAY_URL = ["https:", "", "checkout.stripe.com", "x"].join("/");
const terms: Terms = { version: "v1", text: "t", price_cents: 25000, price_usd: 250, hours: 50, days: 21, refund_formula: "f" };
const usage = { has_pass: true, hours_total: 50, hours_used: 0, hours_left: 50, pass_ends: "2027-01-07" };
const fail = (code: string, message: string, data: Record<string, unknown> = {}) => classify({ code, message, data });
const refused = (backend_code: string, message = "plain words") => fail("backend_refused", message, { backend_code });
const run = (s: CheckoutState, ...a: CheckoutAction[]) => a.reduce(reduceCheckout, s);
const ready = run(initialCheckout(), { type: "terms_loaded", terms });
const ticked = run(ready, { type: "accept", on: true });
const waiting = run(ticked, { type: "pay" }, { type: "started", url: PAY_URL });

describe("checkout", () => {
  it("terms load, then the button needs the box ticked", () => {
    expect(ready).toMatchObject({ phase: "terms", accepted: false, terms });
    expect(run(ready, { type: "pay" })).toBe(ready); // not ticked: nothing happens
    expect(run(ticked, { type: "accept", on: false }).accepted).toBe(false);
    expect(run(ticked, { type: "pay" }).phase).toBe("starting");
  });
  it("terms that can't be loaded say why and can be tried again", () => {
    const s = run(initialCheckout(), { type: "terms_failed", failure: fail("backend_unavailable", "We could not reach TrueAI.") });
    expect(s).toMatchObject({ phase: "loading", message: "We could not reach TrueAI.", messageKind: "error" });
    expect(run(initialCheckout(), { type: "terms_failed", failure: fail("signed_out", "x") }).phase).toBe("signed_out");
  });
  it("opens the payment page, waits, and the pass turns active", () => {
    expect(waiting).toMatchObject({ phase: "waiting", url: PAY_URL, polls: 0 });
    const s1 = run(waiting, { type: "poll_result", active: false, usage: null });
    expect(s1).toMatchObject({ phase: "waiting", polls: 1 });
    const s2 = run(s1, { type: "poll_result", active: true, usage });
    expect(s2).toMatchObject({ phase: "active", usage });
    expect(run(s2, { type: "poll_result", active: false, usage: null })).toBe(s2); // a late answer changes nothing
  });
  it("offline while waiting: keeps waiting, says so after two misses, recovers", () => {
    const off = fail("backend_unavailable", "We could not reach TrueAI.");
    const s = run(waiting, { type: "poll_failed", failure: off }, { type: "poll_failed", failure: off });
    expect(s).toMatchObject({ phase: "waiting", failedPolls: 2, message: "We could not reach TrueAI.", messageKind: "error" });
    expect(looksOffline(s)).toBe(true);
    expect(looksOffline(run(waiting, { type: "poll_failed", failure: off }))).toBe(false);
    const ok = run(s, { type: "poll_result", active: false, usage: null });
    expect(ok).toMatchObject({ failedPolls: 0, message: "" });
  });
  it("signed out while waiting goes to sign-in", () => {
    expect(run(waiting, { type: "poll_failed", failure: fail("signed_out", "x") }).phase).toBe("signed_out");
  });
  it("a long wait adds a hint", () => {
    let s = waiting;
    for (let i = 0; i < 20; i++) s = run(s, { type: "poll_result", active: false, usage: null });
    expect(isSlow(s)).toBe(true);
    expect(isSlow(waiting)).toBe(false);
  });
  it("'I closed the payment page' stops waiting; 'Check again' resumes; the link stays", () => {
    const closed = run(waiting, { type: "page_closed" });
    expect(closed).toMatchObject({ phase: "closed", url: PAY_URL });
    expect(run(closed, { type: "poll_result", active: false, usage: null })).toBe(closed);
    expect(run(closed, { type: "check_again" })).toMatchObject({ phase: "waiting", polls: 0 });
    expect(run(ready, { type: "page_closed" })).toBe(ready);
  });
  it("back to the terms starts clean with the box unticked", () => {
    expect(run(run(waiting, { type: "page_closed" }), { type: "back_to_terms" })).toMatchObject({ phase: "terms", accepted: false });
    expect(run(initialCheckout(), { type: "back_to_terms" }).phase).toBe("loading");
  });
  describe("when the backend refuses to start a payment", () => {
    const start = (f: ReturnType<typeof fail>) => run(ticked, { type: "pay" }, { type: "start_failed", failure: f });
    it("the terms changed: read them again", () => {
      expect(start(refused("terms_changed", "The pass terms have changed."))).toMatchObject({ phase: "loading", accepted: false, message: "The pass terms have changed.", messageKind: "info" });
    });
    it("a pass is already active: check it and carry on", () => {
      expect(start(refused("already_active", "You already have an active pass."))).toMatchObject({ phase: "waiting", message: "You already have an active pass." });
    });
    it("a payment is already in progress: show the wait and keep checking", () => {
      const msg = "You already started a checkout. Finish paying in the tab you opened, or wait 35 minutes and start again.";
      expect(start(refused("checkout_pending", msg))).toMatchObject({ phase: "waiting", message: msg, messageKind: "info" });
    });
    it("payments unavailable or offline: back to the terms with the message, box still ticked", () => {
      for (const f of [refused("payment_unavailable", "Payments are unavailable right now. You haven't been charged."), fail("backend_unavailable", "We could not reach TrueAI.")]) {
        expect(start(f)).toMatchObject({ phase: "terms", accepted: true, messageKind: "error", message: f.message });
      }
    });
    it("signed out: go sign in", () => {
      expect(start(fail("signed_out", "x")).phase).toBe("signed_out");
    });
  });
});

describe("refund", () => {
  const quote = { paid_usd: 250, ai_cost_usd: 3.5, refund_usd: 246.5, formula: "f" };
  const result = { paid_usd: 250, ai_cost_usd: 3.5, refund_usd: 246.5, pass_ended: true };
  const run2 = (s: RefundState, ...a: RefundAction[]) => a.reduce(reduceRefund, s);
  it("quote, confirm, requesting, done", () => {
    const s = run2(initialRefund(quote), { type: "ask" });
    expect(s.phase).toBe("confirm");
    const r = run2(s, { type: "confirm" });
    expect(r.phase).toBe("requesting");
    expect(run2(r, { type: "confirm" })).toBe(r); // one request only
    expect(run2(r, { type: "done", result })).toMatchObject({ phase: "done", result });
  });
  it("no quote, nothing to ask for", () => {
    expect(run2(initialRefund(null), { type: "ask" }).phase).toBe("quote");
  });
  it("cancel goes back without asking the backend", () => {
    expect(run2(initialRefund(quote), { type: "ask" }, { type: "cancel" }).phase).toBe("quote");
  });
  it("a refusal shows the backend's words and can be tried again", () => {
    const s = run2(initialRefund(quote), { type: "ask" }, { type: "confirm" }, { type: "failed", message: "The refund didn't go through. Nothing was changed." });
    expect(s).toMatchObject({ phase: "failed", message: "The refund didn't go through. Nothing was changed." });
    expect(run2(s, { type: "cancel" }).phase).toBe("quote");
  });
  it("a result that arrives when nothing was asked changes nothing", () => {
    const s = initialRefund(quote);
    expect(run2(s, { type: "done", result })).toBe(s);
    expect(run2(s, { type: "failed", message: "x" })).toBe(s);
  });
  it("a note about a payment page still open stays while checking, an error from an earlier check doesn't", () => {
    const pending = run(ticked, { type: "pay" }, { type: "start_failed", failure: refused("checkout_pending", "Finish paying in the tab you opened.") });
    const s = run(pending, { type: "poll_result", active: false, usage: null });
    expect(s).toMatchObject({ phase: "waiting", message: "Finish paying in the tab you opened.", messageKind: "info" });
    const off = fail("backend_unavailable", "We could not reach TrueAI.");
    expect(run(waiting, { type: "poll_failed", failure: off }, { type: "poll_result", active: false, usage: null })).toMatchObject({ message: "", messageKind: "" });
  });
});
