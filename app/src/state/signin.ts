// The sign-in screen's state machine: email -> "Send code" -> six digits -> signed in. Pure: the screen feeds it
// what happened (the engine's answers) and draws what it says.
import { EMAIL_RE, type Failure, cleanCode } from "../lib/auth";

export type SignInPhase = "email" | "sending" | "code" | "verifying" | "done";
export interface SignInState {
  phase: SignInPhase;
  email: string;
  /** The backend's words after a code was sent. */
  notice: string;
  error: Failure | null;
  /** A code was sent at least once: a failed resend goes back to the code step, not the email step. */
  sent: boolean;
}
export const initialSignIn = (email = ""): SignInState => ({ phase: "email", email, notice: "", error: null, sent: false });

export type SignInAction =
  | { type: "email_changed"; email: string }
  | { type: "send" }
  | { type: "sent"; message: string; email: string }
  | { type: "send_failed"; failure: Failure }
  | { type: "verify"; code: string }
  | { type: "verified" }
  | { type: "verify_failed"; failure: Failure }
  | { type: "change_email" };

const local = (kind: Failure["kind"], message: string): Failure => ({ kind, message, triesLeft: null, waitSeconds: null, backendCode: "" });

export function reduceSignIn(s: SignInState, a: SignInAction): SignInState {
  switch (a.type) {
    case "email_changed":
      return s.phase === "email" ? { ...s, email: a.email, error: null } : s;
    case "send":
      if (s.phase !== "email" && s.phase !== "code") return s; // already sending or signed in
      if (!EMAIL_RE.test(s.email.trim())) {
        return { ...s, phase: s.sent ? "code" : "email", error: local("bad_email", "Enter your email address, like name@example.com.") };
      }
      return { ...s, phase: "sending", error: null };
    case "sent":
      return { ...s, phase: "code", email: a.email, notice: a.message, error: null, sent: true };
    case "send_failed":
      return { ...s, phase: s.sent ? "code" : "email", error: a.failure };
    case "verify": {
      if (s.phase !== "code") return s;
      if (cleanCode(a.code).length !== 6) return { ...s, error: local("bad_code", "Enter the 6 digits from the email.") };
      return { ...s, phase: "verifying", error: null };
    }
    case "verified":
      return { ...s, phase: "done", error: null };
    case "verify_failed":
      return { ...s, phase: "code", error: a.failure };
    case "change_email":
      return { ...initialSignIn(s.email) };
  }
}

/** Can the "Send code" button be used right now? (A "too many codes" wait is handled by the screen's clock.) */
export const canSend = (s: SignInState): boolean => s.phase === "email" || s.phase === "code";
/** After these, the person's next step is a new code, not another try. */
export const needsNewCode = (s: SignInState): boolean =>
  s.error?.kind === "expired" || s.error?.kind === "too_many_tries" || (s.error?.kind === "bad_code" && s.error.triesLeft === 0);
