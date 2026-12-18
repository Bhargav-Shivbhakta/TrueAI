import type { Ctx } from "../ctx";
import { pageShell } from "../components/chrome";
import { type AuthStatus, cleanCode, failureOf, safeNext, triesNote, waitLabel } from "../lib/auth";
import { $, html, type Raw } from "../lib/html";
import type { Screen } from "../lib/router";
import { type SignInAction, type SignInState, canSend, initialSignIn, needsNewCode, reduceSignIn } from "../state/signin";

/** Email, then the six digits from the email. The token itself never reaches this page (the engine keeps it). */
export const signin = (ctx: Ctx): Screen => (root, _params, query) => {
  const next = safeNext(query.get("next"));
  if (ctx.auth.get().signed_in) {
    ctx.go(next);
    return;
  }
  let s: SignInState = initialSignIn();
  let code = "";
  let waitUntil = 0; // "too many codes": the Send buttons stay off until this time
  let timer: ReturnType<typeof setTimeout> | undefined;
  let focus = "";
  let gone = false; // left the screen: a late answer must not redraw it or navigate
  const demo = ctx.auth.get().mode === "demo";

  root.innerHTML = pageShell(ctx, html`<section class="gate signin" id="signin" aria-live="off"></section>`, { back: false }).value;
  const host = $(root, "#signin");

  const waiting = () => Date.now() < waitUntil;
  const errorText = (): Raw => {
    const e = s.error;
    if (!e) return html``;
    let extra = "";
    extra = triesNote(e);
    if (e.kind === "too_many_codes" && e.waitSeconds !== null) extra = ` You can ask again in ${waitLabel(Math.max(1, e.waitSeconds - Math.max(0, (Date.now() - startedAt) / 1000)))}.`;
    // No role="alert": the field it belongs to gets the focus and reads it (aria-describedby), so it is heard once.
    return html`<p id="signin-error" class="err" style="margin:10px 0 0">${e.message}${extra}</p>`;
  };
  let startedAt = Date.now();
  // Raw, not a string: a string would be escaped by html`` and the attributes would arrive broken.
  const describe = (id: string): Raw => (s.error ? html`aria-describedby="${id}-hint signin-error" aria-invalid="true"` : html`aria-describedby="${id}-hint"`);

  function paint(): void {
    // A redraw (the end of a "too many codes" wait, say) keeps the keyboard where it was.
    const had = host.contains(document.activeElement) ? (document.activeElement as HTMLElement).id : "";
    if (!focus && had) focus = `#${had}`;
    const sending = s.phase === "sending";
    const verifying = s.phase === "verifying";
    const onCode = s.phase === "code" || verifying || (sending && s.sent);
    const sendOff = sending || verifying || waiting();
    host.setAttribute("aria-busy", String(sending || verifying));
    if (s.phase === "done") {
      host.innerHTML = `<div class="state" role="status"><span class="spinner" aria-hidden="true"></span><p class="muted">You're signed in. Taking you back…</p></div>`;
      return;
    }
    if (!onCode) {
      host.innerHTML = html`<h1>Sign in to TrueAI</h1>
  <p class="lede">We'll email you a 6-digit code. No password to remember.</p>
  ${demo ? html`<p class="demo-note small" role="note">Demo mode: any email address works, and the code is 123456.</p>` : ""}
  <form id="email-form" novalidate style="margin-top:28px">
    <label class="f" for="email">Email address</label>
    <span id="email-hint" class="small muted fh" style="display:block;margin:2px 0 6px">We send the code here. New here? Signing in creates your account.</span>
    <input type="email" id="email" name="email" autocomplete="email" inputmode="email" autocapitalize="off" spellcheck="false" value="${s.email}" ${describe("email")} ${sending ? html`readonly` : ""}>
    ${errorText()}
    <div class="signin-actions"><button type="submit" class="btn go" id="send" ${sendOff ? html`disabled` : ""}>${sending ? "Sending code…" : "Send code"}</button></div>
    <p class="small muted" style="margin:18px 0 0">TrueAI's servers keep your email, your pass and your hours. Your resume, answers and recordings are kept on your computer, never on TrueAI's servers. <button type="button" class="il linkbtn" data-privacy>How TrueAI handles your data</button></p>
  </form>`.value;
      $(host, "#email-form").addEventListener("submit", (e) => {
        e.preventDefault();
        void send();
      });
      $<HTMLInputElement>(host, "#email").addEventListener("input", (e) => {
        s = reduceSignIn(s, { type: "email_changed", email: (e.target as HTMLInputElement).value });
        const err = host.querySelector("#signin-error");
        if (err) err.remove();
      });
    } else {
      const newCode = needsNewCode(s);
      host.innerHTML = html`<h1>Check your email</h1>
  <p class="lede">Enter the 6-digit code we sent to <strong style="font-weight:600;overflow-wrap:anywhere">${s.email}</strong>.</p>
  ${s.notice ? html`<p class="small muted" style="margin:10px 0 0">${s.notice}</p>` : ""}
  <form id="code-form" novalidate style="margin-top:26px">
    <label class="f" for="code">6-digit code</label>
    <span id="code-hint" class="small muted fh" style="display:block;margin:2px 0 6px">Copy and paste works. The code lasts 10 minutes.</span>
    <input type="text" id="code" name="code" class="code-input" inputmode="numeric" autocomplete="one-time-code" autocapitalize="off" spellcheck="false" pattern="[0-9]*" value="${code}" ${describe("code")} ${verifying ? html`readonly` : ""}>
    ${errorText()}
    <div class="signin-actions">
      <button type="submit" class="${newCode ? "btn" : "btn go"}" id="verify" ${sendOff ? html`disabled` : ""}>${verifying ? "Checking…" : "Sign in"}</button>
      <button type="button" class="${newCode ? "btn go" : "linkbtn"}" id="resend" ${sendOff ? html`disabled` : ""}>${sending ? "Sending a new code…" : "Send a new code"}</button>
      <button type="button" class="linkbtn" id="other-email" ${sending || verifying ? html`disabled` : ""}>Use a different email</button>
    </div>
  </form>`.value;
      const input = $<HTMLInputElement>(host, "#code");
      input.addEventListener("input", () => {
        code = cleanCode(input.value);
        if (input.value !== code) input.value = code;
      });
      // Pasting "123 456" or "123-456" from the email works: keep the digits.
      input.addEventListener("paste", (e) => {
        e.preventDefault();
        code = cleanCode((e.clipboardData?.getData("text") ?? "") || "");
        input.value = code;
      });
      $(host, "#code-form").addEventListener("submit", (e) => {
        e.preventDefault();
        void verify();
      });
      $(host, "#resend").addEventListener("click", () => void send());
      $(host, "#other-email").addEventListener("click", () => {
        code = "";
        dispatch({ type: "change_email" }, "email");
      });
    }
    if (focus) {
      const el = host.querySelector<HTMLInputElement | HTMLButtonElement>(focus);
      el?.focus();
      if (el instanceof HTMLInputElement && focus === "#code") el.select();
      focus = "";
    }
  }

  function dispatch(a: SignInAction, focusAfter = ""): void {
    if (gone) return;
    s = reduceSignIn(s, a);
    focus = focusAfter;
    paint();
  }

  async function send(): Promise<void> {
    if (!canSend(s) || waiting()) return;
    const email = s.email.trim();
    dispatch({ type: "send" }, "");
    if (s.phase !== "sending") return paintFocus(s.sent ? "#code" : "#email");
    try {
      const r = await ctx.bridge.request<{ message: string; email: string }>("auth.request_code", { email });
      code = "";
      dispatch({ type: "sent", message: r.message, email: r.email }, "#code");
    } catch (e) {
      const failure = failureOf(e);
      if (failure.kind === "too_many_codes" && failure.waitSeconds !== null) {
        startedAt = Date.now();
        waitUntil = startedAt + failure.waitSeconds * 1000;
        clearTimeout(timer);
        timer = setTimeout(paint, failure.waitSeconds * 1000 + 50);
      }
      dispatch({ type: "send_failed", failure }, s.sent ? "#code" : "#email");
    }
  }

  function paintFocus(sel: string): void {
    host.querySelector<HTMLElement>(sel)?.focus();
  }

  async function verify(): Promise<void> {
    dispatch({ type: "verify", code }, "");
    if (s.phase !== "verifying") return paintFocus("#code");
    try {
      const status = await ctx.bridge.request<AuthStatus>("auth.verify_code", { email: s.email, code });
      ctx.auth.set(status);
      if (gone) return;
      dispatch({ type: "verified" });
      void ctx.refreshHours();
      if (!status.remembered && status.mode === "live") ctx.toast("You're signed in until you close TrueAI. This computer has no secure place to keep the sign-in.");
      ctx.go(next);
    } catch (e) {
      dispatch({ type: "verify_failed", failure: failureOf(e) }, "#code");
    }
  }

  paint();
  return () => {
    gone = true;
    clearTimeout(timer);
  };
};
