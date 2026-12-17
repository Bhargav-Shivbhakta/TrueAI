import type { Ctx } from "../ctx";
import { loading, pageShell, problem } from "../components/chrome";
import { $, html } from "../lib/html";
import type { Screen } from "../lib/router";

interface Job {
  title: string;
  description: string;
  description_lines: number;
  views: { key: string; label: string; hint: string; text: string }[];
}

export const views = (ctx: Ctx): Screen => async (root) => {
  const step = { n: 4, label: "the job and your views", pct: 80 };
  const shell = (body: ReturnType<typeof html>) => (root.innerHTML = pageShell(ctx, body, { step }).value);
  shell(loading("Loading"));
  let job: Job;
  try {
    job = await ctx.bridge.request<Job>("job.get");
  } catch (e) {
    shell(problem("We couldn't open this page", (e as Error).message, html`<a class="btn" href="#/home">Back to home</a>`));
    return;
  }
  const fields = job.views.map((v) =>
    v.hint
      ? html`<div class="qv"><label for="v-${v.key}">${v.label}</label><span id="v-${v.key}-h" class="small muted fh">${v.hint}</span><textarea id="v-${v.key}" data-key="${v.key}" aria-describedby="v-${v.key}-h">${v.text}</textarea></div>`
      : html`<label class="qv">${v.label}<textarea data-key="${v.key}">${v.text}</textarea></label>`,
  );
  shell(html`<div style="display:grid;grid-template-columns:minmax(0,1fr) 300px;gap:56px;align-items:start">
  <section>
    <h1>Tell us what you think, once.</h1>
    <p class="lede">Interviewers ask why you want the job and what you're good at. Answer here in your own words. TrueAI drafts from this during the call, never from guesses.</p>
    <label class="f" style="margin-top:30px">The job<input type="text" id="job-title" value="${job.title}" placeholder="For example, Backend engineer, payments team, Acme"></label>
    <p class="small muted" style="margin:6px 0 0">${job.description_lines ? `Job description added. ${job.description_lines} lines, used for likely questions.` : "No job description yet. Add one and TrueAI can guess the questions."} <button type="button" class="il linkbtn" id="jd-toggle">${job.description_lines ? "Change it" : "Add it"}</button></p>
    <div id="jd-box" hidden style="margin-top:10px"><label class="qv" for="jd">Paste the job description</label><textarea id="jd" style="min-height:160px">${job.description}</textarea></div>
    <div style="display:flex;flex-direction:column;gap:18px;margin-top:30px">${fields}</div>
  </section>
  <aside style="padding-top:6px;display:flex;flex-direction:column;gap:12px">
    <button class="btn go" id="save">Save and continue</button>
    <a class="btn" href="#/home">Skip for now</a>
    <p id="views-status" class="small" role="status" style="margin:0"></p>
    <div style="margin-top:18px;border-top:1px solid var(--rule);padding-top:16px">
      <h2 style="font-size:16px">How TrueAI answers</h2>
      <dl style="margin:12px 0 0;display:flex;flex-direction:column;gap:12px;font-size:14px">
        <div><dt style="font-weight:600">Field questions</dt><dd class="muted" style="margin:2px 0 0">A full answer from general knowledge, marked as such.</dd></div>
        <div><dt style="font-weight:600">"How would you…"</dt><dd class="muted" style="margin:2px 0 0">A clear approach, plus a real story of yours if one fits.</dd></div>
        <div><dt style="font-weight:600">"Why do you…"</dt><dd class="muted" style="margin:2px 0 0">Drafted from what you write on this page.</dd></div>
        <div><dt style="font-weight:600">"Tell me about a time…"</dt><dd class="muted" style="margin:2px 0 0">Only your resume and projects. If it isn't there, an honest line instead.</dd></div>
      </dl>
    </div>
  </aside>
</div>`);
  const box = $(root, "#jd-box");
  $(root, "#jd-toggle").addEventListener("click", () => {
    box.hidden = !box.hidden;
    if (!box.hidden) $<HTMLTextAreaElement>(root, "#jd").focus();
  });
  $(root, "#save").addEventListener("click", async () => {
    const status = $(root, "#views-status");
    const title = $<HTMLInputElement>(root, "#job-title").value.trim();
    if (!title) {
      status.className = "small err";
      status.textContent = "Write the job first, for example “Backend engineer at Acme”.";
      $<HTMLInputElement>(root, "#job-title").focus();
      return;
    }
    const views: Record<string, string> = {};
    root.querySelectorAll<HTMLTextAreaElement>("textarea[data-key]").forEach((t) => (views[t.dataset.key!] = t.value));
    try {
      await ctx.bridge.request("job.save", { title, views, ...(box.hidden ? {} : { description: $<HTMLTextAreaElement>(root, "#jd").value }) });
      ctx.go("home");
    } catch (e) {
      status.className = "small err";
      status.textContent = (e as Error).message;
    }
  });
};
