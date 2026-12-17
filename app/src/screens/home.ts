import type { Ctx } from "../ctx";
import { appShell, loading, problem } from "../components/chrome";
import { hours as fmtHours, plural, dateLabel } from "../lib/format";
import { type Raw, html } from "../lib/html";
import type { Screen } from "../lib/router";

interface AudioPart {
  state: "working" | "problem" | "unknown" | "unavailable";
  label: string;
  message: string;
}
interface Home {
  name: string;
  has_profile: boolean;
  account_email: string;
  job_title: string;
  usage: { has_pass: boolean; hours_total: number; hours_left: number; pass_ends: string | null } | null;
  usage_error: string | null;
  projects: { total: number; confirmed: number; needs: { id: string; name: string; count: number }[] };
  audio: { interviewer: AudioPart; mic: AudioPart };
  expected_questions: string[];
  recent: { id: string; title: string; label: string }[];
}

export function greeting(hour: number, name: string): string {
  const part = hour < 5 ? "Good evening" : hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
  return name ? `${part}, ${name}.` : `${part}.`;
}

export function audioStatus(a: AudioPart): Raw {
  if (a.state === "working") return html`<span class="ok small">Working</span>`;
  if (a.state === "problem") return html`<span class="small err">${a.message || "Not working"}</span>`;
  if (a.state === "unavailable") return html`<span class="small" style="color:var(--ochre)">${a.label}</span>`;
  return html`<span class="small muted">Checked when you start</span>`;
}

export const home = (ctx: Ctx): Screen => async (root) => {
  root.innerHTML = appShell(ctx, "home", loading("Loading your home screen")).value;
  let h: Home;
  try {
    h = await ctx.bridge.request<Home>("home.get");
    void ctx.refreshHours();
  } catch (e) {
    root.innerHTML = appShell(ctx, "home", problem("We couldn't open your home screen", (e as Error).message, html`<a class="btn" href="#/home" id="retry">Try again</a>`)).value;
    root.querySelector("#retry")?.addEventListener("click", (ev) => {
      ev.preventDefault();
      void ctx.go("home");
      location.reload();
    });
    return;
  }
  const needs = h.projects.needs;
  const ready = needs.length === 0 && h.has_profile
    ? "You're ready."
    : h.has_profile
      ? `${needs.length === 1 ? "One project" : plural(needs.length, "project")} left to confirm and you're ready.`
      : "Add your resume to get started.";
  const u = h.usage;
  const pct = u?.hours_total ? Math.round((u.hours_left / u.hours_total) * 100) : 0;
  const questions = h.expected_questions.length
    ? html`<ol class="serif" style="margin:0;padding-left:22px;font-size:18px;line-height:1.5;display:flex;flex-direction:column;gap:8px">${h.expected_questions.map((q) => html`<li>${q}</li>`)}</ol>`
    : html`<p class="muted" style="margin:0">Likely questions show up here once your projects are confirmed and you've added the job.</p>`;
  const recent = h.recent.length
    ? html`<div style="margin-top:14px">${h.recent.map((r, i) => html`<a class="row" href="#/debrief/${r.id}" style="text-decoration:none;${i === h.recent.length - 1 ? "border-bottom:1px solid var(--rule)" : ""}"><span><span style="font-weight:600">${r.title}</span><br><span class="small muted">${r.label}</span></span><span class="small" style="font-weight:600;text-decoration:underline">Debrief</span></a>`)}</div>`
    : html`<p class="muted" style="margin:14px 0 0">No sessions yet. A free mock interview is a good first one.</p>`;
  const body = html`<div style="display:flex;justify-content:space-between;align-items:flex-end;gap:24px;flex-wrap:wrap">
      <div><h1>${greeting(new Date().getHours(), h.name)}</h1>
      <p class="lede" style="margin-top:10px">${h.job_title ? `${h.job_title}. ` : ""}${ready}</p></div>
      <div style="display:flex;gap:12px;flex-wrap:wrap">${h.has_profile && u && !u.has_pass
        ? html`<a class="btn go" href="#/mock/setup?free=1">Try a free mock interview</a><a class="btn" href="#/pass">See the pass</a>`
        : h.has_profile
        ? html`<a class="btn go" href="#/consent">Start live session</a><a class="btn" href="#/mock/setup">Run a mock for this job</a>`
        : html`<a class="btn go" href="#/profile">Add your resume</a><a class="btn" href="#/mock/setup?free=1">Try a free mock interview</a>`}</div>
    </div>
    <div class="tiles">
      <div class="tile">
        <div class="small muted">Hours left</div>
        ${u && !u.has_pass
          ? html`<div style="font-size:22px;font-weight:600;margin-top:2px">No pass yet</div>
        <div class="small muted" style="margin-top:8px">Live sessions need a pass. Your free mock interview doesn't. <a class="il" href="#/pass" style="font-weight:600">See the pass</a></div>`
          : u
          ? html`<div style="font-size:30px;font-weight:600;letter-spacing:-0.02em;margin-top:2px">${fmtHours(u.hours_left)} <span class="small muted" style="font-weight:400">of ${u.hours_total}</span></div>
        <div class="bar" aria-hidden="true" style="width:100%;margin-top:10px"><i style="width:${pct}%"></i></div>
        <div class="small muted" style="margin-top:8px">${u.pass_ends ? `Pass ends ${dateLabel(u.pass_ends)}.` : "No active pass."} <button type="button" class="il linkbtn" data-open-hours>How refunds work</button></div>`
          : html`<div class="small" style="margin-top:6px;color:var(--ochre)">${h.usage_error || "We couldn't load your hours."}</div><div class="small muted" style="margin-top:8px"><button type="button" class="il linkbtn" data-open-hours>How refunds work</button></div>`}
      </div>
      <div class="tile mid">
        <div class="small muted">Profile</div>
        <div style="font-size:30px;font-weight:600;letter-spacing:-0.02em;margin-top:2px">${h.projects.confirmed} <span class="small muted" style="font-weight:400">of ${plural(h.projects.total, "project")} confirmed</span></div>
        <div class="small" style="margin-top:10px;color:var(--ochre)">${needs.length ? html`${needs[0].name} has ${plural(needs[0].count, "thing")} to confirm. <a class="il" href="#/projects/${needs[0].id}" style="color:var(--ochre);font-weight:600">Review</a>` : h.projects.total ? html`<span class="ok">Everything is confirmed.</span>` : html`<a class="il" href="#/projects" style="color:var(--ochre);font-weight:600">Add a project</a>`}</div>
      </div>
      <div class="tile last">
        <div class="small muted">Audio</div>
        <div class="audio-row"><span>Interviewer, from computer sound</span>${audioStatus(h.audio.interviewer)}</div>
        <div class="audio-row"><span>You, from your microphone</span>${audioStatus(h.audio.mic)}</div>
        <div class="small muted" style="margin-top:8px">Headphones keep the two voices apart.</div>
      </div>
    </div>
    <div class="cols">
      <section><h2>Questions to expect</h2><p class="small muted" style="margin:4px 0 12px">From the job description and your projects</p>${questions}</section>
      <section><h2>Recent sessions</h2>${recent}</section>
    </div>`;
  root.innerHTML = appShell(ctx, "home", body, h.account_email).value;
};
