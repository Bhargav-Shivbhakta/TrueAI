import type { Ctx } from "../ctx";
import { loading, pageShell, problem } from "../components/chrome";
import { BridgeError } from "../lib/bridge";
import { FileProblem, readFileB64 } from "../lib/files";
import { $, html } from "../lib/html";
import type { Screen } from "../lib/router";

interface ProfileView {
  exists: boolean;
  name: string;
  headline: string;
  source_file: string;
  confirmed: boolean;
  experience: { period: string; title: string; bullets: string[] }[];
  education: { period: string; title: string }[];
  skills: string[];
}

const RESUME_ACCEPT = ".pdf,.docx,.txt,.md";

export const profile = (ctx: Ctx): Screen => async (root) => {
  const step = { n: 2, label: "your resume", pct: 40 };
  const shell = (body: ReturnType<typeof html>) => (root.innerHTML = pageShell(ctx, body, { step }).value);
  let alive = true;
  const load = async () => {
    shell(loading("Loading your profile"));
    try {
      const p = await ctx.bridge.request<ProfileView>("profile.get");
      if (alive) render(p);
    } catch (e) {
      if (alive) shell(problem("We couldn't open your profile", (e as Error).message, html`<button class="btn" id="retry">Try again</button>`));
      root.querySelector("#retry")?.addEventListener("click", () => void load());
    }
  };

  const upload = async (file: File, status: HTMLElement) => {
    status.textContent = `Reading ${file.name}. This takes about half a minute.`;
    status.className = "small muted";
    try {
      const data_b64 = await readFileB64(file);
      const p = await ctx.bridge.request<ProfileView>("profile.import_resume", { name: file.name, data_b64 }, 240_000);
      if (alive) render(p);
    } catch (e) {
      status.className = "small err";
      status.textContent = e instanceof FileProblem || e instanceof BridgeError ? e.message : "We couldn't read that file. Try a PDF or Word file.";
    }
  };

  const filePicker = (id: string) => html`<input type="file" id="${id}" accept="${RESUME_ACCEPT}" class="sr" tabindex="-1" aria-hidden="true">`;

  function renderEmpty() {
    shell(html`<section style="max-width:640px">
      <h1>Add your resume.</h1>
      <p class="lede">TrueAI reads it once, word for word, and shows you what it found. Live answers only use what you confirm.</p>
      <div class="drop" id="drop" style="margin-top:28px"><p style="margin:0;font-weight:600">Drop your resume here</p>
        <p class="small muted" style="margin:4px 0 14px">PDF, Word, text or Markdown, up to 25 MB.</p>
        <label class="btn go" for="resume-file" id="pick" tabindex="0" role="button">Choose a file</label>${filePicker("resume-file")}</div>
      <p id="upload-status" class="small muted" role="status" style="margin-top:14px"></p>
      <p class="small muted">Your resume stays on this computer. The AI service reads it to build your profile, under zero-retention terms.</p>
    </section>`);
    wireDrop();
  }

  function wireDrop() {
    const input = root.querySelector<HTMLInputElement>("#resume-file");
    const status = root.querySelector<HTMLElement>("#upload-status") ?? root;
    const drop = root.querySelector<HTMLElement>("#drop");
    input?.addEventListener("change", () => input.files?.[0] && void upload(input.files[0], status));
    root.querySelector("#pick")?.addEventListener("keydown", (e) => {
      if ((e as KeyboardEvent).key === "Enter" || (e as KeyboardEvent).key === " ") {
        e.preventDefault();
        input?.click();
      }
    });
    drop?.addEventListener("dragover", (e) => {
      e.preventDefault();
      drop.classList.add("over");
    });
    drop?.addEventListener("dragleave", () => drop.classList.remove("over"));
    drop?.addEventListener("drop", (e) => {
      e.preventDefault();
      drop.classList.remove("over");
      const f = (e as DragEvent).dataTransfer?.files?.[0];
      if (f) void upload(f, status);
    });
  }

  function render(p: ProfileView) {
    if (!p.exists) return renderEmpty();
    const exp = p.experience.length
      ? p.experience.map((e) => html`<div class="m" style="margin-bottom:18px"><div class="src">${e.period}</div><div class="txt">
        <div style="font-weight:600">${e.title}</div>
        <ul class="serif" style="margin:6px 0 0;padding-left:18px;font-size:17px;line-height:1.55">${e.bullets.map((b) => html`<li>${b}</li>`)}</ul></div></div>`)
      : html`<p class="muted">No work experience was found on the resume.</p>`;
    const edu = p.education.length
      ? p.education.map((e) => html`<div class="m"><div class="src">${e.period}</div><div class="txt"><div style="font-weight:600">${e.title}</div></div></div>`)
      : html`<p class="muted">No education was found on the resume.</p>`;
    shell(html`<div style="display:grid;grid-template-columns:minmax(0,1fr) 280px;gap:56px;align-items:start">
  <section style="--mw:160px">
    <h1>Check what we read from your resume.</h1>
    <p class="lede">${p.source_file ? `Copied from ${p.source_file}, word for word.` : "Copied from your resume, word for word."} Fix anything that's wrong; live answers only use what's here.</p>
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-top:32px">
      <label class="f">Name<input type="text" id="name" value="${p.name}" autocomplete="off"></label>
      <label class="f">Headline<input type="text" id="headline" value="${p.headline}" autocomplete="off"></label>
    </div>
    <h2 style="margin:36px 0 14px">Experience</h2>${exp}
    <h2 style="margin:32px 0 14px">Education</h2>${edu}
    <h2 style="margin:32px 0 10px">Skills</h2>
    <p class="serif" style="font-size:17px;margin:0">${p.skills.length ? p.skills.join(", ") + "." : "No skills were found."}
      <button type="button" class="il linkbtn" id="add-skill-open">Add a skill</button></p>
    <form id="skill-form" class="inline-form" hidden><label class="f" style="flex:1">Skill<input type="text" id="skill" autocomplete="off"></label><button class="btn go" type="submit">Add</button><button class="btn" type="button" id="skill-cancel">Cancel</button></form>
    <p id="save-status" class="small muted" role="status" style="margin-top:12px"></p>
  </section>
  <aside style="position:sticky;top:24px;display:flex;flex-direction:column;gap:12px;padding-top:6px">
    <button class="btn go" id="continue">Looks right, continue</button>
    <label class="btn" for="resume-file" id="pick" tabindex="0" role="button">Upload a different resume</label>${filePicker("resume-file")}
    <p id="upload-status" class="small muted" role="status" style="margin:0"></p>
    <p class="small muted" style="margin:10px 0 0">If something isn't here, TrueAI says so during the call instead of guessing.</p>
  </aside>
</div>`);
    wireDrop();
    const status = $(root, "#save-status");
    const save = async (changes: Record<string, unknown>) => {
      try {
        await ctx.bridge.request("profile.update", changes);
        status.textContent = "Saved.";
        return true;
      } catch (e) {
        status.className = "small err";
        status.textContent = (e as Error).message;
        return false;
      }
    };
    for (const id of ["name", "headline"]) {
      root.querySelector(`#${id}`)?.addEventListener("change", (e) => void save({ [id]: (e.target as HTMLInputElement).value }));
    }
    const form = $<HTMLFormElement>(root, "#skill-form");
    $(root, "#add-skill-open").addEventListener("click", () => {
      form.hidden = false;
      $<HTMLInputElement>(root, "#skill").focus();
    });
    $(root, "#skill-cancel").addEventListener("click", () => {
      form.hidden = true;
      $(root, "#add-skill-open").focus();
    });
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const skill = $<HTMLInputElement>(root, "#skill").value.trim();
      if (!skill) return;
      if (await save({ add_skill: skill })) void load();
    });
    $(root, "#continue").addEventListener("click", async () => {
      try {
        await ctx.bridge.request("profile.confirm");
        ctx.go("projects");
      } catch (e) {
        status.className = "small err";
        status.textContent = (e as Error).message;
      }
    });
  }

  await load();
  return () => {
    alive = false;
  };
};
