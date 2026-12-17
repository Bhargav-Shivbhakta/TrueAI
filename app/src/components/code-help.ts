import type { Ctx } from "../ctx";
import { BridgeError } from "../lib/bridge";
import { FileProblem, isImage, readFileB64 } from "../lib/files";
import { $, esc, html } from "../lib/html";
import type { Raw } from "../lib/html";
import { type CodingState, type CodingTarget, reduceCoding, splitSections } from "../state/coding";
import { prettyKeys } from "../tauri/platform";

export const LANGUAGES = ["Python", "Java", "JavaScript", "TypeScript", "C++", "C", "C#", "Go", "Rust", "Kotlin", "Swift", "Ruby", "SQL"];
const SPEECH_HEADINGS = new Set(["Approach"]);

/** The streamed help, split into its sections. Code blocks keep their spacing; everything is escaped. */
export function renderHelp(text: string): Raw {
  const secs = splitSections(text);
  if (!secs.length) return html`<p class="muted">Working on it…</p>`;
  return html`${secs.map((s) => html`<section class="help-sec"><h3>${s.heading}</h3>${renderBody(s.body, SPEECH_HEADINGS.has(s.heading))}</section>`)}`;
}

function renderBody(body: string, spoken: boolean): Raw {
  const parts: Raw[] = [];
  const re = /```(\w*)\n?([\s\S]*?)(```|$)/g;
  let last = 0;
  let m: RegExpExecArray | null;
  while ((m = re.exec(body))) {
    if (m.index > last) parts.push(prose(body.slice(last, m.index), spoken));
    parts.push(html`<div class="codebox"><button type="button" class="ctl copy" data-copy>Copy code</button><pre tabindex="0" aria-label="Code, ${m[1] || "text"}"><code>${m[2].replace(/\n$/, "")}</code></pre></div>`);
    last = m.index + m[0].length;
    if (m[0].length === 0) re.lastIndex++;
  }
  if (last < body.length) parts.push(prose(body.slice(last), spoken));
  return html`${parts}`;
}

/** Lines starting with "-" are list items; other lines that follow each other are one paragraph; a blank line ends it. */
export function prose(text: string, spoken: boolean): Raw {
  const cls = spoken ? "serif" : "";
  const blocks: Raw[] = [];
  let para: string[] = [];
  let items: string[] = [];
  const flush = () => {
    if (para.length) blocks.push(html`<p class="${cls}">${para.join(" ")}</p>`);
    if (items.length) blocks.push(html`<ul class="${cls}">${items.map((i) => html`<li>${i}</li>`)}</ul>`);
    para = [];
    items = [];
  };
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    if (!line) flush();
    else if (/^[-*]\s/.test(line)) {
      if (para.length) flush();
      items.push(line.replace(/^[-*]\s+/, ""));
    } else {
      if (items.length) flush();
      para.push(line);
    }
  }
  flush();
  return html`${blocks}`;
}

export interface CodeHelp {
  el: HTMLElement;
  /** Start a capture from the hotkey or the button: shows the window title first when the setting asks for it. */
  capture(): Promise<void>;
  /** Focus the first control: "New capture" once help is on screen, else "Capture now". */
  focusFirst(): void;
  destroy(): void;
}

