// The refund step inside the hours dialog: see the quote, ask, confirm, result.
import type { Refund } from "../ctx";

export interface RefundResult {
  paid_usd: number;
  ai_cost_usd: number;
  refund_usd: number;
  pass_ended: boolean;
}
export type RefundPhase = "quote" | "confirm" | "requesting" | "done" | "failed";
export interface RefundState {
  phase: RefundPhase;
  quote: Refund | null;
  result: RefundResult | null;
  message: string;
}
export const initialRefund = (quote: Refund | null): RefundState => ({ phase: "quote", quote, result: null, message: "" });

export type RefundAction =
  | { type: "ask" }
  | { type: "cancel" }
  | { type: "confirm" }
  | { type: "done"; result: RefundResult }
  | { type: "failed"; message: string };

export function reduceRefund(s: RefundState, a: RefundAction): RefundState {
  switch (a.type) {
    case "ask":
      return s.phase === "quote" && s.quote ? { ...s, phase: "confirm", message: "" } : s;
    case "cancel":
      return s.phase === "confirm" || s.phase === "failed" ? { ...s, phase: "quote", message: "" } : s;
    case "confirm":
      return s.phase === "confirm" ? { ...s, phase: "requesting", message: "" } : s; // once only: no double request
    case "done":
      return s.phase === "requesting" ? { ...s, phase: "done", result: a.result, message: "" } : s;
    case "failed":
      return s.phase === "requesting" ? { ...s, phase: "failed", message: a.message } : s;
  }
}
