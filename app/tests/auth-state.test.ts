import { describe, expect, it } from "vitest";
import { cleanCode, classify, safeNext, waitLabel } from "../src/lib/auth";
import { triesNote } from "../src/lib/auth";
import { canSend, initialSignIn, needsNewCode, reduceSignIn, type SignInAction, type SignInState } from "../src/state/signin";

const err = (code: string, message: string, data: Record<string, unknown> = {}) => classify({ code, message, data });
const run = (s: SignInState, ...actions: SignInAction[]) => actions.reduce(reduceSignIn, s);
const sent = run(initialSignIn("a@example.com"), { type: "send" }, { type: "sent", message: "A code is on its way.", email: "a@example.com" });

describe("sorting the engine's errors", () => {
  it("offline: the backend is down, the request timed out or the engine stopped", () => {
    for (const code of ["backend_unavailable", "timeout", "engine_lost"]) expect(err(code, "m").kind).toBe("offline");
  });
  it("reads the backend's own code and the extras it sends", () => {
    expect(err("backend_refused", "m", { backend_code: "bad_email" }).kind).toBe("bad_email");
    expect(err("backend_refused", "m", { backend_code: "too_many_codes", retry_after_seconds: 300 })).toMatchObject({ kind: "too_many_codes", waitSeconds: 300 });
    expect(err("backend_refused", "m", { backend_code: "bad_code", tries_left: 3 })).toMatchObject({ kind: "bad_code", triesLeft: 3 });
    expect(err("backend_refused", "m", { backend_code: "bad_code" })).toMatchObject({ kind: "bad_code", triesLeft: null });
    expect(err("backend_refused", "m", { backend_code: "bad_code", expired: true }).kind).toBe("expired");
    expect(err("backend_refused", "That code has expired.", { backend_code: "bad_code" }).kind).toBe("expired");
    expect(err("backend_refused", "m", { backend_code: "too_many_tries" }).kind).toBe("too_many_tries");
    expect(err("signed_out", "m").kind).toBe("signed_out");
  });
  it("ignores nonsense extras and keeps the message", () => {
    const f = err("backend_refused", "Plain words.", { backend_code: 5, tries_left: -1, retry_after_seconds: "soon" });
    expect(f).toMatchObject({ kind: "other", message: "Plain words.", triesLeft: null, waitSeconds: null, backendCode: "" });
  });
});

describe("small helpers", () => {
  it("pasting works: digits only, six at most", () => {
    expect(cleanCode("123 456")).toBe("123456");
    expect(cleanCode(" 12-34-56-78 ")).toBe("123456");
    expect(cleanCode("abc")).toBe("");
  });
  it("only goes to places inside the app", () => {
    expect(safeNext("checkout")).toBe("checkout");
    expect(safeNext("mock/setup?free=1")).toBe("mock/setup?free=1");
    for (const bad of ["", null, undefined, "https:" + "//evil", "//evil", "javascript:alert(1)", "signin?next=x", "a b"]) expect(safeNext(bad)).toBe("home");
  });
  it("says how long to wait in words", () => {
    expect(waitLabel(30)).toBe("30 seconds");
    expect(waitLabel(1)).toBe("1 second");
    expect(waitLabel(300)).toBe("5 minutes");
    expect(waitLabel(100)).toBe("2 minutes");
  });
});

