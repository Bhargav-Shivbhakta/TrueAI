import type { Ctx } from "../ctx";
import { renderPoints } from "../components/answer";
import { loading, pageShell, problem } from "../components/chrome";
import { confirmDialog } from "../components/dialogs";
import { $, esc, html } from "../lib/html";
import { parsePoints } from "../lib/points";
import type { Screen } from "../lib/router";

interface Q {
  time: string;
  text: string;
  gap: boolean;
  status: string;
  add_to?: { id: string; name: string } | null;
}
interface MockAnswer {
  index: number;
  question: string;
  answer: string;
  feedback: string[];
  stronger_answer: string | null;
  unsourced: string[];
  metrics: Record<string, number | string | null>;
}
export interface DebriefData {
  id: string;
  kind: "live" | "mock";
  title: string;
  lede: string;
  questions: Q[];
  next_steps: string[];
  transcript: { speaker: string; text: string }[];
  coding_requests: number;
  mock: null | { overall: string; summary: Record<string, number | null>; ended_reason: string; feedback_source: string; answers: MockAnswer[] };
}

const SHOWN = 5;

export const debrief = (ctx: Ctx): Screen => async (root, params) => {
  const shell = (body: ReturnType<typeof html>) => (root.innerHTML = pageShell(ctx, body, { back: true }).value);
  shell(loading("Opening the debrief"));
  let d: DebriefData;
  try {
    d = await ctx.bridge.request<DebriefData>("sessions.get", { id: params[0] }, 60_000);
  } catch (e) {
    shell(problem("We couldn't open that debrief", (e as Error).message, html`<a class="btn" href="#/sessions">Past sessions</a>`));
    return;
  }
  let all = false;
  const qRow = (q: Q) => html`<div class="m"><div class="src">${q.time}</div><div class="txt"><p class="serif" style="margin:0;font-size:18px">${q.text}</p>
    ${q.gap
      ? html`<div class="flag small" style="margin-top:8px;display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap">${q.status}${q.add_to ? html`<a class="tl" href="#/projects/${q.add_to.id}" style="color:var(--ochre);font-weight:600;white-space:nowrap">Add to ${q.add_to.name}</a>` : ""}</div>`
      : html`<div class="small ok" style="margin-top:4px">${q.status}</div>`}</div></div>`;

  const mockSection = d.mock
    ? html`<h2 style="margin:40px 0 14px">How your answers went</h2>
      ${d.mock.feedback_source === "rules" ? html`<p class="small muted" style="margin-top:-6px">The AI review wasn't available, so this feedback comes from simple counts of pace, fillers and examples.</p>` : ""}
      <div style="display:flex;flex-direction:column;gap:14px">${d.mock.answers.map((a) => html`<details class="ans"><summary><span class="serif" style="font-size:18px">${a.question}</span></summary>
        <div class="ans-body"><p style="margin:0 0 8px"><strong>What you said:</strong> <span class="serif">${a.answer || "Nothing was heard for this question."}</span></p>
        ${a.feedback.map((f) => html`<p style="margin:0 0 8px">${f}</p>`)}
        ${a.stronger_answer ? html`<div class="small muted" style="margin:10px 0 6px">A stronger answer, built only from your profile:</div>${renderPoints(parsePoints(a.stronger_answer, a.unsourced))}` : ""}
        </div></details>`)}</div>`
    : "";
  const steps = d.next_steps.length ? d.next_steps : ["No gaps were found. Run a mock interview to keep sharp."];
  shell(html`<div style="display:grid;grid-template-columns:minmax(0,1fr) 300px;gap:64px;align-items:start">
  <section>
    <h1>${d.title}</h1>
    <p class="lede">${d.lede}</p>
    <h2 style="margin:40px 0 14px">What they asked</h2>
    <div id="qs" style="display:flex;flex-direction:column;gap:20px;--mw:64px"></div>
    <button type="button" class="small tl linkbtn" id="more" style="margin-top:14px;font-weight:600" hidden></button>
    ${d.questions.length ? "" : html`<p class="muted">No questions were picked up in this session.</p>`}
    ${mockSection}
  </section>
  <aside style="padding-top:8px">
    <h2>Before your next session</h2>
    <ul class="serif" style="margin:12px 0 0;padding-left:18px;font-size:17px;line-height:1.5;display:flex;flex-direction:column;gap:6px">${steps.map((s) => html`<li>${s}</li>`)}</ul>
    <a class="btn go" href="#/mock/setup" style="margin-top:20px;width:100%">Practice these</a>
    <h2 style="margin-top:40px">Transcript</h2>
    <p class="small muted" style="margin:4px 0 10px">Saved on this computer only.</p>
    <div style="display:flex;flex-direction:column">
      <button type="button" class="row rowbtn" id="open-tr">Open the transcript</button>
      <button type="button" class="row rowbtn" id="export">Export as a text file</button>
      <button type="button" class="row rowbtn" id="delete" style="color:var(--red);border-bottom:1px solid var(--rule)">Delete this session</button>
    </div>
    <p id="deb-status" class="small" role="status" style="margin-top:10px"></p>
  </aside>
</div>`);
  const list = $(root, "#qs");
  const more = $<HTMLButtonElement>(root, "#more");
  const draw = () => {
    list.innerHTML = html`${(all ? d.questions : d.questions.slice(0, SHOWN)).map(qRow)}`.value;
    more.hidden = d.questions.length <= SHOWN;
    more.textContent = all ? "Show fewer questions" : `Show all ${d.questions.length} questions`;
    more.setAttribute("aria-expanded", String(all));
  };
  draw();
  more.addEventListener("click", () => {
    all = !all;
    draw();
  });
  const status = $(root, "#deb-status");
  $(root, "#open-tr").addEventListener("click", () => {
    const dlg = document.createElement("dialog");
    dlg.className = "dlg wide";
    dlg.setAttribute("aria-labelledby", "tr-h");
    dlg.innerHTML = `<div class="dlg-body"><h2 id="tr-h">Transcript</h2><div class="tr" tabindex="0">${
      d.transcript.length
        ? d.transcript.map((t) => `<p><strong>${t.speaker === "interviewer" ? "Interviewer" : "You"}:</strong> <span class="serif">${esc(t.text)}</span></p>`).join("")
        : "<p class='muted'>Nothing was transcribed in this session.</p>"
    }</div></div><div class="dlg-actions"><button type="button" class="btn" data-close>Close</button></div>`;
    document.body.appendChild(dlg);
    dlg.addEventListener("click", (e) => {
      if ((e.target as HTMLElement).closest("[data-close]") || e.target === dlg) {
        dlg.close();
        dlg.remove();
      }
    });
    dlg.addEventListener("cancel", () => dlg.remove());
    dlg.showModal();
  });
  $(root, "#export").addEventListener("click", async () => {
    try {
      const r = await ctx.bridge.request<{ path: string }>("sessions.export", { id: d.id });
      status.className = "small ok";
      status.textContent = `Saved to ${r.path}`;
    } catch (e) {
      status.className = "small err";
      status.textContent = (e as Error).message;
    }
  });
  $(root, "#delete").addEventListener("click", async () => {
    const ok = await confirmDialog({
      title: "Delete this session?", message: "The debrief and transcript are removed from this computer. This can't be undone.", confirm: "Delete session", danger: true,
    });
    if (!ok) return;
    try {
      await ctx.bridge.request("sessions.delete", { id: d.id });
      ctx.toast("Session deleted.");
      ctx.go("home");
    } catch (e) {
      status.className = "small err";
      status.textContent = (e as Error).message;
    }
  });
};
