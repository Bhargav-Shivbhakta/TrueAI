import type { Ctx } from "../ctx";
import { loading, pageShell, problem } from "../components/chrome";
import { $, $$, html } from "../lib/html";
import type { Screen } from "../lib/router";
import { plural } from "../lib/format";

interface Need {
  question: string;
  hint: string;
  placeholder: string;
  options: string[] | null;
  answer: string;
}
export interface Project {
  id: string;
  name: string;
  one_liner: string;
  read_line: string;
  status: string;
  confirmed: boolean;
  needs_count: number;
  unanswered: number;
  facts: { src: string; label: string; text: string }[];
  needs: Need[];
  questions: string[];
}

export const projects = (ctx: Ctx): Screen => async (root, params) => {
  const step = { n: 3, label: "your projects", pct: 60 };
  let alive = true;
  const shell = (body: ReturnType<typeof html>) => (root.innerHTML = pageShell(ctx, body, { step }).value);

  const load = async () => {
    shell(loading("Loading your projects"));
    try {
      const { projects: list } = await ctx.bridge.request<{ projects: Project[] }>("projects.list");
      if (alive) render(list);
    } catch (e) {
      shell(problem("We couldn't open your projects", (e as Error).message, html`<button class="btn" id="retry">Try again</button>`));
      root.querySelector("#retry")?.addEventListener("click", () => void load());
    }
  };

  function render(list: Project[]) {
    if (!list.length) {
      shell(html`<section style="max-width:640px"><h1>Add your first project.</h1>
        <p class="lede">Paste a GitHub link or choose a project folder. TrueAI reads the code and your own commits, and shows you what it found. Nothing counts until you confirm it.</p>
        <div style="margin-top:26px"><button class="btn go" id="add">Add a repo or folder</button></div></section>`);
      $(root, "#add").addEventListener("click", () => addDialog());
      return;
    }
    const sel = list.find((p) => p.id === params[0]) ?? list.find((p) => !p.confirmed) ?? list[0];
    const needing = list.filter((p) => !p.confirmed).length;
    const nav = list.map((p, i) => {
      const cur = p.id === sel.id;
      const last = i === list.length - 1;
      return html`<a href="#/projects/${p.id}" ${cur ? html`aria-current="page"` : ""} class="pnav ${cur ? "cur" : ""} ${last ? "last" : ""}"><div style="font-weight:600">${p.name}</div><div class="small ${p.confirmed ? "ok" : ""}" ${p.confirmed ? "" : html`style="color:var(--ochre)"`}>${p.status}</div></a>`;
    });
    const facts = sel.facts.map((f) => html`<div class="m"><div class="src">${f.src}</div><div class="txt ${f.label ? "" : "serif"}" ${f.label ? "" : html`style="font-size:17px"`}>${f.label ? html`<div class="small muted">${f.label}</div><div>${f.text}</div>` : f.text}</div></div>`);
    const needs = sel.needs.length
      ? html`<section aria-labelledby="need-h" class="needs"><h3 id="need-h" style="margin:0;font-size:16px;color:var(--ochre)">We couldn't find these in the code</h3>
        ${sel.needs.map((n, i) => needField(n, i))}</section>`
      : "";
    const qs = sel.questions.length
      ? html`<h3 style="margin:28px 0 8px;font-size:16px">They'll probably ask</h3><ul class="serif qlist">${sel.questions.map((q) => html`<li>${q}</li>`)}</ul>`
      : "";
    shell(html`<div style="display:flex;justify-content:space-between;align-items:flex-end;gap:24px;flex-wrap:wrap">
  <div><h1>Confirm what we found in your projects.</h1>
  <p class="lede">Each fact shows where it came from. ${needing === 0 ? "Everything is confirmed." : sel.confirmed ? `${plural(needing, "project")} still need${needing === 1 ? "s" : ""} you.` : sel.needs_count ? `${sel.needs_count === 1 ? "One thing" : sel.needs_count === 2 ? "Two things" : plural(sel.needs_count, "thing")} on this project need${sel.needs_count === 1 ? "s" : ""} you.` : "Check the facts below."}</p></div>
  <button class="btn" id="add">Add a repo or folder</button>
</div>
<div style="display:grid;grid-template-columns:220px minmax(0,1fr);gap:48px;margin-top:36px;align-items:start">
  <nav aria-label="Projects" style="display:flex;flex-direction:column">${nav}</nav>
  <article class="sheet" style="padding:32px 36px" aria-labelledby="proj-h">
    <h2 id="proj-h" style="font-size:26px;letter-spacing:-0.015em">${sel.name}</h2>
    <p class="serif" style="font-size:18px;margin:6px 0 4px">${sel.one_liner || "No description yet."}</p>
    <p class="small muted" style="margin:0 0 26px">${sel.read_line}</p>
    <div style="display:flex;flex-direction:column;gap:18px">${facts.length ? facts : html`<p class="muted">Nothing was found in the code for this project yet.</p>`}</div>
    ${needs}${qs}
    <p id="proj-status" class="small" role="status" style="margin:18px 0 0"></p>
    <div style="display:flex;gap:12px;margin-top:14px;flex-wrap:wrap"><button class="btn go" id="confirm">${sel.confirmed ? "Confirmed" : `Confirm ${sel.name}`}</button><button class="btn" id="edit">Edit</button></div>
    <form id="edit-form" class="edit-form" hidden>
      <label class="f">What it does, in one sentence<input type="text" id="e-one" value="${sel.one_liner}"></label>
      <label class="f">Your part<input type="text" id="e-role" value="${sel.facts.find((f) => f.label === "Your part")?.text ?? ""}"></label>
      <div style="display:flex;gap:12px"><button class="btn go" type="submit">Save changes</button><button class="btn" type="button" id="e-cancel">Cancel</button></div>
    </form>
  </article>
</div>`);
    wire(sel, list);
  }

  function needField(n: Need, i: number) {
    const id = `need-${i}`;
    const hint = n.hint ? html`<span id="${id}-h" class="small" style="color:var(--ochre)">${n.hint}</span>` : "";
    const describedby = n.hint ? html`aria-describedby="${id}-h"` : "";
    if (n.options) {
      return html`<label class="f" for="${id}" style="color:var(--ochre)">${n.question}</label>${hint}
        <select id="${id}" data-q="${n.question}" ${describedby}><option value="">Choose one</option>${n.options.map((o) => html`<option ${o === n.answer ? html`selected` : ""}>${o}</option>`)}</select>`;
    }
    return html`<div style="display:flex;flex-direction:column;gap:6px"><label class="f" for="${id}" style="color:var(--ochre)">${n.question}</label>${hint}
      <input type="text" id="${id}" data-q="${n.question}" ${describedby} value="${n.answer}" placeholder="${n.placeholder}"></div>`;
  }

  function wire(sel: Project, list: Project[]) {
    const status = $(root, "#proj-status");
    const fail = (e: unknown) => {
      status.className = "small err";
      status.textContent = (e as Error).message;
    };
    $(root, "#add").addEventListener("click", () => addDialog());
    $(root, "#confirm").addEventListener("click", async () => {
      const answers: Record<string, string> = {};
      $$<HTMLInputElement | HTMLSelectElement>(root, "[data-q]").forEach((el) => (answers[el.dataset.q!] = el.value));
      try {
        if (Object.keys(answers).length) await ctx.bridge.request("projects.answer", { id: sel.id, answers });
        await ctx.bridge.request("projects.confirm", { id: sel.id });
        const next = list.find((p) => !p.confirmed && p.id !== sel.id);
        ctx.go(next ? `projects/${next.id}` : "views");
      } catch (e) {
        fail(e);
      }
    });
    const form = $<HTMLFormElement>(root, "#edit-form");
    $(root, "#edit").addEventListener("click", () => {
      form.hidden = !form.hidden;
      if (!form.hidden) $<HTMLInputElement>(root, "#e-one").focus();
    });
    $(root, "#e-cancel").addEventListener("click", () => {
      form.hidden = true;
      $(root, "#edit").focus();
    });
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await ctx.bridge.request("projects.update", {
          id: sel.id, one_liner: $<HTMLInputElement>(root, "#e-one").value, candidate_role: $<HTMLInputElement>(root, "#e-role").value,
        });
        void load();
      } catch (err) {
        fail(err);
      }
    });
  }

  function addDialog() {
    const dlg = document.createElement("dialog");
    dlg.className = "dlg";
    dlg.setAttribute("aria-labelledby", "add-h");
    dlg.innerHTML = `<form method="dialog" class="dlg-form"><div class="dlg-body"><h2 id="add-h">Add a project</h2>
      <p class="small muted">Paste a GitHub link, or the full path of a project folder on this computer. TrueAI reads the code and your own commits. It takes up to a minute.</p>
      <label class="f">GitHub link or folder path<input type="text" id="src" autocomplete="off" placeholder="github.com/you/project"></label>
      <p id="add-status" class="small" role="status" style="margin:10px 0 0"></p></div>
      <div class="dlg-actions"><button type="button" class="btn" data-cancel>Cancel</button><button type="submit" class="btn go" id="add-go">Read it</button></div></form>`;
    document.body.appendChild(dlg);
    const status = $(dlg, "#add-status");
    const close = () => {
      dlg.close();
      dlg.remove();
    };
    $(dlg, "[data-cancel]").addEventListener("click", close);
    dlg.addEventListener("cancel", close);
    $(dlg, "form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const source = $<HTMLInputElement>(dlg, "#src").value.trim();
      if (!source) {
        status.className = "small err";
        status.textContent = "Paste a GitHub link or a folder path first.";
        return;
      }
      status.className = "small muted";
      status.textContent = "Reading the project…";
      ($(dlg, "#add-go") as HTMLButtonElement).disabled = true;
      try {
        const p = await ctx.bridge.request<Project>("projects.add", { source }, 300_000);
        close();
        ctx.go(`projects/${p.id}`);
        void load();
      } catch (err) {
        status.className = "small err";
        status.textContent = (err as Error).message;
        ($(dlg, "#add-go") as HTMLButtonElement).disabled = false;
      }
    });
    dlg.showModal();
    $<HTMLInputElement>(dlg, "#src").focus();
  }

  await load();
  return () => {
    alive = false;
    document.querySelectorAll("dialog.dlg").forEach((d) => d.remove());
  };
};
