// The sign-in screen, mounted in jsdom against a scripted engine.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { signin } from "../src/screens/signin";
import { Store } from "../src/state/store";

function makeCtx(handlers: Record<string, (p: Record<string, unknown>) => Promise<unknown>>) {
  const ctx = {
    bridge: { request: (m: string, p: Record<string, unknown> = {}) => (handlers[m] ? handlers[m](p) : Promise.reject({ code: "unknown_method", message: m })) },
    hello: { demo: false, free_minutes: 15 }, go: () => undefined, toast: () => undefined, refreshHours: async () => undefined,
    auth: new Store({ mode: "live", signed_in: false, email: "", remembered: false }), hours: new Store({ usage: null, refund: null, error: "" }),
    prefs: new Store({}), mock: new Store({ phase: "idle" }),
  };
  return ctx as any;
}
const flush = async () => {
  for (let i = 0; i < 6; i++) await Promise.resolve();
};

describe("sign-in screen", () => {
  let root: HTMLElement;
  beforeEach(() => {
    vi.useFakeTimers();
    document.body.innerHTML = "";
    root = document.body.appendChild(document.createElement("div"));
  });
  afterEach(() => vi.useRealTimers());

  const submitEmail = async (email: string) => {
    (root.querySelector("#email") as HTMLInputElement).value = email;
    root.querySelector("#email")!.dispatchEvent(new Event("input"));
    (root.querySelector("#email-form") as HTMLFormElement).requestSubmit();
    await flush();
  };

  it("an error is announced once: the field gets the focus and describes it; no second alert", async () => {
    signin(makeCtx({}))(root, [], new URLSearchParams());
    await submitEmail("nope");
    const input = root.querySelector("#email") as HTMLInputElement;
    expect(document.activeElement).toBe(input);
    expect(input.getAttribute("aria-invalid")).toBe("true");
    expect(input.getAttribute("aria-describedby")).toContain("signin-error");
    expect(root.querySelector("#signin-error")!.getAttribute("role")).toBeNull();
  });

  it("when a too-many-codes wait ends, the screen redraws without dropping the keyboard focus", async () => {
    const ctx = makeCtx({
      "auth.request_code": () => Promise.reject({ code: "backend_refused", message: "Too many codes.", data: { backend_code: "too_many_codes", retry_after_seconds: 30 } }),
    });
    signin(ctx)(root, [], new URLSearchParams());
    await submitEmail("a@example.com");
    expect((root.querySelector("#send") as HTMLButtonElement).disabled).toBe(true);
    (root.querySelector("#email") as HTMLInputElement).focus();
    vi.advanceTimersByTime(31_000);
    expect((root.querySelector("#send") as HTMLButtonElement).disabled).toBe(false);
    expect(document.activeElement).toBe(root.querySelector("#email"));
  });
});