/** The "Help with code" view of the live panel. */
export function mountCodeHelp(host: HTMLElement, ctx: Ctx): CodeHelp {
  const keys = prettyKeys(ctx.hello.hotkey);
  host.innerHTML = html`
    <div class="again" id="again" hidden>
      <button type="button" class="btn go" id="new-capture">New capture</button>
      <button type="button" class="ctl" id="more-ways" aria-expanded="false" aria-controls="inputs">Photo, text or another window</button>
    </div>
    <div id="confirm-bar" class="confirm-bar" role="group" aria-label="Confirm the capture" hidden></div>
    <div id="inputs">
    <div class="code-top">
      <label class="f" style="flex:1 1 140px;font-size:13px">Language<select id="lang">${LANGUAGES.map((l) => html`<option ${l === ctx.prefs.get().language ? html`selected` : ""}>${l}</option>`)}</select></label>
    </div>
    <div class="target" id="target"></div>
    <div class="code-actions">
      <button type="button" class="btn go" id="capture" style="flex:1 1 auto">Capture now</button>
      <p class="small muted" style="margin:0;flex:1 1 100%">Shortcut: <kbd>${keys}</kbd> <span id="hotkey-note"></span></p>
    </div>
    <div class="drop small-drop" id="drop"><p style="margin:0;font-weight:600">Add a photo or screenshot</p>
      <p class="small muted" style="margin:2px 0 8px">Drop it here, or paste with <kbd>${prettyKeys("CommandOrControl+V")}</kbd>.</p>
      <div style="display:flex;gap:8px;flex-wrap:wrap"><label class="ctl" for="photo" role="button" tabindex="0" id="photo-btn">Choose a file</label>
      <input type="file" id="photo" accept="image/*" class="sr" tabindex="-1" aria-hidden="true">
      <button type="button" class="ctl" id="clip">Use the clipboard picture</button></div></div>
    <form id="text-form" class="text-form"><label class="qv" for="ptext" style="font-size:14px">Or paste the problem text</label>
      <textarea id="ptext" style="min-height:64px;font:15px/1.4 'Schibsted Grotesk',sans-serif" placeholder="Paste the problem statement"></textarea>
      <button type="submit" class="ctl" style="align-self:flex-start">Get help from the text</button></form>
    </div>
    <p id="code-msg" class="small" role="status"></p>
    <div id="help" class="help" tabindex="0" aria-label="Coding help"></div>`.value;

  const targetEl = $(host, "#target");
  const bar = $(host, "#confirm-bar");
  const msg = $(host, "#code-msg");
  const helpEl = $(host, "#help");
  const inputs = $(host, "#inputs");
  const again = $(host, "#again");
  const moreWays = $(host, "#more-ways");
  let expanded = false;
  let seq = 0;
  /** Once there is help on screen, the ways to add a problem fold into one line so the answer is on top. */
  const layout = (s: CodingState) => {
    const collapsed = s.phase !== "idle" && !expanded;
    inputs.hidden = collapsed;
    again.hidden = s.phase === "idle";
    moreWays.setAttribute("aria-expanded", String(!collapsed));
    moreWays.textContent = collapsed ? "Photo, text or another window" : "Hide the other ways";
  };
  let target: CodingTarget = { kind: "none", title: "", process: "", source: "", id: null };

  const showTarget = (t: CodingTarget) => {
    target = t;
    const label = t.kind === "none" ? "No interview window found yet." : t.kind === "screen" ? "Your whole screen" : t.title;
    targetEl.innerHTML = html`<span class="small muted">Will capture</span><div class="tt ${t.kind === "none" ? "none" : ""}">${label}</div>
      <div class="tt-actions"><button type="button" class="ctl" id="change">Change window</button></div>`.value;
    $(targetEl, "#change").addEventListener("click", () => void pickWindow());
  };

  const refreshTarget = async (): Promise<CodingTarget> => {
    try {
      showTarget(await ctx.bridge.request<CodingTarget>("coding.target"));
    } catch (e) {
      msg.className = "small err";
      msg.textContent = (e as Error).message;
    }
    return target;
  };

  const render = (s: CodingState) => {
    layout(s);
    if (s.phase === "idle") {
      helpEl.hidden = true;
      return;
    }
    helpEl.hidden = false;
    const head =
      s.phase === "capturing" ? html`<p class="small muted">Capturing “${s.title}”…</p>`
      : s.phase === "thinking" ? html`<p class="small muted">${s.title ? html`Captured “${s.title}”. ` : ""}Reading the problem…</p>`
      : s.phase === "streaming" || s.phase === "done" ? html`<p class="small muted">${s.sourceLabel}${s.title ? html`: “${s.title}”` : ""}${s.phase === "streaming" ? " Writing…" : ""}</p>`
      : html``;
    if (s.phase === "error") {
      helpEl.innerHTML = html`<div class="flag" role="alert"><strong>That didn't work.</strong> ${s.error}</div>`.value;
      return;
    }
    const warn = s.unsourced.length ? html`<div class="flag" style="margin-top:8px"><strong>Check these lines:</strong> they say you did something that isn't in your profile.</div>` : "";
    helpEl.innerHTML = html`${head}${renderHelp(s.text)}${warn}`.value;
  };
  const unsub = ctx.coding.subscribe(render);
  render(ctx.coding.get());

  const run = async (kind: string, extra: Record<string, unknown> = {}) => {
    bar.hidden = true;
    msg.textContent = "";
    const request_id = `r${Date.now()}-${++seq}`;
    expanded = false;
    ctx.coding.update((s) => reduceCoding(s, "coding.begin", { request_id, kind, title: kind === "capture" ? target.title : "" }));
    try {
      const res = await ctx.bridge.request("coding.request", { request_id, kind, language: ctx.prefs.get().language, ...extra }, 0);
      ctx.coding.update((s) => reduceCoding(s, "coding.done", res));
      host.scrollTop = 0;
      helpEl.focus({ preventScroll: true });
    } catch (e) {
      ctx.coding.update((s) => reduceCoding(s, "coding.failed", { request_id, message: (e as Error).message }));
    }
  };

  const capture = async () => {
    const t = await refreshTarget();
    if (!ctx.prefs.get().confirm_before_capture && t.kind !== "none") return run("capture");
    bar.hidden = false;
    if (t.kind === "none") {
      bar.innerHTML = html`<p style="margin:0 0 8px"><strong>No interview window found.</strong> Choose the window to capture, or capture your whole screen.</p>
        <div class="bar-actions"><button type="button" class="btn go" id="cf-pick">Choose a window</button><button type="button" class="ctl" id="cf-cancel">Cancel</button></div>`.value;
      $(bar, "#cf-pick").addEventListener("click", () => void pickWindow());
      $<HTMLElement>(bar, "#cf-pick").focus();
    } else {
      const what = t.kind === "screen" ? "your whole screen" : `the window “${t.title}”`;
      bar.innerHTML = html`<p style="margin:0 0 8px"><strong>Capture ${what}?</strong> One picture is taken now and sent to the AI service. Nothing else is captured.</p>
        <div class="bar-actions"><button type="button" class="btn go" id="cf-yes">Capture</button><button type="button" class="ctl" id="cf-pick">Choose another window</button><button type="button" class="ctl" id="cf-cancel">Cancel</button></div>`.value;
      $(bar, "#cf-yes").addEventListener("click", () => void run("capture"));
      $(bar, "#cf-pick").addEventListener("click", () => void pickWindow());
      $<HTMLElement>(bar, "#cf-yes").focus();
    }
    $(bar, "#cf-cancel").addEventListener("click", () => {
      bar.hidden = true;
      $<HTMLElement>(host, inputs.hidden ? "#new-capture" : "#capture").focus();
    });
  };

  const pickWindow = async () => {
    let list: { suggested: any[]; others: any[] };
    try {
      list = await ctx.bridge.request("coding.windows");
    } catch (e) {
      msg.className = "small err";
      msg.textContent = (e as Error).message;
      return;
    }
    const dlg = document.createElement("dialog");
    dlg.className = "dlg";
    dlg.setAttribute("aria-labelledby", "pick-h");
    const radio = (id: string, value: string, label: string, sub = "") =>
      `<label class="opt"><input type="radio" name="w" value="${esc(value)}" id="${id}"><span><span style="font-weight:600">${esc(label)}</span>${sub ? `<span class="small muted" style="display:block">${esc(sub)}</span>` : ""}</span></label>`;
    const sug = list.suggested.map((w, i) => radio(`w-s${i}`, `window:${w.id}`, w.title, w.kind === "coding" ? "Coding platform" : "Meeting"));
    const oth = list.others.map((w, i) => radio(`w-o${i}`, `window:${w.id}`, w.title));
    dlg.innerHTML = `<form class="dlg-form"><div class="dlg-body"><h2 id="pick-h">Which window should TrueAI capture?</h2>
      <p class="small muted">Titles only are listed here. Nothing is captured until you press Capture.</p>
      <div class="opts">${radio("w-auto", "auto", "Follow the interview platform automatically", "Picks a meeting or coding window, never a plain browser tab")}
      ${sug.length ? `<p class="small muted opts-h">Interview windows</p>${sug.join("")}` : ""}
      ${oth.length ? `<p class="small muted opts-h">Other windows</p>${oth.join("")}` : ""}
      <p class="small muted opts-h">Everything</p>${radio("w-whole", "whole", "My whole screen", "Includes anything else that is visible, such as other apps")}</div></div>
      <div class="dlg-actions"><button type="button" class="btn" data-cancel>Cancel</button><button type="submit" class="btn go">Use this</button></div></form>`;
    document.body.appendChild(dlg);
    const checked = list.suggested.length ? "w-s0" : "w-auto";
    ($(dlg, `#${checked}`) as HTMLInputElement).checked = true;
    const close = () => {
      dlg.close();
      dlg.remove();
    };
    $(dlg, "[data-cancel]").addEventListener("click", close);
    dlg.addEventListener("cancel", close);
    $(dlg, "form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const v = (dlg.querySelector<HTMLInputElement>("input:checked") ?? { value: "auto" }).value;
      try {
        const t = await ctx.bridge.request<CodingTarget>(
          "coding.choose",
          v === "auto" || v === "whole" ? { mode: v } : { mode: "window", id: Number(v.split(":")[1]) || v.split(":")[1] },
        );
        showTarget(t);
        void ctx.bridge.request("settings.get").then((s: any) => ctx.prefs.set(s.preferences));
        close();
        if (!bar.hidden) void capture();
      } catch (err) {
        msg.className = "small err";
        msg.textContent = (err as Error).message;
        close();
      }
    });
    dlg.showModal();
    $<HTMLElement>(dlg, "input:checked").focus();
  };

  const sendPhoto = async (file: File) => {
    msg.className = "small muted";
    if (!isImage(file)) {
      msg.className = "small err";
      msg.textContent = `${file.name} isn't a picture. Choose a photo or screenshot.`;
      return;
    }
    try {
      await run("upload", { name: file.name || "pasted.png", data_b64: await readFileB64(file) });
    } catch (e) {
      msg.className = "small err";
      msg.textContent = e instanceof FileProblem || e instanceof BridgeError ? e.message : "We couldn't read that picture.";
    }
  };

  $(host, "#capture").addEventListener("click", () => void capture());
  $(host, "#new-capture").addEventListener("click", () => void capture());
  moreWays.addEventListener("click", () => {
    expanded = inputs.hidden === true;
    layout(ctx.coding.get());
    if (expanded) $<HTMLElement>(host, "#capture").focus();
  });
  const photo = $<HTMLInputElement>(host, "#photo");
  photo.addEventListener("change", () => {
    if (photo.files?.[0]) void sendPhoto(photo.files[0]);
    photo.value = "";
  });
  $(host, "#photo-btn").addEventListener("keydown", (e) => {
    if ((e as KeyboardEvent).key === "Enter" || (e as KeyboardEvent).key === " ") {
      e.preventDefault();
      photo.click();
    }
  });
  $(host, "#clip").addEventListener("click", () => void run("paste_image"));
  const drop = $(host, "#drop");
  drop.addEventListener("dragover", (e) => {
    e.preventDefault();
    drop.classList.add("over");
  });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", (e) => {
    e.preventDefault();
    drop.classList.remove("over");
    const f = (e as DragEvent).dataTransfer?.files?.[0];
    if (f) void sendPhoto(f);
  });
  const onPaste = (e: ClipboardEvent) => {
    if ((e.target as HTMLElement)?.closest("textarea, input")) return; // pasting text into a box is just text
    const f = Array.from(e.clipboardData?.files ?? []).find(isImage);
    if (f) {
      e.preventDefault();
      void sendPhoto(f);
    }
  };
  document.addEventListener("paste", onPaste);
  $(host, "#text-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const text = $<HTMLTextAreaElement>(host, "#ptext").value.trim();
    if (!text) {
      msg.className = "small err";
      msg.textContent = "Paste the problem text first.";
      $<HTMLElement>(host, "#ptext").focus();
      return;
    }
    void run("paste_text", { text });
  });
  $(host, "#lang").addEventListener("change", (e) => {
    const language = (e.target as HTMLSelectElement).value;
    ctx.prefs.update((p) => ({ ...p, language }));
    void ctx.bridge.request("settings.set", { changes: { language } });
  });
  void refreshTarget();

  host.addEventListener("click", (e) => {
    const btn = (e.target as HTMLElement).closest<HTMLElement>("[data-copy]");
    if (!btn) return;
    const code = btn.parentElement?.querySelector("code")?.textContent ?? "";
    void navigator.clipboard.writeText(code).then(() => {
      btn.textContent = "Copied";
      setTimeout(() => (btn.textContent = "Copy code"), 1500);
    });
  });

  const focusFirst = () => $<HTMLElement>(host, inputs.hidden ? "#new-capture" : "#capture").focus();
  return { el: host, capture, focusFirst, destroy: () => (unsub(), document.removeEventListener("paste", onPaste)) };
}
