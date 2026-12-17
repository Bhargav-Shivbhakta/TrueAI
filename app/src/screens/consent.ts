import type { Ctx } from "../ctx";
import { permissionRows, mountPermissions } from "../components/permissions";
import { pageShell } from "../components/chrome";
import { hours as fmtHours } from "../lib/format";
import { $, html } from "../lib/html";
import type { Raw } from "../lib/html";
import type { Screen } from "../lib/router";
import { reduceLive } from "../state/live";
import { audioStatus } from "./home";
import { permissionStatus } from "../tauri/platform";

export const consent = (ctx: Ctx): Screen => async (root) => {
  const u = ctx.hours.get().usage;
  let audio: any = null;
  let job = { title: "" };
  let sessionId = "";
  let prep = { statement: ctx.hello.consent_statement };
  try {
    [audio, job, prep] = await Promise.all([
      ctx.bridge.request("audio.check"),
      ctx.bridge.request("job.get"),
      ctx.bridge.request<{ session_id: string; statement: string }>("consent.prepare").then((r) => {
        sessionId = r.session_id;
        return r;
      }),
    ]);
  } catch (e) {
    root.innerHTML = pageShell(ctx, html`<div class="state" role="alert"><h1 style="font-size:28px">We couldn't get ready</h1><p class="lede">${(e as Error).message}</p><div class="actions"><a class="btn" href="#/home">Back to home</a></div></div>`, { back: true }).value;
    return;
  }
  const row = (label: string, value: Raw) => html`<dt class="muted">${label}</dt><dd style="margin:0">${value}</dd>`;
  const audioRow = (p: any) => html`${p.state === "working" || p.state === "problem" ? p.label + " " : ""}${audioStatus(p)}`;
  root.innerHTML = pageShell(
    ctx,
    html`<section class="gate" id="gate" style="max-width:640px;margin:8px auto 0">
  <h1>Ask before you start.</h1>
  <p class="lede">TrueAI listens to the call so it can help you answer. Ask the interviewer if that's all right. In California and many other places, everyone on the call has to agree.</p>
  <label class="agree" for="agree" style="margin-top:30px">
    <input type="checkbox" id="agree">
    <span><span style="font-weight:600;display:block">${prep.statement}</span>
    <span class="small muted">You're responsible for asking. We keep the time you ticked this, never the call.</span></span>
  </label>
  <dl class="status-dl">
    ${row("Interviewer audio", audioRow(audio.interviewer))}
    ${row("Your microphone", audioRow(audio.mic))}
    ${row("Interview", html`${job.title || "Not set yet"}`)}
    ${row("Hours left", html`${!u ? "Not available" : u.has_pass ? `${fmtHours(u.hours_left)} of ${u.hours_total}` : "No pass yet"}`)}
  </dl>
  <div id="perm-host" style="margin-top:22px"></div>
  <p id="start-error" class="small err" role="alert" style="margin:18px 0 0"></p>
  <div style="display:flex;align-items:center;gap:18px;margin-top:20px;padding-top:24px;border-top:1px solid var(--rule);flex-wrap:wrap">
    <button type="button" class="btn start" id="start" disabled aria-describedby="start-hint">Start live session</button>
    <button type="button" class="btn go go-live" id="go" hidden>Start live session</button>
    <span id="start-hint" class="hint small muted" role="status"><span class="hint-off">Tick the box above to start.</span><span class="hint-on" hidden>Ready. You can start now.</span></span>
  </div>
  <p class="small muted" style="margin:18px 0 0">The TrueAI panel shows on your screen and in screen shares. It doesn't hide.</p>
</section>`,
    { back: true },
  ).value;
  const box = $<HTMLInputElement>(root, "#agree");
  const gate = $(root, "#gate");
  const startBtn = $<HTMLButtonElement>(root, "#start");
  const go = $<HTMLButtonElement>(root, "#go");
  const err = $(root, "#start-error");
  const sync = () => {
    gate.classList.toggle("on", box.checked);
    startBtn.hidden = box.checked;
    go.hidden = !box.checked;
    $(root, ".hint-off").hidden = box.checked;
    $(root, ".hint-on").hidden = !box.checked;
  };
  box.addEventListener("change", async () => {
    err.textContent = "";
    try {
      await ctx.bridge.request("consent.record", { session_id: sessionId, confirmed: box.checked });
      sync();
    } catch (e) {
      box.checked = false; // the tick was not saved, so live mode stays locked
      sync();
      err.textContent = (e as Error).message;
    }
  });
  go.addEventListener("click", async () => {
    go.disabled = true;
    err.textContent = "";
    try {
      const r = await ctx.bridge.request<{ hours_left: number }>("live.start", { session_id: sessionId });
      ctx.live.update((s) => reduceLive(s, "live.started", r));
      ctx.go("live");
    } catch (e) {
      err.textContent = (e as Error).message;
      go.disabled = false;
    }
  });
  const perms = await permissionStatus();
  if (permissionRows(perms).some((r) => r.state !== "granted")) await mountPermissions($(root, "#perm-host"), ctx);
};
