import { describe, expect, it } from "vitest";
import { deleteGuard, deleteRefusal } from "../src/state/account";
import { classify } from "../src/lib/auth";
import { refundStepBody } from "../src/components/dialogs";
import { initialRefund, reduceRefund } from "../src/state/refund";

const usage = (has_pass: boolean) => ({ has_pass, hours_total: 50, hours_used: 1, hours_left: 49, pass_ends: "2027-01-07" });
const refund = (over: Record<string, unknown> = {}) => ({ paid_usd: 250, ai_cost_usd: 4, refund_usd: 246, formula: "f", ...over });

describe("deleting an account", () => {
  it("is blocked while a pass is open", () => {
    expect(deleteGuard(usage(true), refund())).toEqual({ kind: "blocked" });
  });
  it("a refund still owed after the pass ended comes first: the backend refuses deletion until it's asked for", () => {
    expect(deleteGuard(usage(false), refund({ pass_open: false, open_until: "2027-01-14" }))).toEqual({ kind: "refund_first", amountUsd: 246, until: "2027-01-14" });
  });
  it("is clear with nothing refundable, or a $0 refund", () => {
    expect(deleteGuard(usage(false), null)).toEqual({ kind: "clear" });
    expect(deleteGuard(null, null)).toEqual({ kind: "clear" });
    expect(deleteGuard(usage(false), refund({ pass_open: false, refund_usd: 0 }))).toEqual({ kind: "clear" });
  });
});

describe("the backend's reasons for refusing to delete an account", () => {
  const refused = (backend_code: string, message: string, extra: Record<string, unknown> = {}) =>
    classify({ code: "backend_refused", message, data: { backend_code, ...extra } });
  it("an open pass or a refund still available: the backend's words, and the way to the refund", () => {
    expect(deleteRefusal(refused("pass_open", "You still have an open pass."))).toEqual({ kind: "refund", message: "You still have an open pass." });
    const r = refused("refund_available", "You can still get a refund of $214.23 for your pass until January 14, 2027 (UTC).", { refund_cents: 21423, refund_open_until: "2027-01-14T00:00:00+00:00" });
    expect(deleteRefusal(r)).toEqual({ kind: "refund", message: "You can still get a refund of $214.23 for your pass until January 14, 2027 (UTC)." });
  });
  it("a payment still going through: wait for it, no refund link", () => {
    expect(deleteRefusal(refused("payment_in_progress", "A payment for a pass is still going through."))).toEqual({
      kind: "payment", message: "A payment for a pass is still going through.",
      note: "Wait for the payment to finish: when it's confirmed your pass shows here, and if it fails you aren't charged. Then try again.",
    });
  });
  it("anything else is said as it is", () => {
    expect(deleteRefusal(classify({ code: "backend_unavailable", message: "We could not reach TrueAI." }))).toEqual({ kind: "other", message: "We could not reach TrueAI." });
  });
});

describe("refund steps in the dialog", () => {
  it("a failed refund shows the backend's words and a way back", () => {
    let s = reduceRefund(initialRefund(refund()), { type: "ask" });
    s = reduceRefund(reduceRefund(s, { type: "confirm" }), { type: "failed", message: "The refund didn't go through. Nothing was changed." });
    const step = refundStepBody(s);
    expect(step.body.value).toContain("The refund didn&#39;t go through. Nothing was changed.");
    expect(step.actions.value).toContain("data-refund-cancel");
  });
  it("the confirmation names the amount and defaults to keeping the pass", () => {
    const step = refundStepBody(reduceRefund(initialRefund(refund()), { type: "ask" }));
    expect(step.body.value).toContain("Refund $246?");
    expect(step.actions.value).toMatch(/data-refund-cancel data-autofocus>Keep my pass/);
  });
});

describe("the hours dialog with the policy backend's quote", async () => {
  const { hoursDialogBody } = await import("../src/components/dialogs");
  const { Store } = await import("../src/state/store");
  const ctxWith = (u: ReturnType<typeof usage>, r: ReturnType<typeof refund>) =>
    ({ hours: new Store({ usage: u, refund: r, error: "" }), hello: { free_minutes: 15 }, mock: new Store({ phase: "idle" }) }) as any;
  const quote = refund({
    pass_open: false, final: true, open_until: "2027-01-14",
    breakdown: [
      { kind: "live", hours: 1, reported_usd: 1, counted_usd: 1.26, floor_usd_per_hour: 1.26, floor_applied: true },
      { kind: "mock", hours: 2, reported_usd: 2.8, counted_usd: 2.8, floor_usd_per_hour: 0.54, floor_applied: false },
    ],
  });
  it("explains the floor, the window and that the amount is final, after the pass ended", () => {
    const text = hoursDialogBody(ctxWith(usage(false), quote), "button").value;
    expect(text).toContain("Your app reported $1; the refund counts $1.26, because it counts at least $1.26 for each hour.");
    expect(text).toContain("Mock interviews</strong>: 2.0 hours. AI cost $2.80.");
    expect(text).toContain("Your pass has ended. You can ask for a refund until Jan 14, 2027. The amount is final");
    expect(text).toContain("data-refund-ask");
  });
  it("says so when there is nothing to refund", () => {
    const text = hoursDialogBody(ctxWith(usage(true), refund({ refund_usd: 0 })), "button").value;
    expect(text).toContain("nothing to refund");
    expect(text).not.toContain("data-refund-ask");
  });
});
