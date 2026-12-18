// Deleting an account: when it is blocked, and why the backend refused it.
import type { Failure } from "../lib/auth";
import type { Refund, Usage } from "../ctx";

export type DeleteGuard =
  | { kind: "blocked" }
  | { kind: "refund_first"; amountUsd: number; until: string | null }
  | { kind: "clear" };

/** What we already know before asking the backend. It refuses deletion while a pass is open (pass_open) and while a
 * refund can still be asked for after the pass ended (refund_available), so both send the person to the refund. */
export function deleteGuard(usage: Usage | null, refund: Refund | null): DeleteGuard {
  if (usage?.has_pass) return { kind: "blocked" };
  if (refund && refund.pass_open === false && refund.refund_usd > 0) {
    return { kind: "refund_first", amountUsd: refund.refund_usd, until: refund.open_until ?? null };
  }
  return { kind: "clear" };
}

export type DeleteRefusal =
  | { kind: "refund"; message: string }
  | { kind: "payment"; message: string; note: string }
  | { kind: "other"; message: string };

export const PAYMENT_WAIT_NOTE =
  "Wait for the payment to finish: when it's confirmed your pass shows here, and if it fails you aren't charged. Then try again.";

/** The backend's reason, sorted into what Settings shows: the way to the refund, a wait for a payment, or the words. */
export function deleteRefusal(f: Failure): DeleteRefusal {
  if (f.backendCode === "pass_open" || f.backendCode === "refund_available") return { kind: "refund", message: f.message };
  if (f.backendCode === "payment_in_progress") return { kind: "payment", message: f.message, note: PAYMENT_WAIT_NOTE };
  return { kind: "other", message: f.message };
}
