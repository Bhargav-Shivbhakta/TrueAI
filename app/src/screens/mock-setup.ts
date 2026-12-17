import type { Ctx } from "../ctx";
import { loading, pageShell, problem } from "../components/chrome";
import { MicError, MicStreamer } from "../audio/mic";
import { $, esc, html } from "../lib/html";
import type { Screen } from "../lib/router";
import { type Os, guessOs, openSystemSettings } from "../tauri/platform";
import { reduceMock } from "../state/mock";
import { openDevices } from "./mock-session";
import { bridgeMicSender } from "./mic-sender";

interface Options {
  groups: { title: string; areas: { slug: string; title: string }[] }[];
  levels: string[];
  rounds: string[];
  free_minutes: number;
  personas: { id: string; name: string; role: string; avatar: string }[];
  free_used: boolean;
  verified: boolean;
  demo: boolean;
  default_persona: string;
}

const LEVEL = { intern: "Intern", junior: "Junior", mid: "Mid-level", senior: "Senior" } as Record<string, string>;
const ROUND = { behavioral: "Behavioral", technical: "Technical", mixed: "Mixed", live_coding: "Live coding" } as Record<string, string>;

export const mockSetup = (ctx: Ctx): Screen => async (root, _p, query) => {
  const shell = (body: ReturnType<typeof html>) => (root.innerHTML = pageShell(ctx, body, { back: true }).value);
  shell(loading("Getting your mock interview ready"));
  let o: Options;
  try {
    o = await ctx.bridge.request<Options>("mock.options");
    await ctx.refreshHours();
  } catch (e) {
    shell(problem("We couldn't set up a mock interview", (e as Error).message, html`<a class="btn" href="#/home">Back to home</a>`));
    return;
  }
  const hoursLeft = ctx.hours.get().usage?.hours_left ?? 0;
  const hasPass = hoursLeft > 0;
  const wantsFree = query.get("free") === "1" || !hasPass;
  const freeAvailable = !o.free_used;
  const useFree = wantsFree ? freeAvailable : false;
  let blocked = "";
  if (wantsFree && !freeAvailable) blocked = "You've already used your free mock interview. With a pass, mock interviews are included and count toward its 50 hours.";
  const persona = o.default_persona;
  const groups = o.groups.map((g) => html`<optgroup label="${g.title}">${g.areas.map((a) => html`<option value="${a.slug}" ${a.slug === "software" ? html`selected` : ""}>${a.title}</option>`)}</optgroup>`);
  shell(html`<section style="max-width:720px;margin:8px auto 0">
  <h1>${useFree ? `Try a free ${o.free_minutes}-minute mock interview.` : "Run a mock interview."}</h1>
  <p class="lede">An AI interviewer asks you real questions out loud and listens to your answers. At the end you get a debrief with what worked and a stronger version of each answer. ${useFree ? "No card needed." : "Included with your pass; the time counts toward its 50 hours."}</p>
  ${o.demo ? html`<p class="demo-note small" role="note">Demo mode: the interviewer is scripted and silent, so you read the questions instead of hearing them.</p>` : ""}
  ${blocked ? html`<div class="flag" role="alert" style="margin-top:22px"><strong>${blocked}</strong> <a href="#/pass" style="color:var(--ochre);font-weight:600">See the pass</a></div>` : ""}
  <form id="setup" style="margin-top:28px;display:flex;flex-direction:column;gap:18px">
    <label class="f">Job area<select id="area">${groups}</select></label>
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:16px">
      <label class="f">Level<select id="level">${o.levels.map((l) => html`<option value="${l}" ${l === "mid" ? html`selected` : ""}>${LEVEL[l] ?? l}</option>`)}</select></label>
      <label class="f">Kind of interview<select id="round">${o.rounds.map((r) => html`<option value="${r}">${ROUND[r] ?? r}</option>`)}</select></label>
    </div>
    <fieldset class="personas"><legend class="f" style="font-size:14px;font-weight:600;margin-bottom:8px">Your interviewer <span class="muted" style="font-weight:400">(always shown as an AI)</span></legend>
      <div class="persona-grid">${o.personas.map((p) => html`<label class="opt"><input type="radio" name="persona" value="${p.id}" ${p.id === persona ? html`checked` : ""}><span><span style="font-weight:600">${p.name}</span><span class="small muted" style="display:block">${p.role}</span></span></label>`)}</div></fieldset>
    <div class="qv"><label for="jd">Job description <span class="muted fh">(optional)</span></label><span id="jd-h" class="small muted fh">Paste it and some questions will come from it.</span><textarea id="jd" aria-describedby="jd-h"></textarea></div>
    <div class="flag" style="background:var(--green-soft);color:var(--ink)"><strong>${useFree ? o.free_minutes : "Up to 15"} minutes.</strong> Your microphone is on while it runs, so answer out loud. Your camera stays off unless you turn it on. No audio or video is saved; what you said is written down on this computer for your debrief.</div>
    <p id="setup-error" class="small err" role="alert" style="margin:0"></p>
    <div style="display:flex;gap:12px;flex-wrap:wrap"><button type="submit" class="btn go" id="begin" ${blocked ? html`disabled` : ""}>Start the interview</button><a class="btn" href="#/home">Not now</a></div>
  </form>
</section>`);
  const err = $(root, "#setup-error");
  $(root, "#setup").addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = $<HTMLButtonElement>(root, "#begin");
    btn.disabled = true;
    err.textContent = "";
    const checked = root.querySelector<HTMLInputElement>('input[name="persona"]:checked');
    let mic: MicStreamer | null = null;
    try {
      if (!o.demo) {
        mic = new MicStreamer();
        await mic.start(bridgeMicSender(ctx));
      }
      const devs = openDevices(ctx, mic);
      await devs.audio.resume();
      const r = await ctx.bridge.request("mock.start", {
        area: $<HTMLSelectElement>(root, "#area").value, level: $<HTMLSelectElement>(root, "#level").value,
        round: $<HTMLSelectElement>(root, "#round").value, persona: checked?.value ?? persona, free: useFree,
        minutes: o.free_minutes, job_description: $<HTMLTextAreaElement>(root, "#jd").value,
      }, 90_000);
      ctx.mock.update((s) => reduceMock(s, "mock.started", r));
      ctx.go("mock/run");
    } catch (ex) {
      mic?.stop();
      btn.disabled = false;
      if (ex instanceof MicError) {
        err.innerHTML = esc(ex.message);
        if (ex.problem === "denied") {
          const os: Os = guessOs();
          err.insertAdjacentHTML("beforeend", ` <button type="button" class="linkbtn" id="open-priv">Open privacy settings</button>`);
          root.querySelector("#open-priv")?.addEventListener("click", () => void openSystemSettings(os, "microphone"));
        }
      } else {
        err.textContent = (ex as Error).message;
      }
    }
  });
};
