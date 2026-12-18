import type { AuthStatus } from "./lib/auth";
import type { Bridge, Hello } from "./lib/bridge";
import { Store } from "./state/store";
import { type CodingState, initialCoding, reduceCoding } from "./state/coding";
import { type LiveState, initialLive, reduceLive } from "./state/live";
import { type MockState, initialMock, reduceMock } from "./state/mock";

export interface Usage {
  has_pass: boolean;
  hours_total: number;
  hours_used: number;
  hours_left: number;
  pass_ends: string | null;
}
/** Null when there is no pass to refund. */
export interface Refund {
  paid_usd: number;
  ai_cost_usd: number;
  refund_usd: number;
  formula: string;
  /** Per kind of use: what the app reported and what the refund counts (with the backend's hourly floor). */
  breakdown?: RefundLine[];
  /** False once the pass has ended; the refund can still be asked for until `open_until`. */
  pass_open?: boolean;
  open_until?: string | null;
  /** The pass is over and nothing more can be added: the amount won't change. */
  final?: boolean;
}
export interface RefundLine {
  kind: "live" | "mock";
  hours: number;
  reported_usd: number;
  counted_usd: number;
  floor_usd_per_hour: number;
  floor_applied: boolean;
}
export interface Prefs {
  confirm_before_capture: boolean;
  capture_mode: "auto" | "pick" | "whole";
  language: string;
  interviewer: string;
}
export interface HoursState {
  usage: Usage | null;
  refund: Refund | null;
  error: string;
}

export interface Ctx {
  bridge: Bridge;
  hello: Hello;
  go(path: string): void;
  toast(message: string, kind?: "info" | "error"): void;
  hours: Store<HoursState>;
  auth: Store<AuthStatus>;
  prefs: Store<Prefs>;
  live: Store<LiveState>;
  coding: Store<CodingState>;
  mock: Store<MockState>;
  refreshHours(): Promise<void>;
  openHours(): void;
  /** Asks the engine who is signed in and updates `auth`. */
  refreshAuth(): Promise<AuthStatus>;
}

export const defaultPrefs = (): Prefs => ({ confirm_before_capture: true, capture_mode: "auto", language: "Python", interviewer: "maya" });

/** Engine events go through the reducers here, so state is right even while another screen is showing. */
export function wireEvents(bridge: Bridge, ctx: Pick<Ctx, "live" | "coding" | "mock">): void {
  bridge.onAny((name, data) => {
    if (name.startsWith("live.")) ctx.live.update((s) => reduceLive(s, name, data));
    else if (name.startsWith("coding.")) ctx.coding.update((s) => reduceCoding(s, name, data));
    else if (name.startsWith("mock.")) ctx.mock.update((s) => reduceMock(s, name, data));
    if (name === "live.ended") ctx.coding.set(initialCoding());
  });
}

export const freshStores = () => ({
  live: new Store<LiveState>(initialLive()),
  coding: new Store<CodingState>(initialCoding()),
  mock: new Store<MockState>(initialMock()),
});
