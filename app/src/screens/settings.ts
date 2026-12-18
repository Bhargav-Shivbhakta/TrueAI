import type { Ctx, Prefs } from "../ctx";
import { appShell, loading, problem } from "../components/chrome";
import { confirmDialog, hoursDialogBody } from "../components/dialogs";
import { authFlags, failureOf } from "../lib/auth";
import { deleteGuard, deleteRefusal } from "../state/account";
import { dateLabel, money } from "../lib/format";
import { LANGUAGES } from "../components/code-help";
import { mountPermissions } from "../components/permissions";
import { $, html } from "../lib/html";
import type { Screen } from "../lib/router";
import { prettyKeys } from "../tauri/platform";

const MODES: Array<[Prefs["capture_mode"], string, string]> = [
  ["auto", "Follow the interview platform", "Picks a meeting or coding window on its own. Never a plain browser tab."],
  ["pick", "The window I choose", "You pick it in the Live panel."],
  ["whole", "My whole screen", "Includes everything visible. Only if you choose it."],
];

export const settings = (ctx: Ctx): Screen => async (root) => {
  root.innerHTML = appShell(ctx, "settings", loading("Loading your settings")).value;
  try {
    await ctx.refreshHours();
    const [s, opts] = await Promise.all([ctx.bridge.request<{ preferences: Prefs }>("settings.get"), ctx.bridge.request<any>("mock.options")]);
    ctx.prefs.set(s.preferences);
    const p = s.preferences;
    const body = html`<h1>Settings</h1>
    <div class="settings">
      <section aria-labelledby="hours-h" class="sheet pad">${hoursDialogBody(ctx)}</section>
      <section aria-labelledby="acct-h" class="sheet pad" id="account"></section>
      <section aria-labelledby="priv-h" class="sheet pad"><h2 id="priv-h">Privacy</h2>
        <p class="small muted" style="margin:6px 0 0">What TrueAI keeps, what it never keeps, and what happens when you delete your account.</p>
        <p style="margin:10px 0 0"><button type="button" class="il linkbtn" data-privacy>Read the privacy text</button></p></section>
      <section aria-labelledby="cap-h" class="sheet pad"><h2 id="cap-h">Capture and the shortcut</h2>
        <label class="check"><input type="checkbox" id="confirm" ${p.confirm_before_capture ? html`checked` : ""}><span><span style="font-weight:600">Show me the window title before each capture</span><span class="small muted" style="display:block">You confirm which window is captured every time. Recommended.</span></span></label>
        <fieldset class="modes"><legend class="f" style="font-size:14px;font-weight:600;margin-bottom:6px">Which window to capture</legend>
          ${MODES.map(([v, label, sub]) => html`<label class="opt"><input type="radio" name="mode" value="${v}" ${p.capture_mode === v ? html`checked` : ""}><span><span style="font-weight:600">${label}</span><span class="small muted" style="display:block">${sub}</span></span></label>`)}</fieldset>
        <label class="f" style="margin-top:14px;max-width:260px">Language for coding help<select id="lang">${LANGUAGES.map((l) => html`<option ${l === p.language ? html`selected` : ""}>${l}</option>`)}</select></label>
        <p class="small" style="margin:14px 0 0"><span class="muted">Capture shortcut:</span> <kbd>${prettyKeys(ctx.hello.hotkey)}</kbd> <span class="muted">(works only while a live session is open)</span></p>
      </section>
      <section aria-labelledby="mock-h" class="sheet pad"><h2 id="mock-h">Mock interviews</h2>
        <label class="f" style="margin-top:10px;max-width:320px">Your usual interviewer<select id="persona">${opts.personas.map((x: any) => html`<option value="${x.id}" ${x.id === p.interviewer ? html`selected` : ""}>${x.name}, ${x.role}</option>`)}</select></label>
        <p class="small muted" style="margin:10px 0 0">The interviewer is always shown as an AI. Your camera is off unless you turn it on, and it is never recorded.</p></section>
      <section aria-labelledby="perm-h" class="sheet pad"><h2 id="perm-h" style="margin-bottom:10px">Permissions</h2><div id="perm-host"></div></section>
      <section aria-labelledby="about-h" class="sheet pad"><h2 id="about-h">About</h2>
        <p class="small muted" style="margin:6px 0 0">TrueAI ${ctx.hello.version}. ${ctx.hello.demo ? "Demo mode: scripted interviewer, sample profile, no AI calls." : "Connected to the AI services."}</p>
        <p class="small muted" style="margin:6px 0 0">Fonts: Newsreader and Schibsted Grotesk (SIL Open Font License). Interviewer avatars: Microsoft Rocketbox (MIT) with talking-avatar (MIT).</p></section>
    </div>`;
    root.innerHTML = appShell(ctx, "settings", body).value;
    const save = (changes: Partial<Prefs>) => {
      ctx.prefs.update((x) => ({ ...x, ...changes }));
      void ctx.bridge.request("settings.set", { changes });
    };
    $(root, "#confirm").addEventListener("change", (e) => save({ confirm_before_capture: (e.target as HTMLInputElement).checked }));
    root.querySelectorAll<HTMLInputElement>('input[name="mode"]').forEach((r) => r.addEventListener("change", () => save({ capture_mode: r.value as Prefs["capture_mode"] })));
    $(root, "#lang").addEventListener("change", (e) => save({ language: (e.target as HTMLSelectElement).value }));
    $(root, "#persona").addEventListener("change", (e) => save({ interviewer: (e.target as HTMLSelectElement).value }));
    await mountPermissions($(root, "#perm-host"), ctx);
    const acct = $(root, "#account");
    const paintAccount = () => {
      const a = ctx.auth.get();
      acct.innerHTML = a.signed_in
        ? html`<h2 id="acct-h">Account</h2>
          <p style="margin:8px 0 0">Signed in as <strong style="font-weight:600;overflow-wrap:anywhere">${a.email}</strong>.</p>
          ${a.mode === "live" && !a.remembered ? html`<p class="small muted" style="margin:6px 0 0">You'll be signed out when you close TrueAI: this computer has no secure place to keep the sign-in.</p>` : html`<p class="small muted" style="margin:6px 0 0">Your sign-in is kept in your computer's own secure store, not in a file.</p>`}
          <div class="acct-actions"><button type="button" class="btn" id="sign-out">Sign out</button><button type="button" class="btn danger" id="delete-acct">Delete account…</button></div>
          <p id="acct-status" class="small" role="status" style="margin:12px 0 0"></p>`.value
        : html`<h2 id="acct-h">Account</h2>
          <p style="margin:8px 0 0">You're not signed in. The pass and the free mock interview need an account.</p>
          <div class="acct-actions"><a class="btn go" href="#/signin?next=settings">Sign in</a></div>`.value;
      acct.querySelector("#sign-out")?.addEventListener("click", () => void signOut());
      acct.querySelector("#delete-acct")?.addEventListener("click", () => void deleteAccount());
    };
    const say = (text: string, bad = false) => {
      const el = acct.querySelector<HTMLElement>("#acct-status");
      if (el) {
        el.textContent = text;
        el.className = bad ? "small err" : "small";
        el.setAttribute("role", bad ? "alert" : "status");
      }
    };
    async function signOut(): Promise<void> {
      const b = $<HTMLButtonElement>(acct, "#sign-out");
      b.disabled = true;
      authFlags.selfInitiated = true;
      try {
        const r = await ctx.bridge.request<{ server_notified: boolean }>("auth.sign_out");
        ctx.toast(r.server_notified ? "You're signed out." : "You're signed out on this computer. We couldn't reach TrueAI to end the session there; it ends by itself.");
        await ctx.refreshAuth();
        void ctx.refreshHours();
        ctx.go("signin?next=home");
      } catch (e) {
        b.disabled = false;
        authFlags.selfInitiated = false;
        say(failureOf(e).message, true);
      }
    }
    async function deleteAccount(): Promise<void> {
      const guard = deleteGuard(ctx.hours.get().usage, ctx.hours.get().refund);
      if (guard.kind === "blocked") return blocked("You still have an open pass. Ask for your refund first (it ends the pass and shows you the amount), then delete your account.");
      if (guard.kind === "refund_first") {
        return blocked(`You can still get a refund of ${money(guard.amountUsd)}${guard.until ? ` until ${dateLabel(guard.until)}` : ""}. Ask for your refund first, then delete your account.`);
      }
      const ok = await confirmDialog({
        title: "Delete your TrueAI account?",
        body: html`<p>This can't be undone.</p>
          <dl class="del-list">
            <dt>Deleted from TrueAI's servers</dt><dd>Your email address, sign-in sessions, passes and hours.</dd>
            <dt>Kept by TrueAI</dt><dd>Payment records, without any link to you, because tax law requires them. Also a one-way code made from your email address, only to stop a second free mock interview.</dd>
            <dt>Kept on this computer</dt><dd>Your profile, projects and past sessions. TrueAI's servers never had a copy.</dd>
          </dl>
          <p class="small" style="margin:0"><button type="button" class="il linkbtn" data-privacy>Read the privacy text</button></p>`,
        confirm: "Delete my account",
        cancel: "Keep my account",
        danger: true,
      });
      if (!ok) return;
      const b = $<HTMLButtonElement>(acct, "#delete-acct");
      b.disabled = true;
      say("Deleting your account…");
      authFlags.selfInitiated = true;
      try {
        await ctx.bridge.request("account.delete", {}, 60_000);
        ctx.toast("Your account is deleted.");
        await ctx.refreshAuth();
        void ctx.refreshHours();
        ctx.go("pass");
      } catch (e) {
        b.disabled = false;
        authFlags.selfInitiated = false;
        const why = deleteRefusal(failureOf(e));
        if (why.kind === "refund") blocked(why.message);
        else if (why.kind === "payment") waitForPayment(why.message, why.note);
        else say(why.message, true);
      }
    }
    /** A payment is still going through: say so, and that it's a wait, not something to fix. No refund link. */
    function waitForPayment(message: string, note: string): void {
      const el = acct.querySelector<HTMLElement>("#acct-status");
      if (!el) return;
      el.className = "small";
      el.setAttribute("role", "alert");
      el.innerHTML = html`${message} <span class="muted">${note}</span>`.value;
    }
    /** The backend (or the hours we already know) says an open pass blocks deletion: show why, and the way out. */
    function blocked(message: string): void {
      const el = acct.querySelector<HTMLElement>("#acct-status");
      if (!el) return;
      el.className = "small";
      el.setAttribute("role", "alert");
      el.innerHTML = html`${message} <button type="button" class="il linkbtn" data-open-hours>Request my refund</button>`.value;
    }
    paintAccount();
    return ctx.auth.subscribe(paintAccount);
  } catch (e) {
    root.innerHTML = appShell(ctx, "settings", problem("We couldn't open Settings", (e as Error).message)).value;
  }
};