describe("sign-in state machine", () => {
  it("email, send, code, verified", () => {
    let s = run(initialSignIn(), { type: "email_changed", email: "a@example.com" });
    expect(canSend(s)).toBe(true);
    s = run(s, { type: "send" });
    expect(s.phase).toBe("sending");
    expect(canSend(s)).toBe(false);
    s = run(s, { type: "sent", message: "m", email: "a@example.com" });
    expect(s).toMatchObject({ phase: "code", notice: "m", sent: true });
    s = run(s, { type: "verify", code: "123 456" });
    expect(s.phase).toBe("verifying");
    expect(run(s, { type: "verified" }).phase).toBe("done");
  });
  it("a bad address never reaches the engine", () => {
    for (const email of ["", "nope", "a@b", "a b@example.com"]) {
      const s = run(initialSignIn(email), { type: "send" });
      expect(s).toMatchObject({ phase: "email" });
      expect(s.error?.kind).toBe("bad_email");
    }
  });
  it("sending twice at once is ignored", () => {
    const s = run(initialSignIn("a@example.com"), { type: "send" });
    expect(run(s, { type: "send" })).toBe(s);
  });
  it("sending failed: offline, too many codes, bad email from the backend; the email step stays", () => {
    for (const f of [err("backend_unavailable", "offline"), err("backend_refused", "x", { backend_code: "too_many_codes", retry_after_seconds: 60 }), err("backend_refused", "x", { backend_code: "bad_email" })]) {
      const s = run(initialSignIn("a@example.com"), { type: "send" }, { type: "send_failed", failure: f });
      expect(s).toMatchObject({ phase: "email", error: f, email: "a@example.com" });
    }
  });
  it("a failed resend goes back to the code step, with the email kept", () => {
    const s = run(sent, { type: "send" }, { type: "send_failed", failure: err("backend_unavailable", "offline") });
    expect(s.phase).toBe("code");
    expect(s.error?.kind).toBe("offline");
  });
  it("a short code is not sent", () => {
    const s = run(sent, { type: "verify", code: "12345" });
    expect(s.phase).toBe("code");
    expect(s.error?.message).toMatch(/6 digits/);
    expect(run(sent, { type: "verify", code: "" }).phase).toBe("code");
  });
  it("wrong code: stays on the code step with the tries left", () => {
    const f = err("backend_refused", "That code didn't work.", { backend_code: "bad_code", tries_left: 2 });
    const s = run(sent, { type: "verify", code: "000000" }, { type: "verify_failed", failure: f });
    expect(s).toMatchObject({ phase: "code", error: { kind: "bad_code", triesLeft: 2 } });
    expect(needsNewCode(s)).toBe(false);
  });
  it("an expired code or too many wrong tries asks for a new code", () => {
    for (const data of [{ backend_code: "bad_code", expired: true }, { backend_code: "too_many_tries" }]) {
      const s = run(sent, { type: "verify", code: "000000" }, { type: "verify_failed", failure: err("backend_refused", "x", data) });
      expect(s.phase).toBe("code");
      expect(needsNewCode(s)).toBe(true);
    }
  });
  it("offline while checking the code: the code is kept to try again", () => {
    const s = run(sent, { type: "verify", code: "123456" }, { type: "verify_failed", failure: err("backend_unavailable", "offline") });
    expect(s).toMatchObject({ phase: "code", error: { kind: "offline" } });
    expect(run(s, { type: "verify", code: "123456" }).phase).toBe("verifying");
  });
  it("verify is ignored outside the code step, and the email can't change while sending", () => {
    expect(run(initialSignIn("a@example.com"), { type: "verify", code: "123456" }).phase).toBe("email");
    const sending = run(initialSignIn("a@example.com"), { type: "send" });
    expect(run(sending, { type: "email_changed", email: "b@example.com" }).email).toBe("a@example.com");
  });
  it("a different email starts over and keeps the address to edit", () => {
    expect(run(sent, { type: "change_email" })).toEqual(initialSignIn("a@example.com"));
  });
});

describe("the backend's wrong-code replies", () => {
  const wrong = (tries_left: number, message: string, expired = false) =>
    classify({ code: "backend_refused", message, data: { backend_code: "bad_code", tries_left, expired } });
  it("tries left are said once: not again when the backend's message already says them", () => {
    expect(triesNote(wrong(4, "That code didn't work. You have 4 tries left."))).toBe("");
    expect(triesNote(wrong(4, "That code didn't work."))).toBe(" 4 tries left.");
    expect(triesNote(wrong(1, "That code didn't work."))).toBe(" 1 try left.");
    expect(triesNote(wrong(0, "That code didn't work, and that was the last try. Ask for a new code."))).toBe("");
  });
  it("no tries left, or no live code (expired), means a new code is the next step", () => {
    const last = { ...initialSignIn("a@example.com"), phase: "code" as const, sent: true, error: wrong(0, "That code didn't work, and that was the last try.") };
    expect(needsNewCode(last)).toBe(true);
    const gone = wrong(0, "That code isn't valid any more, or it went to a different address. Ask for a new code.", true);
    expect(gone.kind).toBe("expired");
    expect(triesNote(gone)).toBe("");
  });
  it("too many codes: the wait comes from the reply", () => {
    const f = classify({ code: "backend_refused", message: "Too many codes requested.", data: { backend_code: "too_many_codes", retry_after_seconds: 120 } });
    expect(f).toMatchObject({ kind: "too_many_codes", waitSeconds: 120 });
  });
});
