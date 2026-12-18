// What the screens know about who is signed in. The sign-in token never reaches the screens: it stays in the engine
// (app_bridge/accounts.py) and the operating system's credential store.
import type { BridgeError } from "./bridge";

export interface AuthStatus {
  mode: "demo" | "live";
  signed_in: boolean;
  email: string;
  /** False when the sign-in could not be saved on this computer: it lasts until the app closes. */
  remembered: boolean;
}
export const unknownAuth = (): AuthStatus => ({ mode: "live", signed_in: false, email: "", remembered: false });

export type FailureKind = "bad_email" | "offline" | "too_many_codes" | "bad_code" | "expired" | "too_many_tries" | "signed_out" | "other";
/** An engine error, sorted into what the screen should do about it. `message` is always the plain-language text. */
export interface Failure {
  kind: FailureKind;
  message: string;
  triesLeft: number | null;
  waitSeconds: number | null;
  /** The backend's own word for it (terms_changed, already_active, ...), when it gave one. */
  backendCode: string;
}

const OFFLINE = new Set(["backend_unavailable", "timeout", "engine_lost"]);

export function classify(e: { code?: string; message: string; data?: Record<string, unknown> }): Failure {
  const data = e.data ?? {};
  const backendCode = typeof data.backend_code === "string" ? data.backend_code : "";
  const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) && v >= 0 ? v : null);
  const base = { message: e.message, triesLeft: num(data.tries_left), waitSeconds: num(data.retry_after_seconds), backendCode };
  if (e.code && OFFLINE.has(e.code)) return { ...base, kind: "offline" };
  if (e.code === "signed_out" || backendCode === "signed_out") return { ...base, kind: "signed_out" };
  if (backendCode === "bad_email") return { ...base, kind: "bad_email" };
  if (backendCode === "too_many_codes") return { ...base, kind: "too_many_codes" };
  if (backendCode === "too_many_tries") return { ...base, kind: "too_many_tries" };
  if (backendCode === "bad_code") return { ...base, kind: data.expired === true || /expired/i.test(e.message) ? "expired" : "bad_code" };
  return { ...base, kind: "other" };
}
export const failureOf = (e: unknown): Failure => classify(e as BridgeError);

/** "about 5 minutes", "1 minute", "30 seconds": how long to wait, in words. */
export function waitLabel(seconds: number): string {
  if (seconds < 90) return `${Math.max(1, Math.round(seconds))} ${Math.round(seconds) === 1 ? "second" : "seconds"}`;
  const m = Math.ceil(seconds / 60);
  return `${m} minutes`;
}

export const EMAIL_RE = /^[^@\s]{1,64}@[^@\s]{1,189}\.[^@\s.]{2,}$/;
/** Digits only, at most six: "123 456" and "123-456" from the email both work when pasted. */
export const cleanCode = (raw: string): string => raw.replace(/\D/g, "").slice(0, 6);

/** Where to go after signing in. Only app routes: anything else (a full address, a script) becomes "home". */
export function safeNext(next: string | null | undefined): string {
  if (!next || !/^[a-z][a-z0-9/_-]*(\?[a-z0-9=&_-]*)?$/i.test(next) || next.startsWith("signin")) return "home";
  return next;
}

/** " 4 tries left." after a wrong code, unless the backend's own message already says how many (or that it was the
 * last try): the count is said once. */
export function triesNote(f: Failure): string {
  if (f.kind !== "bad_code" || f.triesLeft === null || f.triesLeft <= 0) return "";
  if (/\btr(y|ies)\b/i.test(f.message)) return "";
  return ` ${f.triesLeft} ${f.triesLeft === 1 ? "try" : "tries"} left.`;
}

/** Set by a screen that is about to sign the person out itself, so the "you were signed out" notice isn't shown too. */
export const authFlags = { selfInitiated: false };
