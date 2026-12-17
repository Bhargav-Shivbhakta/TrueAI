import type { Ctx, Prefs } from "../ctx";
import { appShell, loading, problem } from "../components/chrome";
import { hoursDialogBody } from "../components/dialogs";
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
  } catch (e) {
    root.innerHTML = appShell(ctx, "settings", problem("We couldn't open Settings", (e as Error).message)).value;
  }
};
