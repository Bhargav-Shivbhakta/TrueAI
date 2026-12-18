// Checkout: read the terms, tick the box, pay on Stripe's page in the browser, wait, then the pass is active.
// Pure state; the screen runs the timer (every 3 s) and talks to the engine and the system browser.
import type { Failure } from "../lib/auth";
import type { Usage } from "../ctx";

export interface Terms {
  version: string;
  text: string;
  price_cents: number;
  price_usd: number;
  hours: number;
  days: number;
  refund_formula: string;
  refund_grace_days?: number | null;
  /** The least AI cost a refund counts per hour, from the backend. */
  floors_usd_per_hour?: { live?: number; mock?: number };
}
export type CheckoutPhase = "loading" | "terms" | "starting" | "waiting" | "closed" | "active" | "signed_out";
export interface CheckoutState {
  phase: CheckoutPhase;
  terms: Terms | null;
  accepted: boolean;
  /** The Stripe page's address, kept so "open it again" works. Only this app session knows it. */
  url: string;
  /** What to tell the person: the backend's own words when it refused something. */
  message: string;
  messageKind: "" | "error" | "info";
  /** Checks so far, and how many failed in a row (offline). */
  polls: number;
  failedPolls: number;
  usage: Usage | null;
}
export const initialCheckout = (): CheckoutState => ({
  phase: "loading", terms: null, accepted: false, url: "", message: "", messageKind: "", polls: 0, failedPolls: 0, usage: null,
});

/** Checking every 3 s: after this many checks in a row with no payment the screen adds a hint. */
export const POLL_MS = 3000;
export const SLOW_AFTER_POLLS = 20;
export const OFFLINE_AFTER_FAILS = 2;

export type CheckoutAction =
  | { type: "terms_loaded"; terms: Terms }
  | { type: "terms_failed"; failure: Failure }
  | { type: "accept"; on: boolean }
  | { type: "pay" }
  | { type: "started"; url: string }
  | { type: "start_failed"; failure: Failure }
  | { type: "poll_result"; active: boolean; usage: Usage | null }
  | { type: "poll_failed"; failure: Failure }
  | { type: "page_closed" }
  | { type: "check_again" }
  | { type: "back_to_terms" };

export function reduceCheckout(s: CheckoutState, a: CheckoutAction): CheckoutState {
  switch (a.type) {
    case "terms_loaded":
      return { ...s, phase: "terms", terms: a.terms, accepted: false };
    case "terms_failed":
      return a.failure.kind === "signed_out"
        ? { ...s, phase: "signed_out" }
        : { ...s, phase: "loading", message: a.failure.message, messageKind: "error" };
    case "accept":
      return s.phase === "terms" ? { ...s, accepted: a.on } : s;
    case "pay":
      // The box must be ticked: the button is disabled otherwise, and the machine agrees.
      return s.phase === "terms" && s.accepted && s.terms ? { ...s, phase: "starting", message: "", messageKind: "" } : s;
    case "started":
      return { ...s, phase: "waiting", url: a.url, polls: 0, failedPolls: 0, message: "", messageKind: "" };
    case "start_failed":
      return startFailed(s, a.failure);
    case "poll_result":
      if (s.phase !== "waiting") return s;
      return a.active
        ? { ...s, phase: "active", usage: a.usage, failedPolls: 0, message: "", messageKind: "" }
        // Not yet: an error from an earlier check is over, but a note (a payment page still open) stays.
        : { ...s, polls: s.polls + 1, failedPolls: 0, ...(s.messageKind === "info" ? {} : { message: "", messageKind: "" as const }) };
    case "poll_failed":
      if (s.phase !== "waiting") return s;
      if (a.failure.kind === "signed_out") return { ...s, phase: "signed_out" };
      return { ...s, polls: s.polls + 1, failedPolls: s.failedPolls + 1, message: a.failure.message, messageKind: "error" };
    case "page_closed":
      return s.phase === "waiting" ? { ...s, phase: "closed", message: "", messageKind: "" } : s;
    case "check_again":
      return s.phase === "closed" ? { ...s, phase: "waiting", polls: 0, failedPolls: 0, message: "", messageKind: "" } : s;
    case "back_to_terms":
      return s.terms ? { ...s, phase: "terms", accepted: false, message: "", messageKind: "" } : { ...initialCheckout() };
  }
}

function startFailed(s: CheckoutState, f: Failure): CheckoutState {
  switch (f.backendCode) {
    case "terms_changed":
      // Read them again: the screen fetches the new terms because the phase is "loading".
      return { ...s, phase: "loading", accepted: false, message: f.message, messageKind: "info" };
    case "already_active":
      return { ...s, phase: "waiting", message: f.message, messageKind: "info", polls: 0, failedPolls: 0 };
    case "checkout_pending":
      // A payment page is still open (it stays payable for about 35 minutes): say how long a new one must wait and
      // keep checking, because the payment may be the one the person already made.
      return { ...s, phase: "waiting", message: f.message, messageKind: "info", polls: 0, failedPolls: 0 };
  }
  if (f.kind === "signed_out") return { ...s, phase: "signed_out" };
  return { ...s, phase: "terms", message: f.message, messageKind: "error" };
}

export const isSlow = (s: CheckoutState): boolean => s.polls >= SLOW_AFTER_POLLS;
export const looksOffline = (s: CheckoutState): boolean => s.failedPolls >= OFFLINE_AFTER_FAILS;
